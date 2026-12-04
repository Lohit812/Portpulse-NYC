import numpy as np
import pandas as pd
import pytest

from portpulse.evaluation.metrics import (
    cluster_bootstrap_mae,
    conformal_intervals,
    conformal_quantile,
    regression_metrics,
)
from portpulse.modeling.models import GlobalMedian, GroupedMedian
from portpulse.modeling.splits import SPLITS, chronological_split, expanding_folds
from portpulse.modeling.train import MODEL_ORDER


def test_metrics_on_known_values():
    m = regression_metrics([1, 2, 3, 4], [1, 2, 3, 8])
    assert m == {"n": 4, "mae": 1.0, "median_ae": 0.0, "rmse": 2.0, "p90_ae": pytest.approx(2.8)}


def test_conformal_quantile_and_interval_shapes():
    assert conformal_quantile(np.arange(1, 10), 0.1) == 9          # ceil(10*0.9)=9th of 9
    assert conformal_quantile(np.arange(1, 5), 0.1) == np.inf       # too few calibration points
    lo, hi, q = conformal_intervals([2, 4, 6, 8, 10, 12, 14, 16, 18, 20], [3] * 10, [5.0, 0.2], 0.2, "hours")
    assert q == 15 and lo.tolist() == [0.0, 0.0] and hi.tolist() == [20.0, 15.2]   # lower bound clipped at zero
    lo, hi, _ = conformal_intervals([2, 4, 6, 8, 10, 12, 14, 16, 18, 20], [3] * 10, [5.0], 0.2, "log")
    assert lo[0] < 5 < hi[0] and (5 - lo[0]) < (hi[0] - 5)          # multiplicative => asymmetric


def test_cluster_bootstrap_brackets_estimate_and_is_seeded():
    rng = np.random.default_rng(0)
    err = pd.DataFrame({"a": rng.exponential(2, 200), "b": rng.exponential(3, 200)})
    weeks = pd.Series(np.repeat(np.arange(10), 20))
    one = cluster_bootstrap_mae(err, weeks, 300, seed=1)
    two = cluster_bootstrap_mae(err, weeks, 300, seed=1)
    pd.testing.assert_frame_equal(one, two)
    assert ((one["ci_low"] <= one["estimate"]) & (one["estimate"] <= one["ci_high"])).all()
    assert "MAE[b] - MAE[a]" in set(one["quantity"]) and (one["n_clusters"] == 10).all()


def test_baselines():
    X = pd.DataFrame({"g": ["a", "a", "b", "b", "b"]})
    y = np.array([1.0, 3.0, 10.0, 20.0, 30.0])
    assert GlobalMedian().fit(X, y).predict(X.iloc[:2]).tolist() == [10.0, 10.0]
    gm = GroupedMedian("g").fit(X, y)
    assert gm.predict(pd.DataFrame({"g": ["a", "b", "never_seen"]})).tolist() == [2.0, 20.0, 10.0]


def _toy(n=100):
    t = pd.Timestamp("2031-01-01", tz="UTC") + pd.to_timedelta(np.arange(n) * 6, unit="h")
    df = pd.DataFrame({"visit_id": [f"v{i}" for i in range(n)], "prediction_time_utc": t,
                       "terminal_arrival_available_utc": t + pd.Timedelta(hours=3)})
    df.loc[54, "terminal_arrival_available_utc"] = t[54] + pd.Timedelta(hours=30)   # label matures late
    return df.sample(frac=1.0, random_state=0)                                        # shuffled on purpose


def test_split_is_chronological_and_purges_late_labels():
    frac = {"train": 0.55, "validation": 0.15, "calibration": 0.12, "test": 0.18}
    df, summary = chronological_split(_toy(), frac)
    bounds = df.groupby("split")["prediction_time_utc"].agg(["min", "max"]).loc[list(SPLITS)]
    assert (bounds["max"].to_numpy()[:-1] < bounds["min"].to_numpy()[1:]).all()       # no interleaving
    assert df.loc[df["visit_id"] == "v54", ["split", "purged"]].iloc[0].tolist() == ["train", True]
    assert df["purged"].sum() == 1 and summary["visits"].sum() == 100
    with pytest.raises(ValueError):
        chronological_split(_toy(), {**frac, "test": 0.5})


def test_expanding_folds_only_train_on_the_past():
    df, _ = chronological_split(_toy(), {"train": 0.55, "validation": 0.15, "calibration": 0.12, "test": 0.18})
    dev = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    for tr, va in expanding_folds(dev, 3):
        assert dev.loc[tr, "terminal_arrival_available_utc"].max() < dev.loc[va, "prediction_time_utc"].min()
        assert len(set(tr) & set(va)) == 0


def test_pipeline_models_are_scored_on_identical_untouched_test_visits(demo_run):
    preds = pd.read_parquet(demo_run.out("processed", "model_predictions.parquet"))
    splits = pd.read_parquet(demo_run.out("processed", "splits.parquet")).set_index("visit_id")["split"]
    test = preds[preds["split"] == "test"]
    assert set(splits[test["visit_id"]]) == {"test"}
    ids = test.groupby(["experiment", "model"])["visit_id"].apply(frozenset)
    assert ids.nunique() == 1 and len(ids) == 2 * len(MODEL_ORDER)
    assert (test["prediction_hours"] >= 0).all()
    metrics = pd.read_csv(demo_run.path("reports") / "tables" / "model_metrics_test.csv")
    assert set(metrics["model"]) == set(MODEL_ORDER) and metrics[["mae", "rmse", "median_ae", "p90_ae"]].notna().all().all()
    assert "mape" not in " ".join(metrics.columns).lower()
    cv = pd.read_csv(demo_run.path("reports") / "tables" / "model_cv_results.csv")
    assert (cv[cv["model"] == "E_lightgbm"].groupby("experiment").size() == demo_run["modeling"]["search_trials"]).all()
    cover = pd.read_csv(demo_run.path("reports") / "tables" / "interval_coverage.csv")
    assert cover["empirical_coverage"].between(0, 1).all() and (cover["mean_width_hours"] > 0).all()
