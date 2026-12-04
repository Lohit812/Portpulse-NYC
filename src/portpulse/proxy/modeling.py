"""Public-proxy modelling experiment (docs/public_proxy_protocol.md §10).

Separate from the strict pipeline: rows are `government_supported_container` visits (USACE E&C,
ICST 310) that meet every frozen primary-eligibility rule EXCEPT the strict vessel-status rule.
`real_modeling_gate()` is never opened or consulted here. The outcome is AIS-inferred
pre-terminal elapsed time: not verified event time, not berth waiting.
"""

from __future__ import annotations

from dataclasses import replace
from functools import partial

import numpy as np
import pandas as pd

from portpulse.evaluation.metrics import (
    cluster_bootstrap_mae,
    conformal_intervals,
    regression_metrics,
)
from portpulse.features.build import FeatureSpec, compute_features, feature_specs
from portpulse.modeling import models as M
from portpulse.modeling.splits import expanding_folds

TARGET = "pre_terminal_elapsed_hours"
GOV = "government_supported_container"
CONTEXT_STATUS = "ais_cargo_150m"           # population counted by traffic features (knowable at t0)
GATE = {"min_fit": 80, "min_calibration": 20, "min_test": 30, "min_test_vessels": 15}
LENGTH_BANDS = [-np.inf, 250, 300, 350, np.inf]
LENGTH_LABELS = ["under_250m", "250_to_299m", "300_to_349m", "350m_plus"]
MODEL_ORDER = ["A_global_median", "B_length_band_median", "C_ridge", "D_hist_gradient_boosting", "E_lightgbm"]
WEATHER_COLUMNS = {"available_time_utc": "datetime64[ns, UTC]", "observation_time_utc": "datetime64[ns, UTC]",
                   "wind_speed_knots": float, "wind_direction_degrees": float, "visibility_nm": float,
                   "precipitation_mm": float, "station_id": object}


def _event_at(events: pd.DataFrame, kind: str, col_time: pd.Series) -> pd.DataFrame:
    e = events[events["event_type"] == kind]
    key = pd.DataFrame({"visit_id": col_time.index, "t": col_time.to_numpy()})
    return key.merge(e, left_on=["visit_id", "t"], right_on=["visit_id", "estimated_timestamp_utc"], how="left")


def proxy_eligibility(visits: pd.DataFrame, events: pd.DataFrame, ecfg: dict) -> pd.Series:
    """Exclusion reason per visit under the frozen detector rules, WITHOUT the vessel-status rule
    ('' = eligible). Mirrors portpulse.events.detector, in the same order."""
    v = visits.set_index("visit_id")
    ent = _event_at(events, "harbor_entry", v["entry_utc"]).drop_duplicates("visit_id").set_index("visit_id")
    arr = _event_at(events, "terminal_arrival", v["terminal_arrival_utc"]).drop_duplicates("visit_id").set_index("visit_id")
    limit = ecfg["primary_max_interval_minutes"]
    seaward = ecfg.get("entry_definition", "any_boundary") == "seaward_entry_line"
    out = {}
    for vid, r in v.iterrows():
        e, a = ent.loc[vid], arr.loc[vid]
        if pd.isna(r["entry_utc"]) or pd.isna(e["event_type"]):
            reason = "entry_not_observed"
        elif seaward and e["crossing_class"] != "seaward":
            reason = {"closure": "entry_via_closure_edge", "ambiguous": "entry_crossing_ambiguous"}.get(
                e["crossing_class"], "entry_line_undocumented")
        elif pd.isna(r["terminal_arrival_utc"]) or pd.isna(a["event_type"]):
            reason = "arrival_censored_at_data_end" if r["right_censored"] else "no_terminal_arrival_detected"
        elif a["quality_status"] == "start_unobserved":
            reason = "arrival_start_not_observed"
        elif e["interval_minutes"] > limit:
            reason = "entry_interval_too_wide"
        elif a["interval_minutes"] > limit:
            reason = "arrival_interval_too_wide"
        else:
            reason = ""
        out[vid] = reason
    return pd.Series(out, name="proxy_exclusion_reason").reindex(visits["visit_id"]).set_axis(visits.index)


def proxy_vessels(static: pd.DataFrame) -> pd.DataFrame:
    """Vessel table for compute_features from AIS static data (self-declared). Only the length is used."""
    s = static.reset_index()
    cargo = s["declared_type"].isin(range(70, 80)) & (s["declared_length_m"] >= 150)
    return pd.DataFrame({"vessel_identifier": "MMSI" + s["mmsi"].astype(str),
                         "length_overall_m": s["declared_length_m"].astype(float), "beam_m": np.nan,
                         "capacity_teu": np.nan, "draft_m": np.nan,
                         "classification_status": np.where(cargo, CONTEXT_STATUS, "other")})


def static_as_of(obs: pd.DataFrame, t0: pd.Timestamp) -> pd.DataFrame:
    """static_by_mmsi() restricted to AIS received at or before t0 (same aggregation: mode of the declared
    type, max of the declared length). `obs` comes from portpulse.vessels.lookup._observations (naive UTC)."""
    from portpulse.vessels.lookup import _mode
    o = obs[obs["t"] <= t0.tz_convert("UTC").tz_localize(None)]
    return o.groupby("mmsi").agg(declared_type=("vessel_type", _mode), declared_length_m=("length", "max"))


def rename_arrival_features(name: str) -> str:
    return name.replace("verified_arrivals_", "cargo150_arrivals_")


def proxy_specs(windows: list[int], terminals: list[str]) -> list[FeatureSpec]:
    """The strict specs, relabelled for the proxy population; excluded features set in_model=False."""
    out = []
    for s in feature_specs(windows, terminals):
        s = replace(s, feature_name=rename_arrival_features(s.feature_name))
        if s.availability_class == "static_attribute":
            s = replace(s, source="AIS static message (self-declared)")
            if s.feature_name != "vessel_length_m":
                s = replace(s, in_model=False, note="no verified source (protocol §10.4)")
        if "OTHER verified" in s.source:
            s = replace(s, source=s.source.replace("OTHER verified container vessels",
                                                   "OTHER vessels declaring AIS type 70-79 and length >= 150 m"))
        if s.feature_name.endswith("_at_arrival"):
            s = replace(s, in_model=False, note="no 2023 weather source acquired (protocol §10.4)")
        out.append(s)
    return out


def implied_speed_flags(rows: pd.DataFrame, ais: pd.DataFrame) -> pd.Series:
    """Protocol §10.9 (S1): AIS observations flagged implied_speed between entry_earliest_utc and
    terminal_arrival_latest_utc of each visit (e.g. two transmitters sharing one MMSI)."""
    flagged = ais[ais["qf_implied_speed"].astype(bool)]
    by = {k: g["timestamp_utc"] for k, g in flagged.groupby("vessel_identifier")}
    out = []
    for r in rows.itertuples():
        t = by.get(r.vessel_identifier)
        out.append(0 if t is None else int(t.between(r.entry_earliest_utc, r.terminal_arrival_latest_utc).sum()))
    return pd.Series(out, index=rows.index, name="implied_speed_flags_entry_to_arrival")


def build_table(block: str, visits: pd.DataFrame, events: pd.DataFrame, trace: pd.DataFrame, static: pd.DataFrame,
                tiers: pd.DataFrame, geo, cfg, ais: pd.DataFrame | None = None) -> pd.DataFrame:
    """Modelling rows of one block: government_supported_container and proxy-eligible."""
    v = visits.copy()
    v["proxy_exclusion_reason"] = proxy_eligibility(v, events, cfg["events"])
    v = v.merge(tiers[["visit_id", "gov_tier", "declared_length_m"]], on="visit_id", how="left")
    rows = v[(v["gov_tier"] == GOV) & (v["proxy_exclusion_reason"] == "")].copy()
    rows["prediction_time_utc"] = rows["entry_latest_utc"]
    rows["implied_speed_flags_entry_to_arrival"] = implied_speed_flags(rows, ais) if ais is not None else np.nan
    vessels = proxy_vessels(static)
    status = dict(zip(vessels["vessel_identifier"], vessels["classification_status"], strict=True))
    ev = events.assign(classification_status=events["vessel_identifier"].map(status).fillna("other"))
    unit = rows["prediction_time_utc"].dtype
    weather = pd.DataFrame({c: pd.Series(dtype=unit if str(t).startswith("datetime") else t)
                            for c, t in WEATHER_COLUMNS.items()})
    feats = compute_features(rows, ev, trace, vessels, weather, geo, cfg["features"], [CONTEXT_STATUS],
                             cfg["events"]["long_gap_minutes"])
    feats = feats.rename(columns=rename_arrival_features)
    for c in ("avail__weather", "weather_observation_time_utc"):     # all-NaT without a weather source
        feats[c] = pd.to_datetime(feats[c], utc=True)
    keep = ["visit_id", "entry_utc", "terminal_arrival_utc", "terminal_arrival_available_utc", "terminal_id", TARGET,
            "elapsed_lower_hours", "elapsed_upper_hours", "data_quality_category", "n_anchorage_episodes",
            "anchorage_hours_inferred", "implied_speed_flags_entry_to_arrival"]
    t = rows[keep].merge(feats, on="visit_id")
    t["length_band"] = pd.cut(t["vessel_length_m"], LENGTH_BANDS, labels=LENGTH_LABELS, right=False).astype(str)
    t["block"] = block
    t["visit_id"] = block + ":" + t["visit_id"].astype(str)
    return t.sort_values("prediction_time_utc").reset_index(drop=True)


def gate(fit: pd.DataFrame, cal: pd.DataFrame, test: pd.DataFrame) -> dict:
    counts = {"fit": len(fit), "calibration": len(cal), "test": len(test),
              "test_vessels": int(test["vessel_identifier"].nunique()) if len(test) else 0}
    reasons = []
    if counts["fit"] < GATE["min_fit"]:
        reasons.append(f"fit {counts['fit']} < {GATE['min_fit']}")
    if counts["calibration"] < GATE["min_calibration"]:
        reasons.append(f"calibration {counts['calibration']} < {GATE['min_calibration']}")
    if counts["test"] < GATE["min_test"]:
        reasons.append(f"test {counts['test']} < {GATE['min_test']}")
    if counts["test_vessels"] < GATE["min_test_vessels"]:
        reasons.append(f"test vessels {counts['test_vessels']} < {GATE['min_test_vessels']}")
    return {"open": not reasons, "counts": counts, "reasons": reasons, "thresholds": GATE}


def _cv_mae(make, df, folds) -> float:
    return float(np.mean([regression_metrics(df.iloc[va][TARGET], make().fit(df.iloc[tr], df.iloc[tr][TARGET])
                                             .predict(df.iloc[va]))["mae"] for tr, va in folds]))


def select_models(fit: pd.DataFrame, numeric: list[str], seed: int, n_trials: int = 20, n_folds: int = 3):
    """Model makers chosen on expanding temporal folds within the fit period only."""
    folds = expanding_folds(fit, n_folds)
    makers = {"A_global_median": M.GlobalMedian, "B_length_band_median": partial(M.GroupedMedian, "length_band")}
    cv = []
    ridge_cv = {a: _cv_mae(partial(M.ridge, numeric, [], a), fit, folds) for a in (0.1, 1.0, 10.0, 100.0)}
    best_alpha = min(ridge_cv, key=ridge_cv.get)
    makers["C_ridge"] = partial(M.ridge, numeric, [], best_alpha)
    makers["D_hist_gradient_boosting"] = partial(M.hist_gb, numeric, [], seed)
    rng = np.random.default_rng(seed)
    trials = [{}] + [M.sample_lgbm_params(rng) for _ in range(n_trials - 1)]
    scores = [_cv_mae(partial(M.lightgbm, numeric, [], seed, **p), fit, folds) for p in trials]
    best = trials[int(np.argmin(scores))]
    makers["E_lightgbm"] = partial(M.lightgbm, numeric, [], seed, **best)
    cv += [{"model": "C_ridge", "trial": a, "cv_mae_hours": s, "params": f"alpha={a}"} for a, s in ridge_cv.items()]
    cv += [{"model": "E_lightgbm", "trial": i, "cv_mae_hours": s, "params": str(p or "defaults")}
           for i, (p, s) in enumerate(zip(trials, scores, strict=True))]
    for name in ("A_global_median", "B_length_band_median", "D_hist_gradient_boosting"):
        cv.append({"model": name, "trial": 0, "cv_mae_hours": _cv_mae(makers[name], fit, folds), "params": "fixed"})
    return makers, pd.DataFrame(cv), {"ridge_alpha": best_alpha, "lightgbm_params": best or "defaults",
                                      "folds": [(len(a), len(b)) for a, b in folds]}


def fit_and_score(fit, cal, test, numeric, seed, n_boot=1000, alpha=0.10):
    makers, cv, chosen = select_models(fit, numeric, seed)
    preds, metrics = [], []
    final = {}
    for name in MODEL_ORDER:
        m = makers[name]().fit(fit, fit[TARGET])
        final[name] = m
        for split, part in (("calibration", cal), ("test", test)):
            preds.append(part[["visit_id", "vessel_identifier", "block", "prediction_time_utc", "terminal_id",
                               "length_band", TARGET, "elapsed_lower_hours", "elapsed_upper_hours"]]
                         .assign(model=name, split=split, prediction_hours=np.clip(m.predict(part), 0, None)))
    p = pd.concat(preds, ignore_index=True)
    t = p[p["split"] == "test"]
    for name in MODEL_ORDER:
        g = t[t["model"] == name]
        metrics.append({"model": name, **regression_metrics(g[TARGET], g["prediction_hours"]),
                        "mae_vs_elapsed_lower_hours": regression_metrics(g["elapsed_lower_hours"], g["prediction_hours"])["mae"],
                        "mae_vs_elapsed_upper_hours": regression_metrics(g["elapsed_upper_hours"], g["prediction_hours"])["mae"]})
    t = t.assign(abs_error=(t[TARGET] - t["prediction_hours"]).abs())
    wide = t.pivot(index="visit_id", columns="model", values="abs_error")[MODEL_ORDER]
    vessel = t.drop_duplicates("visit_id").set_index("visit_id").loc[wide.index, "vessel_identifier"]
    boot = cluster_bootstrap_mae(wide, vessel, n_boot, seed)
    cover = []
    pc = p[(p["split"] == "calibration")]
    for name in ("E_lightgbm", "A_global_median"):
        c, tt = pc[pc["model"] == name], t[t["model"] == name]
        for scale in ("log", "hours"):
            lo, hi, q = conformal_intervals(c[TARGET], c["prediction_hours"], tt["prediction_hours"], alpha, scale)
            inside = (tt[TARGET].to_numpy() >= lo) & (tt[TARGET].to_numpy() <= hi)
            cover.append({"model": name, "scale": scale, "role": "primary" if scale == "log" else "sensitivity",
                          "nominal": 1 - alpha, "n": len(tt), "empirical_coverage": float(inside.mean()),
                          "median_width_hours": float(np.median(hi - lo)), "conformal_q": q})
    return {"predictions": p, "metrics": pd.DataFrame(metrics), "bootstrap": boot, "coverage": pd.DataFrame(cover),
            "cv": cv, "chosen": chosen}


def decision(boot: pd.DataFrame) -> dict:
    """Protocol §10.6: a model beats A only if the 95 % CI of MAE[A] - MAE[model] lies above 0."""
    out = {}
    for name in MODEL_ORDER[1:]:
        r = boot[boot["quantity"] == f"MAE[{name}] - MAE[A_global_median]"]
        if r.empty:
            continue
        r = r.iloc[0]      # MAE[model] - MAE[A]: beating A means the whole CI is below 0
        out[name] = {"mae_model_minus_A": float(r["estimate"]), "ci": [float(r["ci_low"]), float(r["ci_high"])],
                     "beats_median_baseline": bool(r["ci_high"] < 0)}
    return out
