"""Proxy-track analysis: evidence tiers, proxy measurements, detector agreement, stability.

All quantities are AIS-inferred proxies. Terminal dwell is time stationary inside a terminal
zone or stop cluster, not a measured berth time; pre-terminal elapsed time is not berth waiting;
recent arrival counts and observed simultaneous occupancy are descriptive, not congestion.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TIER_PROBABLE = "probable_container_terminal_caller"
CARGO_TYPES = range(70, 80)
MATCH_BEFORE_MIN = 60.0     # polygon arrival may precede the cluster episode's earliest start by up to 60 min


def static_by_mmsi(summary: pd.DataFrame) -> pd.DataFrame:
    """One row per MMSI with AIS-declared type and length (self-declared; not evidence)."""
    s = summary.groupby("mmsi").agg(declared_type=("declared_type", "max"),
                                    declared_length_m=("declared_length_m", "max"))
    return s


def match_polygon_to_clusters(arrivals: pd.DataFrame, ep: pd.DataFrame) -> pd.DataFrame:
    """Match each polygon terminal arrival to a container-terminal stop episode of the same MMSI.

    Match = polygon arrival estimate within [episode start_earliest - 60 min, episode last report].
    Returns arrivals with matched episode id and (cluster first report - polygon estimate) minutes.
    """
    ct = ep[ep["cluster_label"] == "container_terminal"]
    out = []
    for a in arrivals.itertuples():
        g = ct[ct["mmsi"] == a.mmsi]
        lo = g["start_earliest_utc"] - pd.Timedelta(minutes=MATCH_BEFORE_MIN)
        hit = g[(lo <= a.estimated_timestamp_utc) & (a.estimated_timestamp_utc <= g["last_obs_utc"])]
        if len(hit):
            h = hit.iloc[(hit["first_obs_utc"] - a.estimated_timestamp_utc).abs().argsort().iloc[0]]
            out.append({"visit_id": a.visit_id, "matched_episode": h["episode_id"],
                        "cluster_minus_polygon_min": (h["first_obs_utc"] - a.estimated_timestamp_utc).total_seconds() / 60,
                        "cluster_facility": h["facility"], "cluster_dwell_hours": h["dwell_observed_hours"]})
        else:
            out.append({"visit_id": a.visit_id, "matched_episode": "", "cluster_minus_polygon_min": np.nan,
                        "cluster_facility": "", "cluster_dwell_hours": np.nan})
    # Row-aligned, not merged on visit_id: a visit with several terminal calls has several arrival
    # events, and a merge would cross-join them (corrected 2026-11-12).
    res = pd.DataFrame(out, columns=["visit_id", "matched_episode", "cluster_minus_polygon_min",
                                     "cluster_facility", "cluster_dwell_hours"]).drop(columns="visit_id")
    return pd.concat([arrivals.reset_index(drop=True), res], axis=1)


def agreement_summary(matched: pd.DataFrame, ep: pd.DataFrame, mmsis: set[int]) -> dict:
    """Polygon vs cluster detector, restricted to `mmsis` (e.g. the proxy tier)."""
    m = matched[matched["mmsi"].isin(mmsis)]
    ct = ep[(ep["cluster_label"] == "container_terminal") & ep["mmsi"].isin(mmsis)]
    used = set(m["matched_episode"]) - {""}
    d = m["cluster_minus_polygon_min"].dropna()
    return {"polygon_arrivals": int(len(m)), "matched": int(m["matched_episode"].ne("").sum()),
            "polygon_only": int(m["matched_episode"].eq("").sum()),
            "cluster_only_episodes": int((~ct["episode_id"].isin(used)).sum()),
            "start_diff_median_min": float(d.median()) if len(d) else None,
            "start_diff_iqr_min": [float(d.quantile(.25)), float(d.quantile(.75))] if len(d) else None,
            "abs_start_diff_p90_min": float(d.abs().quantile(.9)) if len(d) else None}


def first_call_match(matched: pd.DataFrame, visits: pd.DataFrame) -> pd.DataFrame:
    """One matched row per visit: the arrival event at the visit's own terminal arrival (its first
    terminal call). A visit with several terminal calls has several arrival events; merging them all
    would duplicate the visit (a bug in the first proxy-track run, corrected 2026-11-12)."""
    cols = ["visit_id", "cluster_dwell_hours", "matched_episode", "cluster_minus_polygon_min"]
    if matched.empty:
        return pd.DataFrame(columns=cols)
    m = matched.merge(visits[["visit_id", "terminal_arrival_utc"]], on="visit_id", how="left")
    m["_own"] = m["estimated_timestamp_utc"].eq(m["terminal_arrival_utc"])
    m = m.sort_values(["visit_id", "_own", "estimated_timestamp_utc"], ascending=[True, False, True])
    return m.drop_duplicates("visit_id", keep="first")[cols]


def tier_visits(visits: pd.DataFrame, static: pd.DataFrame, matched: pd.DataFrame, min_length_m=150.0,
                min_terminal_hours=2.0, require_voyage=True) -> pd.DataFrame:
    """Per polygon visit: does it satisfy the probable_container_terminal_caller rule?"""
    v = visits.copy()
    v["mmsi"] = v["vessel_identifier"].str.removeprefix("MMSI").astype("int64", errors="ignore")
    v = v.merge(static, left_on="mmsi", right_index=True, how="left")
    v = v.merge(first_call_match(matched, visits), on="visit_id", how="left")
    terminal_hours = np.fmax(v["berth_occupancy_hours_inferred"].fillna(-1), v["cluster_dwell_hours"].fillna(-1))
    cargo = v["declared_type"].isin(CARGO_TYPES)
    long_ = v["declared_length_m"] >= min_length_m
    at_term = v["terminal_arrival_utc"].notna() & (terminal_hours >= min_terminal_hours)
    voyage = v["entry_crossing_class"].eq("seaward") | v["exit_crossing_class"].eq("seaward")
    ok = cargo & long_ & at_term & (voyage if require_voyage else True)
    assert v["visit_id"].is_unique, "tier_visits must keep one row per visit"
    v["evidence_tier"] = np.where(ok, TIER_PROBABLE, "not_in_proxy_tier")
    v["tier_failed_on"] = np.select([~cargo, ~long_, ~at_term, ~voyage if require_voyage else False],
                                    ["declared_type_not_cargo", "length_below_min", "no_terminal_stop_min_hours",
                                     "no_seaward_crossing"], "")
    v["terminal_hours_observed"] = terminal_hours.where(terminal_hours >= 0)
    return v


def proxy_measurements(tv: pd.DataFrame, events: pd.DataFrame, data_start: pd.Timestamp,
                       tier: str = TIER_PROBABLE, tier_column: str = "evidence_tier") -> pd.DataFrame:
    """Proxy quantities for the visits of one tier (recent arrivals and occupancy are counted within
    that tier only). Nothing here is berth waiting or congestion."""
    t = tv[tv[tier_column] == tier].copy()
    t["evidence_tier"] = tier
    arr = t.dropna(subset=["terminal_arrival_utc"])
    rows = []
    for v in t.itertuples():
        ev = events[events["visit_id"] == v.visit_id]
        anch = ev[ev["event_type"].isin(["anchorage_start", "anchorage_end"])].sort_values("estimated_timestamp_utc")
        intervals = []
        for s in anch[anch["event_type"] == "anchorage_start"].itertuples():
            e = anch[(anch["event_type"] == "anchorage_end") & (anch["estimated_timestamp_utc"] >= s.estimated_timestamp_utc)]
            intervals.append(f"{s.zone_name}:{s.estimated_timestamp_utc:%Y-%m-%dT%H:%MZ}.."
                             f"{e['estimated_timestamp_utc'].iloc[0]:%Y-%m-%dT%H:%MZ}" if len(e) else f"{s.zone_name}:open")
        ref = v.entry_utc if pd.notna(v.entry_utc) else v.terminal_arrival_utc
        recent = np.nan
        if pd.notna(ref) and pd.notna(v.terminal_id) and v.terminal_id:
            same = arr[(arr["terminal_id"] == v.terminal_id) & (arr["visit_id"] != v.visit_id)]
            recent = int(((same["terminal_arrival_utc"] < ref) & (same["terminal_arrival_utc"] >= ref - pd.Timedelta(hours=24))).sum())
        occ = np.nan
        if pd.notna(v.terminal_arrival_utc):
            same = arr[(arr["terminal_id"] == v.terminal_id) & (arr["visit_id"] != v.visit_id)]
            dep = same["berth_departure_utc"].fillna(pd.Timestamp.max.tz_localize("UTC"))
            occ = int(((same["terminal_arrival_utc"] <= v.terminal_arrival_utc) & (dep > v.terminal_arrival_utc)).sum())
        dwell_lo = (v.berth_departure_utc - v.terminal_arrival_latest_utc).total_seconds() / 3600 \
            if pd.notna(v.berth_departure_utc) and pd.notna(v.terminal_arrival_latest_utc) else np.nan
        rows.append({
            "visit_id": v.visit_id, "mmsi": v.mmsi, "evidence_tier": v.evidence_tier, "terminal_id": v.terminal_id,
            "harbor_entry_earliest_utc": v.entry_earliest_utc, "harbor_entry_latest_utc": v.entry_latest_utc,
            "entry_crossing_class": v.entry_crossing_class, "anchorage_intervals": "; ".join(intervals),
            "anchorage_hours_inferred": v.anchorage_hours_inferred,
            "terminal_arrival_earliest_utc": v.terminal_arrival_earliest_utc,
            "terminal_arrival_latest_utc": v.terminal_arrival_latest_utc,
            "terminal_dwell_hours_inferred": v.berth_occupancy_hours_inferred,
            "terminal_dwell_lower_hours": dwell_lo,
            "pre_terminal_elapsed_hours": v.pre_terminal_elapsed_hours, "elapsed_lower_hours": v.elapsed_lower_hours,
            "elapsed_upper_hours": v.elapsed_upper_hours,
            "recent_arrivals_same_terminal_24h_before_entry": recent,
            "recent_arrivals_left_censored": bool(pd.notna(ref) and ref - pd.Timedelta(hours=24) < data_start),
            "observed_simultaneous_occupancy_at_arrival": occ,
            "data_quality_category": v.data_quality_category, "left_censored": v.left_censored,
            "right_censored": v.right_censored, "long_gap": v.long_gap,
            "cluster_detector_match": bool(isinstance(v.matched_episode, str) and v.matched_episode != ""),
            "cluster_minus_polygon_arrival_min": v.cluster_minus_polygon_min,
            "evidence_categories": "ais_method_agreement_checked" if isinstance(v.matched_episode, str)
            and v.matched_episode else "ais_single_method"})
    return pd.DataFrame(rows)


def stability(dev_clusters: pd.DataFrame, stab_clusters: pd.DataFrame, stab_assigned: pd.DataFrame) -> dict:
    """Geographic stability of stop clusters between two periods."""
    import shapely
    dev = [(r.cluster_id, shapely.from_wkt(r.hull_wkt_m), r.label) for r in dev_clusters.itertuples()]
    dists, same_label = [], []
    for r in stab_clusters.itertuples():
        h = shapely.from_wkt(r.hull_wkt_m)
        d, lab = min(((h.distance(x), lab_) for _, x, lab_ in dev), default=(np.inf, ""))
        dists.append(d)
        same_label.append(lab == r.label)
    dists = np.array(dists)
    ct = stab_assigned[stab_assigned["independent_label"] == "container_terminal"]
    return {"stability_clusters": int(len(stab_clusters)), "dev_clusters_frozen": int(len(dev_clusters)),
            "stability_clusters_within_250m_of_a_dev_cluster": float((dists <= 250).mean()) if len(dists) else None,
            "label_agreement_of_nearest_dev_cluster": float(np.mean(same_label)) if same_label else None,
            "stability_episodes_assigned_to_frozen_cluster": float((stab_assigned["frozen_cluster"] >= 0).mean()),
            "container_terminal_episodes_assigned_to_frozen_container_cluster":
                float((ct["cluster_label"] == "container_terminal").mean()) if len(ct) else None}
