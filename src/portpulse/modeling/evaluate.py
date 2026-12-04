"""Final, one-off scoring of the untouched test period."""

from __future__ import annotations

import numpy as np
import pandas as pd

from portpulse.evaluation.metrics import cluster_bootstrap_mae, regression_metrics
from portpulse.modeling.train import MODEL_ORDER, TARGET


def evaluate(preds: pd.DataFrame, mcfg: dict, seed: int) -> dict[str, pd.DataFrame]:
    test = preds[preds["split"] == "test"].copy()
    test["abs_error"] = (test[TARGET] - test["prediction_hours"]).abs()
    overall, by_group, boot, cover = [], [], [], []
    for exp, g in test.groupby("experiment", sort=False):
        ids = [set(m["visit_id"]) for _, m in g.groupby("model")]
        assert all(s == ids[0] for s in ids), "models must be compared on identical test visits"
        for model in MODEL_ORDER:
            m = g[g["model"] == model]
            overall.append({"experiment": exp, "model": model, **regression_metrics(m[TARGET], m["prediction_hours"])})
            # sensitivity to event-time uncertainty: score against the target's bounds
            for bound in ("elapsed_lower_hours", "elapsed_upper_hours"):
                overall[-1][f"mae_vs_{bound}"] = regression_metrics(m[bound], m["prediction_hours"])["mae"]
            period = np.where(m["prediction_time_utc"] <= m["prediction_time_utc"].median(),
                              "test_first_half", "test_second_half")
            for dim, key in (("terminal", m["terminal_id"]), ("vessel_size_group", m["size_group"]),
                             ("time_period", pd.Series(period, index=m.index)),
                             ("data_quality_category", m["data_quality_category"])):
                for level, sub in m.groupby(key):
                    by_group.append({"experiment": exp, "model": model, "dimension": dim, "level": level,
                                     **regression_metrics(sub[TARGET], sub["prediction_hours"])})
        wide = g.pivot(index="visit_id", columns="model", values="abs_error")[MODEL_ORDER]
        meta = g.drop_duplicates("visit_id").set_index("visit_id").loc[wide.index]
        clusters = {"calendar_week": meta["prediction_time_utc"].dt.strftime("%G-W%V"),
                    "vessel": meta["vessel_identifier"]}
        for cname, c in clusters.items():
            b = cluster_bootstrap_mae(wide, c, mcfg["bootstrap_replicates"], seed)
            b.insert(0, "cluster", cname)
            b.insert(0, "experiment", exp)
            boot.append(b)
        final = g[g["model"] == "E_lightgbm"]
        period = np.where(final["prediction_time_utc"] <= final["prediction_time_utc"].median(),
                          "test_first_half", "test_second_half")
        for scale in ("log", "hours"):
            lo, hi = final[f"interval_low_{scale}"], final[f"interval_high_{scale}"]
            inside = (final[TARGET] >= lo) & (final[TARGET] <= hi)
            for label, mask in (("test_all", np.ones(len(final), bool)), ("test_first_half", period == "test_first_half"),
                                ("test_second_half", period == "test_second_half")):
                cover.append({"experiment": exp, "method": f"split_conformal_{scale}_residuals",
                              "role": "primary" if scale == "log" else "sensitivity", "period": label,
                              "nominal_coverage": 1 - mcfg["interval_alpha"], "n": int(mask.sum()),
                              "empirical_coverage": float(inside[mask].mean()),
                              "mean_width_hours": float((hi - lo)[mask].mean()),
                              "median_width_hours": float((hi - lo)[mask].median())})
    return {"model_metrics_test": pd.DataFrame(overall), "model_metrics_by_group": pd.DataFrame(by_group),
            "model_mae_bootstrap": pd.concat(boot, ignore_index=True), "interval_coverage": pd.DataFrame(cover),
            "test_predictions": test}
