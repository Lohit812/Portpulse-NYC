"""Training, temporal model selection and final fits. The test period is predicted
here but never scored here: scoring happens once, in :mod:`portpulse.modeling.evaluate`."""

from __future__ import annotations

import logging
from functools import partial

import numpy as np
import pandas as pd

from portpulse.evaluation.metrics import conformal_intervals, regression_metrics
from portpulse.features.build import model_features
from portpulse.modeling import models as M
from portpulse.modeling.splits import chronological_split, expanding_folds

log = logging.getLogger(__name__)
TARGET = "pre_terminal_elapsed_hours"
EXPERIMENTS = {
    # name -> (oracle features admitted by explicit override, grouping column for Model B)
    "destination_unknown": ((), "size_group"),
    "destination_known_oracle": (("terminal_id",), "terminal_id"),
}
MODEL_ORDER = ["A_global_median", "B_grouped_median", "C_ridge", "D_hist_gradient_boosting", "E_lightgbm"]


def _cv_mae(make, df: pd.DataFrame, folds) -> float:
    scores = []
    for tr, va in folds:
        model = make().fit(df.iloc[tr], df.iloc[tr][TARGET])
        scores.append(regression_metrics(df.iloc[va][TARGET], model.predict(df.iloc[va]))["mae"])
    return float(np.mean(scores))


def _tree_shap(pipe, part: pd.DataFrame) -> pd.DataFrame:
    """TreeSHAP contributions from LightGBM itself, on the model's log1p-hours scale."""
    X = pipe.named_steps["prep"].transform(part)
    c = pipe.named_steps["model"].predict(X, pred_contrib=True)
    return pd.DataFrame(c[:, :-1], columns=X.columns, index=part.index)


def train_all(table: pd.DataFrame, audit: pd.DataFrame, mcfg: dict, seed: int) -> dict[str, pd.DataFrame]:
    """Fit every model for every experiment. Returns predictions and model-selection tables."""
    df, split_summary = chronological_split(table, mcfg["split_fractions"])
    df["size_group"] = M.size_group(df["vessel_capacity_teu"])
    dev = df[df["split"].isin(["train", "validation"]) & ~df["purged"]].reset_index(drop=True)
    cal = df[(df["split"] == "calibration") & ~df["purged"]].reset_index(drop=True)
    test = df[df["split"] == "test"].reset_index(drop=True)
    folds = expanding_folds(dev, mcfg["n_cv_folds"])

    preds, cv_rows, shap_rows, local_rows, stab_rows = [], [], [], [], []
    for exp, (oracle, group_col) in EXPERIMENTS.items():
        feats = model_features(audit, allow_oracle=oracle)
        categorical = [f for f in feats if f == "terminal_id"]
        numeric = [f for f in feats if f not in categorical]
        makers = {
            "A_global_median": M.GlobalMedian,
            "B_grouped_median": partial(M.GroupedMedian, group_col),
        }
        # C: ridge strength chosen on temporal folds only
        alphas = [0.1, 1.0, 10.0, 100.0]
        ridge_cv = {a: _cv_mae(partial(M.ridge, numeric, categorical, a), dev, folds) for a in alphas}
        best_alpha = min(ridge_cv, key=ridge_cv.get)
        makers["C_ridge"] = partial(M.ridge, numeric, categorical, best_alpha)
        makers["D_hist_gradient_boosting"] = partial(M.hist_gb, numeric, categorical, seed)
        # E: bounded random search, temporal folds only
        rng = np.random.default_rng(seed)
        trials = [{}] + [M.sample_lgbm_params(rng) for _ in range(mcfg["search_trials"] - 1)]
        best_params, best_score = {}, np.inf
        for i, params in enumerate(trials):
            score = _cv_mae(partial(M.lightgbm, numeric, categorical, seed, **params), dev, folds)
            cv_rows.append({"experiment": exp, "model": "E_lightgbm", "trial": i, "cv_mae_hours": score,
                            "params": str(params or "defaults")})
            if score < best_score:
                best_params, best_score = params, score
        makers["E_lightgbm"] = partial(M.lightgbm, numeric, categorical, seed, **best_params)
        for a, s in ridge_cv.items():
            cv_rows.append({"experiment": exp, "model": "C_ridge", "trial": a, "cv_mae_hours": s, "params": f"alpha={a}"})
        for name in ("A_global_median", "B_grouped_median", "D_hist_gradient_boosting"):
            cv_rows.append({"experiment": exp, "model": name, "trial": 0,
                            "cv_mae_hours": _cv_mae(makers[name], dev, folds), "params": "fixed"})
        log.info("[%s] %d features; ridge alpha=%s; lightgbm cv MAE=%.3f h with %s",
                 exp, len(feats), best_alpha, best_score, best_params or "defaults")

        for name in MODEL_ORDER:
            model = makers[name]().fit(dev, dev[TARGET])
            for split_name, part in (("calibration", cal), ("test", test)):
                out = part[["visit_id", "vessel_identifier", "prediction_time_utc", "terminal_id", "size_group",
                            "data_quality_category", TARGET, "elapsed_lower_hours", "elapsed_upper_hours"]].copy()
                out["experiment"], out["model"], out["split"] = exp, name, split_name
                out["prediction_hours"] = np.clip(model.predict(part), 0, None)
                preds.append(out)
            if name == "E_lightgbm":
                final = model
        # Prediction intervals for the final model: calibrated on the later calibration period.
        p_cal = np.clip(final.predict(cal), 0, None)
        p_test = np.clip(final.predict(test), 0, None)
        for scale in ("log", "hours"):
            lo, hi, q = conformal_intervals(cal[TARGET], p_cal, p_test, mcfg["interval_alpha"], scale)
            preds[-1][f"interval_low_{scale}"] = lo
            preds[-1][f"interval_high_{scale}"] = hi
            preds[-1][f"conformal_q_{scale}"] = q

        # TreeSHAP contributions from LightGBM itself (log1p-hours scale).
        contrib = partial(_tree_shap, final.regressor_)
        shap_test = contrib(test)
        glob = shap_test.abs().mean().sort_values(ascending=False)
        shap_rows += [{"experiment": exp, "feature": f, "mean_abs_shap_log1p_hours": v, "rank": r + 1}
                      for r, (f, v) in enumerate(glob.items())]
        err = (test[TARGET] - p_test).abs()
        picks = {"largest_error": err.idxmax(), "median_error": (err - err.median()).abs().idxmin(),
                 "smallest_error": err.idxmin()}
        for label, idx in picks.items():
            top = shap_test.loc[idx].reindex(shap_test.loc[idx].abs().sort_values(ascending=False).index)[:6]
            local_rows += [{"experiment": exp, "case": label, "visit_id": test.loc[idx, "visit_id"],
                            "observed_hours": test.loc[idx, TARGET], "predicted_hours": p_test[idx],
                            "feature": f, "feature_value": test.loc[idx, f] if f in test else np.nan,
                            "shap_log1p_hours": v} for f, v in top.items()]
        # Stability: importance on the earlier vs later half of the development period.
        half = len(dev) // 2
        early, late = contrib(dev.iloc[:half]).abs().mean(), contrib(dev.iloc[half:]).abs().mean()
        stab = pd.DataFrame({"experiment": exp, "feature": early.index, "mean_abs_shap_early": early.to_numpy(),
                             "mean_abs_shap_late": late.to_numpy()})
        stab["rank_early"] = stab["mean_abs_shap_early"].rank(ascending=False)
        stab["rank_late"] = stab["mean_abs_shap_late"].rank(ascending=False)
        stab["spearman_rank_correlation"] = stab["rank_early"].corr(stab["rank_late"], method="spearman")
        stab_rows.append(stab)

    target_summary = pd.DataFrame([{
        "split": s, "n": len(g), "mean_hours": g[TARGET].mean(), "median_hours": g[TARGET].median(),
        "p90_hours": g[TARGET].quantile(0.9), "max_hours": g[TARGET].max(), "skewness": g[TARGET].skew(),
        "share_over_12h": (g[TARGET] > 12).mean()} for s, g in df[df["split"] != "test"].groupby("split", sort=False)])
    return {"predictions": pd.concat(preds, ignore_index=True), "cv_results": pd.DataFrame(cv_rows),
            "split_summary": split_summary, "target_summary": target_summary,
            "shap_global": pd.DataFrame(shap_rows), "shap_local": pd.DataFrame(local_rows),
            "shap_stability": pd.concat(stab_rows, ignore_index=True),
            "splits": df[["visit_id", "split", "purged"]]}
