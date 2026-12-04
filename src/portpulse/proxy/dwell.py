"""Terminal dwell as an outcome, with explicit censoring (docs/public_proxy_protocol.md §11).

Dwell = berth_departure_utc - terminal_arrival_utc of a visit's first terminal call (frozen polygon
detector), capped at 120 h. It is AIS stationary time in a 250 m charted-berth zone, not berth
occupancy from operational records, and not verified.

* Training (B1-B4): complete stays weighted by inverse probability of censoring, w = 1/G(min(d,120)),
  where G(t) is the share of eligible training arrivals whose follow-up to window end is >= t.
* Evaluation (E1-E3): only arrivals with >= 120 h follow-up, so each stay is either complete or
  known to exceed 120 h (scored as 120 h). No weights.
* Every feature is computed as of the prediction time t0 = terminal_arrival_available_utc, with AIS
  vessel attributes and traffic classes taken from AIS received up to t0 (no whole-window statics).
"""

from __future__ import annotations

from functools import partial

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin

from portpulse.evaluation.metrics import cluster_bootstrap_mae, regression_metrics
from portpulse.modeling import models as M
from portpulse.proxy import modeling as pm

CAP_H = 120.0
LOOKBACK = pd.Timedelta(hours=48)
GATE = {"min_training_complete": 80, "min_eval": 60, "min_eval_vessels": 30}
MODEL_ORDER = ["A_weighted_median", "B_terminal_weighted_median", "C_ridge", "E_lightgbm"]
NUMERIC = ["vessel_length_m", "arrival_hour_sin", "arrival_hour_cos", "day_of_week", "elapsed_this_visit_h",
           "anchorage_h_before_arrival", "berth_count_same_terminal", "berth_count_total",
           "arrivals_same_terminal_24h", "anchorage_count"]
CATEGORICAL = ["terminal_id"]


def window_bounds(cfg) -> tuple[pd.Timestamp, pd.Timestamp]:
    a, b = cfg["pilot"]["window_utc"]
    return pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1)


def _first_call_events(visits: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    arr = events[events["event_type"] == "terminal_arrival"].sort_values("estimated_timestamp_utc") \
        .drop_duplicates("visit_id")[["visit_id", "quality_status", "interval_minutes"]] \
        .rename(columns={"quality_status": "arr_quality", "interval_minutes": "arr_interval_min"})
    dep = events[events["event_type"] == "berth_departure"].sort_values("estimated_timestamp_utc") \
        .drop_duplicates("visit_id")[["visit_id", "interval_minutes"]].rename(columns={"interval_minutes": "dep_interval_min"})
    return visits.merge(arr, on="visit_id", how="left").merge(dep, on="visit_id", how="left")


def stays(visits: pd.DataFrame, events: pd.DataFrame, tiers: pd.DataFrame, cfg, scored_dates=None) -> pd.DataFrame:
    """Eligible first-call stays of government_supported_container visits, with outcome and follow-up."""
    start, end = window_bounds(cfg)
    v = _first_call_events(visits.merge(tiers[["visit_id", "gov_tier"]], on="visit_id", how="left"), events)
    v = v[(v["gov_tier"] == pm.GOV) & v["terminal_arrival_utc"].notna()].copy()
    reason = np.select(
        [v["arr_quality"].eq("start_unobserved"), v["arr_interval_min"] > 30, v["left_censored"].astype(bool),
         v["long_gap"].astype(bool), v["berth_departure_utc"].notna() & (v["dep_interval_min"] > 30),
         v["terminal_arrival_utc"] < start + LOOKBACK],
        ["arrival_start_unobserved", "arrival_interval_too_wide", "left_censored", "long_gap",
         "departure_interval_too_wide", "within_48h_lookback"], "")
    if scored_dates is not None:
        d0, d1 = (pd.Timestamp(x, tz="UTC") for x in scored_dates)
        outside = (v["terminal_arrival_utc"] < d0) | (v["terminal_arrival_utc"] >= d1 + pd.Timedelta(days=1))
        reason = np.where((reason == "") & outside, "arrival_date_not_scored_in_this_window", reason)
    v["dwell_exclusion_reason"] = reason
    v["follow_up_h"] = (end - v["terminal_arrival_utc"]).dt.total_seconds() / 3600
    v["complete"] = v["berth_departure_utc"].notna()
    v["dwell_h"] = (v["berth_departure_utc"] - v["terminal_arrival_utc"]).dt.total_seconds() / 3600
    v["dwell_capped_h"] = np.where(v["complete"], np.minimum(v["dwell_h"], CAP_H),
                                   np.where(v["follow_up_h"] >= CAP_H, CAP_H, np.nan))
    return v


def ipcw_weights(train: pd.DataFrame) -> pd.Series:
    """w = 1 / G(min(d, cap)) for complete stays; G from the follow-up of all eligible training arrivals."""
    f = np.sort(train["follow_up_h"].to_numpy(float))
    t = np.minimum(train["dwell_h"].to_numpy(float), CAP_H)
    g = 1 - np.searchsorted(f, t, side="left") / len(f)
    return pd.Series(np.where(train["complete"], 1 / np.clip(g, 1e-9, None), np.nan), index=train.index, name="ipcw")


def kaplan_meier(time_h: np.ndarray, event: np.ndarray) -> pd.DataFrame:
    order = np.argsort(time_h)
    t, e = np.asarray(time_h)[order], np.asarray(event)[order].astype(bool)
    rows, s, n = [], 1.0, len(t)
    for u in np.unique(t[e]):
        at_risk = (t >= u).sum()
        d = ((t == u) & e).sum()
        s *= 1 - d / at_risk
        rows.append({"time_h": float(u), "survival": s, "at_risk": int(at_risk)})
    return pd.DataFrame(rows) if rows else pd.DataFrame({"time_h": [0.0], "survival": [1.0], "at_risk": [n]})


def km_summary(st: pd.DataFrame) -> dict:
    """Kaplan-Meier on eligible stays (censored at window end) beside the naive complete-stay median."""
    time = np.where(st["complete"], np.minimum(st["dwell_h"], CAP_H), np.minimum(st["follow_up_h"], CAP_H))
    km = kaplan_meier(time, st["complete"].to_numpy() & (st["dwell_h"].fillna(np.inf) <= CAP_H))
    surv = lambda h: float(km.loc[km["time_h"] <= h, "survival"].min()) if (km["time_h"] <= h).any() else 1.0  # noqa: E731
    below = km[km["survival"] <= 0.5]
    comp = st.loc[st["complete"], "dwell_h"]
    return {"eligible_arrivals": int(len(st)), "complete": int(st["complete"].sum()),
            "censored": int((~st["complete"]).sum()),
            "km_median_h": float(below["time_h"].iloc[0]) if len(below) else None,
            "km_P_over_24h": surv(24), "km_P_over_48h": surv(48),
            "naive_complete_median_h": float(comp.median()) if len(comp) else None,
            "naive_complete_mean_h": float(comp.mean()) if len(comp) else None}


def anchorage_before(visit_ids, t0s, events: pd.DataFrame) -> pd.Series:
    """Hours of the visit's anchorage episodes that were KNOWN to have ended by the prediction time t0.

    Both the start and the end event must have ``available_time_utc <= t0``. Their estimated times are not
    enough: an episode can be estimated to end before t0 but only be confirmed later, because the detector
    needs release observations. Such an episode is excluded, so no future information enters the feature.
    """
    a = events[events["event_type"].isin(["anchorage_start", "anchorage_end"])].sort_values("estimated_timestamp_utc")
    out = {}
    for vid, t0 in zip(visit_ids, t0s, strict=True):
        g = a[(a["visit_id"] == vid) & (a["available_time_utc"] <= t0)]
        h, start = 0.0, None
        for r in g.itertuples():
            if r.event_type == "anchorage_start":
                start = r.estimated_timestamp_utc
            elif start is not None:
                h += (r.estimated_timestamp_utc - start).total_seconds() / 3600
                start = None
        out[vid] = h
    return pd.Series(out, dtype=float)


def elapsed_known_at(visits: pd.DataFrame, events: pd.DataFrame) -> pd.Series:
    """The visit's pre-terminal elapsed time, only if its harbour-entry event and its terminal-arrival event
    were both available by t0 = terminal_arrival_available_utc; otherwise NaN."""
    ent = events[events["event_type"] == "harbor_entry"][["visit_id", "estimated_timestamp_utc", "available_time_utc"]]
    m = visits[["visit_id", "entry_utc", "terminal_arrival_available_utc", "pre_terminal_elapsed_hours"]].merge(
        ent, left_on=["visit_id", "entry_utc"], right_on=["visit_id", "estimated_timestamp_utc"], how="left")
    ok = m["available_time_utc"].notna() & (m["available_time_utc"] <= m["terminal_arrival_available_utc"])
    return pd.Series(np.where(ok, m["pre_terminal_elapsed_hours"], np.nan), index=m["visit_id"].to_numpy(), dtype=float)


def features(st: pd.DataFrame, events: pd.DataFrame, trace: pd.DataFrame, obs: pd.DataFrame, geo, cfg) -> pd.DataFrame:
    """Features as of t0 = terminal_arrival_available_utc. Traffic counts cover OTHER vessels that are
    AIS cargo 70-79 and >= 150 m according to AIS received up to t0."""
    out = []
    stale = pd.Timedelta(minutes=cfg["events"]["long_gap_minutes"])
    tr = trace.sort_values("timestamp_utc")
    arr_ev = events[events["event_type"] == "terminal_arrival"]
    anch = anchorage_before(st["visit_id"], st["terminal_arrival_available_utc"], events)
    elapsed = elapsed_known_at(st, events)
    for r in st.itertuples():
        t0 = r.terminal_arrival_available_utc
        static = pm.static_as_of(obs, t0)
        cargo = set(pm.proxy_vessels(static).query("classification_status == @pm.CONTEXT_STATUS")["vessel_identifier"])
        cargo.discard(r.vessel_identifier)
        sub = tr[tr["vessel_identifier"].isin(cargo) & (tr["timestamp_utc"] <= t0) & (tr["timestamp_utc"] > t0 - stale)]
        last = sub.drop_duplicates("vessel_identifier", keep="last")
        berth = last[last["state"] == "BERTH_CONFIRMED"]
        labels = geo.label(berth["longitude"].to_numpy(), berth["latitude"].to_numpy(), "terminal_berth", "terminal_id") \
            if len(berth) else np.array([])
        recent = arr_ev[arr_ev["vessel_identifier"].isin(cargo) & (arr_ev["terminal_id"] == r.terminal_id)
                        & (arr_ev["available_time_utc"] <= t0) & (arr_ev["available_time_utc"] > t0 - pd.Timedelta(hours=24))]
        local = t0.tz_convert(cfg["features"]["local_timezone"])
        hour = local.hour + local.minute / 60
        own = static["declared_length_m"].get(int(r.vessel_identifier[4:]), np.nan) if len(static) else np.nan
        out.append({"visit_id": r.visit_id, "prediction_time_utc": t0, "vessel_length_m": float(own) if pd.notna(own) else np.nan,
                    "arrival_hour_sin": np.sin(2 * np.pi * hour / 24), "arrival_hour_cos": np.cos(2 * np.pi * hour / 24),
                    "day_of_week": local.dayofweek, "elapsed_this_visit_h": float(elapsed.get(r.visit_id, np.nan)),
                    "anchorage_h_before_arrival": float(anch.get(r.visit_id, 0.0)),
                    "berth_count_same_terminal": int(sum(lab == r.terminal_id for lab in labels)),
                    "berth_count_total": int(len(berth)), "arrivals_same_terminal_24h": int(len(recent)),
                    "anchorage_count": int((last["state"] == "ANCHORAGE_CONFIRMED").sum()),
                    "avail__traffic": sub["timestamp_utc"].max() if len(sub) else pd.NaT})
    return pd.DataFrame(out)


class WeightedMedian(BaseEstimator, RegressorMixin):
    def __init__(self, group_col: str | None = None) -> None:
        self.group_col = group_col

    @staticmethod
    def _wmedian(y, w) -> float:
        o = np.argsort(y)
        y, w = np.asarray(y)[o], np.asarray(w)[o]
        c = np.cumsum(w)
        return float(y[np.searchsorted(c, c[-1] / 2)])

    def fit(self, X, y, sample_weight=None):
        y = np.asarray(y, float)
        w = np.ones(len(y)) if sample_weight is None else np.asarray(sample_weight, float)
        self.global_ = self._wmedian(y, w)
        self.medians_ = {}
        if self.group_col:
            for k, idx in pd.Series(range(len(y))).groupby(X[self.group_col].astype(str).to_numpy()):
                self.medians_[k] = self._wmedian(y[idx.to_numpy()], w[idx.to_numpy()])
        return self

    def predict(self, X):
        if not self.group_col:
            return np.full(len(X), self.global_)
        return X[self.group_col].astype(str).map(self.medians_).fillna(self.global_).to_numpy(float)


def _fit(make, X, y, w):
    m = make()
    if isinstance(m, WeightedMedian):
        return m.fit(X, y, sample_weight=w)
    return m.fit(X, y, model__sample_weight=w)


def _wmae(y, p, w) -> float:
    return float(np.average(np.abs(np.asarray(y) - np.asarray(p)), weights=w))


def gate(train: pd.DataFrame, ev: pd.DataFrame) -> dict:
    c = {"training_complete": int(train["complete"].sum()), "eval": len(ev),
         "eval_vessels": int(ev["vessel_identifier"].nunique()) if len(ev) else 0}
    reasons = [f"{k} {c[k]} < {GATE['min_' + k]}" for k in ("training_complete", "eval", "eval_vessels")
               if c[k] < GATE["min_" + k]]
    return {"open": not reasons, "counts": c, "reasons": reasons, "thresholds": GATE}


def fit_and_score(train: pd.DataFrame, ev: pd.DataFrame, seed: int, n_trials: int = 20, n_boot: int = 1000) -> dict:
    """train: complete training stays with 'ipcw' and 'block'; ev: evaluation stays (capped outcome)."""
    y = "dwell_capped_h"
    blocks = sorted(train["block"].unique())
    folds = [(train["block"].isin(blocks[:k]), train["block"] == blocks[k]) for k in range(1, len(blocks))]

    def cv(make):
        return float(np.mean([_wmae(train.loc[va, y], _fit(make, train[tr], train.loc[tr, y], train.loc[tr, "ipcw"])
                                    .predict(train[va]), train.loc[va, "ipcw"]) for tr, va in folds]))
    makers = {"A_weighted_median": WeightedMedian, "B_terminal_weighted_median": partial(WeightedMedian, "terminal_id")}
    rows = []
    ridge_cv = {a: cv(partial(M.ridge, NUMERIC, CATEGORICAL, a)) for a in (0.1, 1.0, 10.0, 100.0)}
    alpha = min(ridge_cv, key=ridge_cv.get)
    makers["C_ridge"] = partial(M.ridge, NUMERIC, CATEGORICAL, alpha)
    rng = np.random.default_rng(seed)
    trials = [{}] + [M.sample_lgbm_params(rng) for _ in range(n_trials - 1)]
    scores = [cv(partial(M.lightgbm, NUMERIC, CATEGORICAL, seed, **p)) for p in trials]
    best = trials[int(np.argmin(scores))]
    makers["E_lightgbm"] = partial(M.lightgbm, NUMERIC, CATEGORICAL, seed, **best)
    rows += [{"model": "C_ridge", "trial": a, "cv_weighted_mae_h": s} for a, s in ridge_cv.items()]
    rows += [{"model": "E_lightgbm", "trial": i, "cv_weighted_mae_h": s, "params": str(p or "defaults")}
             for i, (p, s) in enumerate(zip(trials, scores, strict=True))]
    rows += [{"model": n, "trial": 0, "cv_weighted_mae_h": cv(makers[n])} for n in ("A_weighted_median", "B_terminal_weighted_median")]
    preds, metrics = [], []
    for name in MODEL_ORDER:
        m = _fit(makers[name], train, train[y], train["ipcw"])
        p = np.clip(m.predict(ev), 0, CAP_H)
        preds.append(ev[["visit_id", "vessel_identifier", "window", "terminal_id", y, "complete"]].assign(model=name, prediction_h=p))
        metrics.append({"model": name, **regression_metrics(ev[y], p)})
    pr = pd.concat(preds, ignore_index=True).assign(abs_error=lambda d: (d[y] - d["prediction_h"]).abs())
    wide = pr.pivot(index="visit_id", columns="model", values="abs_error")[MODEL_ORDER]
    vessel = pr.drop_duplicates("visit_id").set_index("visit_id").loc[wide.index, "vessel_identifier"]
    boot = cluster_bootstrap_mae(wide, vessel, n_boot, seed)
    decision = {}
    for name in MODEL_ORDER[1:]:
        r = boot[boot["quantity"] == f"MAE[{name}] - MAE[A_weighted_median]"].iloc[0]
        decision[name] = {"mae_model_minus_A": float(r["estimate"]), "ci": [float(r["ci_low"]), float(r["ci_high"])],
                          "beats_median_baseline": bool(r["ci_high"] < 0)}
    return {"predictions": pr, "metrics": pd.DataFrame(metrics), "bootstrap": boot, "cv": pd.DataFrame(rows),
            "chosen": {"ridge_alpha": alpha, "lightgbm_params": best or "defaults"}, "decision": decision}
