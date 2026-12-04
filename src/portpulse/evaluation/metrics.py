"""Prediction metrics, clustered bootstrap and split-conformal intervals."""

from __future__ import annotations

import numpy as np
import pandas as pd


def regression_metrics(y_true, y_pred) -> dict[str, float]:
    """MAE, median AE, RMSE and 90th-percentile AE, all in the target's units (hours)."""
    err = np.abs(np.asarray(y_true, float) - np.asarray(y_pred, float))
    if len(err) == 0:
        return {"n": 0, "mae": np.nan, "median_ae": np.nan, "rmse": np.nan, "p90_ae": np.nan}
    return {"n": int(len(err)), "mae": float(err.mean()), "median_ae": float(np.median(err)),
            "rmse": float(np.sqrt((err ** 2).mean())), "p90_ae": float(np.quantile(err, 0.9))}


def cluster_bootstrap_mae(abs_err: pd.DataFrame, clusters: pd.Series, n_boot: int, seed: int,
                          alpha: float = 0.05) -> pd.DataFrame:
    """Percentile CIs for each model's MAE and for MAE differences, resampling whole clusters.

    ``abs_err``: one column of absolute errors per model, rows = the same test visits.
    Clusters (calendar weeks, or vessels) are resampled with replacement so that
    dependence inside a cluster is preserved. With few clusters the intervals are rough.
    """
    rng = np.random.default_rng(seed)
    codes, uniques = pd.factorize(clusters)
    groups = [np.flatnonzero(codes == k) for k in range(len(uniques))]
    values = abs_err.to_numpy(float)
    stats = np.empty((n_boot, values.shape[1]))
    for b in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[k] for k in pick])
        stats[b] = values[idx].mean(axis=0)
    cols = list(abs_err.columns)
    rows = []
    for j, m in enumerate(cols):
        rows.append({"quantity": f"MAE[{m}]", "estimate": values[:, j].mean(),
                     "ci_low": np.quantile(stats[:, j], alpha / 2), "ci_high": np.quantile(stats[:, j], 1 - alpha / 2)})
    for j, m in enumerate(cols):
        for k in range(j + 1, len(cols)):
            diff = stats[:, k] - stats[:, j]
            rows.append({"quantity": f"MAE[{cols[k]}] - MAE[{m}]",
                         "estimate": values[:, k].mean() - values[:, j].mean(),
                         "ci_low": np.quantile(diff, alpha / 2), "ci_high": np.quantile(diff, 1 - alpha / 2)})
    out = pd.DataFrame(rows)
    out["n_clusters"] = len(groups)
    return out


def conformal_quantile(scores: np.ndarray, alpha: float) -> float:
    """Split-conformal quantile with the finite-sample (n+1) correction."""
    scores = np.sort(np.asarray(scores, float))
    n = len(scores)
    if n == 0:
        return np.inf
    k = int(np.ceil((n + 1) * (1 - alpha)))
    return float(scores[min(k, n) - 1]) if k <= n else np.inf


def conformal_intervals(y_cal, pred_cal, pred_new, alpha: float, scale: str) -> tuple[np.ndarray, np.ndarray, float]:
    """Intervals from calibration residuals. ``scale``: 'log' (multiplicative) or 'hours' (additive)."""
    y_cal, pred_cal, pred_new = (np.asarray(a, float) for a in (y_cal, pred_cal, pred_new))
    if scale == "log":
        q = conformal_quantile(np.abs(np.log1p(y_cal) - np.log1p(np.clip(pred_cal, 0, None))), alpha)
        z = np.log1p(np.clip(pred_new, 0, None))
        return np.clip(np.expm1(z - q), 0, None), np.expm1(z + q), q
    q = conformal_quantile(np.abs(y_cal - pred_cal), alpha)
    return np.clip(pred_new - q, 0, None), pred_new + q, q
