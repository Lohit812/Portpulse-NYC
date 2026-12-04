"""Why is AIS-inferred pre-terminal elapsed time ~2.3 h with little variation? (descriptive only)

    uv run python scripts/analyse_target_feasibility.py

Uses the frozen outputs of the 2023 pilot and the five §10 blocks (B1-B5). B5 is used here only
descriptively: no model is fitted or re-scored, and nothing is tuned. Writes
reports/research/target_feasibility/.

For government_supported_container visits (USACE ICST 310) it quantifies:
  * the share excluded by each frozen eligibility rule (strict vessel-status rule set aside);
  * anchorage episodes, long-tail visits and what explains them;
  * event-time uncertainty against the spread of the target;
  * a transit decomposition: along-track distance from the entry line to the terminal zone, and speed;
  * where anchoring happens at all (which AIS categories hold the anchorage states).
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.proxy import modeling as pm

OUT = REPO_ROOT / "reports/research/target_feasibility"
WINDOWS = {"pilot": ("configs/research_2023.yaml", "reports/research/pilot_2023/proxy/tier_visits_2023.parquet")}
WINDOWS |= {b: (f"configs/research_2023_blocks/{b}.yaml",
                f"reports/research/expansion_2023/{b}/proxy/tier_visits_{b}.parquet") for b in ("B1", "B2", "B3", "B4", "B5")}
NM = 1852.0


def _haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * np.arcsin(np.sqrt(a))


def track_metrics(rows: pd.DataFrame, ais: pd.DataFrame) -> pd.DataFrame:
    """Along-track distance and speeds between entry and terminal arrival (non-excluded AIS only)."""
    a = ais[~ais["excluded"]]
    by = {k: g.sort_values("timestamp_utc") for k, g in a[a["vessel_identifier"].isin(rows["vessel_identifier"])]
          .groupby("vessel_identifier")}
    out = []
    for r in rows.itertuples():
        g = by.get(r.vessel_identifier)
        if g is None or pd.isna(r.entry_utc) or pd.isna(r.terminal_arrival_utc):
            out.append({"visit_id": r.visit_id})
            continue
        s = g[(g["timestamp_utc"] >= r.entry_utc) & (g["timestamp_utc"] <= r.terminal_arrival_utc)]
        if len(s) < 2:
            out.append({"visit_id": r.visit_id, "track_points": len(s)})
            continue
        d = _haversine_m(s["latitude"].to_numpy()[:-1], s["longitude"].to_numpy()[:-1],
                         s["latitude"].to_numpy()[1:], s["longitude"].to_numpy()[1:])
        gaps = np.diff(s["timestamp_utc"].to_numpy()).astype("timedelta64[s]").astype(float) / 60
        sog = s["speed_over_ground_knots"]
        out.append({"visit_id": r.visit_id, "track_points": len(s), "track_nm": d.sum() / NM,
                    "max_gap_min": float(gaps.max()), "median_sog_kn": float(sog.median()),
                    "share_points_sog_below_1kn": float((sog < 1).mean()),
                    "share_points_sog_5_to_12kn": float(sog.between(5, 12).mean())})
    return pd.DataFrame(out)


def pre_entry_waiting(rows: pd.DataFrame, cfg) -> pd.DataFrame:
    """Time seaward of the entry line (detector state OUTSIDE_HARBOR, inside the clip box) at < 1 kn in the
    24 h before entry: waiting that the elapsed-time target cannot see, because it starts at the line."""
    tr = pd.read_parquet(cfg.out("processed", "ais_states.parquet"),
                         columns=["vessel_identifier", "timestamp_utc", "state", "speed_knots"])
    tr = tr[tr["vessel_identifier"].isin(rows["vessel_identifier"])]
    by = {k: g.sort_values("timestamp_utc") for k, g in tr.groupby("vessel_identifier")}
    out = []
    for r in rows.itertuples():
        g = by.get(r.vessel_identifier)
        if g is None or pd.isna(r.entry_utc):
            out.append({"visit_id": r.visit_id})
            continue
        s = g[(g["timestamp_utc"] >= r.entry_utc - pd.Timedelta(hours=24)) & (g["timestamp_utc"] < r.entry_utc)]
        dt = s["timestamp_utc"].diff().shift(-1).dt.total_seconds().fillna(0).clip(upper=1800) / 3600
        slow = (s["state"] == "OUTSIDE_HARBOR") & (s["speed_knots"] < 1)
        out.append({"visit_id": r.visit_id, "pre_entry_obs_hours_24h": float(dt.sum()),
                    "pre_entry_stationary_outside_hours_24h": float(dt[slow].sum())})
    return pd.DataFrame(out)


def r2(y: np.ndarray, X: np.ndarray) -> float:
    X = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    return float(1 - (res ** 2).sum() / ((y - y.mean()) ** 2).sum())


def anchorage_categories(cfg, tiers: pd.DataFrame, static: pd.DataFrame) -> pd.DataFrame:
    tr = pd.read_parquet(cfg.out("processed", "ais_states.parquet"), columns=["vessel_identifier", "state", "timestamp_utc"])
    an = tr[tr["state"] == "ANCHORAGE_CONFIRMED"]
    gov = set(tiers.loc[tiers["gov_tier"] == pm.GOV, "mmsi"].astype(int))
    s = static.reset_index()
    cat = {}
    s["declared_type"] = pd.to_numeric(s["declared_type"], errors="coerce").fillna(0)
    s["declared_length_m"] = pd.to_numeric(s["declared_length_m"], errors="coerce").fillna(0)
    for r in s.itertuples():
        t = r.declared_type
        cat[r.mmsi] = ("government_supported_container" if r.mmsi in gov else
                       "other_cargo_70_79_150m" if (70 <= (t or 0) <= 79 and (r.declared_length_m or 0) >= 150) else
                       "tanker_80_89" if 80 <= (t or 0) <= 89 else "other_or_unknown")
    an = an.assign(mmsi=an["vessel_identifier"].str.removeprefix("MMSI").astype(int))
    an["category"] = an["mmsi"].map(cat).fillna("other_or_unknown")
    return an.groupby("category").agg(vessels=("mmsi", "nunique"), state_rows=("mmsi", "size")).reset_index()


def main() -> None:
    import sys
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import run_proxy_track as rpt
    OUT.mkdir(parents=True, exist_ok=True)
    all_rows, anch, flows = [], [], []
    for w, (cpath, tpath) in WINDOWS.items():
        cfg = load_config(cpath)
        win = rpt.load_window(cpath)
        v, ev = win["visits"].copy(), win["events"]
        tiers = pd.read_parquet(REPO_ROOT / tpath)
        v["proxy_exclusion_reason"] = pm.proxy_eligibility(v, ev, cfg["events"])
        v = v.merge(tiers[["visit_id", "gov_tier"]], on="visit_id", how="left")
        gov = v[v["gov_tier"] == pm.GOV].copy()
        gov["window"] = w
        flows.append(gov["proxy_exclusion_reason"].replace("", "eligible").value_counts().rename(w))
        tm = track_metrics(gov, win["ais"])
        gov = gov.merge(tm, on="visit_id", how="left").merge(pre_entry_waiting(gov, cfg), on="visit_id", how="left")
        all_rows.append(gov)
        anch.append(anchorage_categories(cfg, tiers, win["static"]).assign(window=w))
    g = pd.concat(all_rows, ignore_index=True)
    keep = ["window", "visit_id", "vessel_identifier", "terminal_id", "proxy_exclusion_reason", "entry_crossing_class",
            "left_censored", "right_censored", "long_gap", "n_anchorage_episodes", "anchorage_hours_inferred",
            "pre_terminal_elapsed_hours", "elapsed_lower_hours", "elapsed_upper_hours", "entry_earliest_utc",
            "entry_latest_utc", "terminal_arrival_earliest_utc", "terminal_arrival_latest_utc", "track_nm",
            "max_gap_min", "median_sog_kn", "share_points_sog_below_1kn", "share_points_sog_5_to_12kn",
            "pre_entry_obs_hours_24h", "pre_entry_stationary_outside_hours_24h"]
    g[keep].to_csv(OUT / "government_container_visits.csv", index=False)
    flow = pd.concat(flows, axis=1).fillna(0).astype(int)
    flow["total"] = flow.sum(axis=1)
    flow["share_of_government_visits"] = (flow["total"] / flow["total"].sum()).round(4)
    flow.to_csv(OUT / "eligibility_flow.csv")
    an = pd.concat(anch, ignore_index=True)
    an.to_csv(OUT / "anchorage_state_by_category.csv", index=False)

    e = g[g["proxy_exclusion_reason"] == ""].copy()
    y = e["pre_terminal_elapsed_hours"]
    width_e = (e["entry_latest_utc"] - e["entry_earliest_utc"]).dt.total_seconds() / 60
    width_a = (e["terminal_arrival_latest_utc"] - e["terminal_arrival_earliest_utc"]).dt.total_seconds() / 60
    bound_w = (e["elapsed_upper_hours"] - e["elapsed_lower_hours"]) * 60
    anch_v = g[g["n_anchorage_episodes"] > 0]
    tail = e[y > 3.0].copy()
    tail["explanation"] = np.select(
        [tail["n_anchorage_episodes"] > 0, tail["share_points_sog_below_1kn"] > 0.2, tail["max_gap_min"] > 30],
        ["anchorage_episode", "stationary_or_slow_outside_anchorage_polygons", "ais_gap_over_30_min"], "slow_transit")
    tail[keep + ["explanation"]].to_csv(OUT / "long_tail_visits.csv", index=False)
    term = pd.get_dummies(e["terminal_id"]).to_numpy(float)
    ok = e["track_nm"].notna()
    q = lambda s: {k: round(float(s.quantile(p)), 3) for k, p in (("p10", .1), ("p25", .25), ("median", .5), ("p75", .75), ("p90", .9), ("max", 1.0))}  # noqa: E731
    res = {
        "scope": "government_supported_container visits, 2023 pilot + §10 blocks B1-B5 (descriptive; nothing fitted)",
        "government_visits": int(len(g)), "eligible_visits": int(len(e)), "eligible_vessels": int(e["vessel_identifier"].nunique()),
        "eligibility_flow": flow["total"].to_dict(),
        "eligibility_flow_share": flow["share_of_government_visits"].to_dict(),
        "target_hours": {**q(y), "mean": round(float(y.mean()), 3), "sd": round(float(y.std()), 3),
                         "iqr": round(float(y.quantile(.75) - y.quantile(.25)), 3)},
        "tail_counts": {"over_3h": int((y > 3).sum()), "over_4h": int((y > 4).sum()), "over_6h": int((y > 6).sum())},
        "tail_explanations": tail["explanation"].value_counts().to_dict(),
        "anchorage": {"government_visits_with_anchorage": int(len(anch_v)),
                      "share_of_government_visits": round(len(anch_v) / len(g), 4),
                      "of_which_eligible": int((anch_v["proxy_exclusion_reason"] == "").sum()),
                      "exclusion_reasons_of_anchored": anch_v["proxy_exclusion_reason"].replace("", "eligible")
                      .value_counts().to_dict(),
                      "eligible_with_anchorage_elapsed_h": sorted(round(float(x), 2) for x in
                                                                 e.loc[e["n_anchorage_episodes"] > 0, "pre_terminal_elapsed_hours"]),
                      "anchored_but_censored_or_unobserved_entry": int(anch_v["proxy_exclusion_reason"].isin(
                          ["entry_not_observed", "arrival_censored_at_data_end", "no_terminal_arrival_detected"]).sum())},
        "event_uncertainty_minutes": {"entry_interval": q(width_e), "arrival_interval": q(width_a),
                                      "elapsed_bounds_width": q(bound_w),
                                      "elapsed_bounds_width_as_share_of_target_sd": round(float(bound_w.median() / 60 / y.std()), 4)},
        "transit": {"track_nm": q(e.loc[ok, "track_nm"]),
                    "mean_speed_kn": q(e.loc[ok, "track_nm"] / y[ok]),
                    "median_points_sog_5_to_12kn": round(float(e["share_points_sog_5_to_12kn"].median()), 3),
                    "r2_elapsed_on_track_nm": round(r2(y[ok].to_numpy(), e.loc[ok, ["track_nm"]].to_numpy()), 3),
                    "r2_elapsed_on_terminal": round(r2(y.to_numpy(), term[:, 1:]), 3),
                    "elapsed_median_by_terminal_h": e.groupby("terminal_id")["pre_terminal_elapsed_hours"].median().round(2).to_dict(),
                    "visits_by_terminal": e["terminal_id"].value_counts().to_dict()},
        "pre_entry_waiting_seaward_of_line_24h": {
            "visits_with_any_observation": int((e["pre_entry_obs_hours_24h"] > 0).sum()),
            "median_observed_hours": round(float(e["pre_entry_obs_hours_24h"].median()), 2),
            "visits_with_ge_1h_stationary": int((e["pre_entry_stationary_outside_hours_24h"] >= 1).sum()),
            "visits_with_ge_6h_stationary": int((e["pre_entry_stationary_outside_hours_24h"] >= 6).sum()),
            "stationary_hours": q(e["pre_entry_stationary_outside_hours_24h"].fillna(0))},
        "anchorage_state_holders": an.groupby("category")[["vessels", "state_rows"]].sum().to_dict("index"),
    }
    (OUT / "target_feasibility_summary.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
