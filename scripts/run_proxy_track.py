"""Public-data proxy track (docs/public_proxy_protocol.md): clustering detector, frozen clusters,
stability, polygon-vs-cluster agreement, proxy tier, proxy measurements and pre-declared grids.

    uv run python scripts/run_proxy_track.py

Needs the polygon pipeline outputs for both windows (ingest -> quality -> cohort -> events with
configs/research_eval.yaml and configs/research.yaml). The October 2024 window is NOT used.
Writes reports/research/proxy_track/. Every grid cell is written, not only the primary.
"""

from __future__ import annotations

import copy
import glob
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import shapely

from portpulse.config import REPO_ROOT, load_config
from portpulse.events.detector import detect_events
from portpulse.events.stops import (
    ClusterParams,
    StopParams,
    assign_to_frozen,
    build_clusters,
    cluster_episodes,
    downsample,
    params_dict,
    stop_episodes,
    to_ll,
)
from portpulse.geography.geofences import GeofenceSet
from portpulse.proxy import analysis as pa
from portpulse.proxy.facilities import load_geography
from portpulse.vessels.lookup import window_summary

OUT = REPO_ROOT / "reports/research/proxy_track"
WINDOWS = {"development_2024-06-25_27": "configs/research_eval.yaml", "stability_2024-06-11_13": "configs/research.yaml"}
PRIMARY_S, PRIMARY_C = StopParams(), ClusterParams()
GRID_S = [("speed_kn", v) for v in (0.3, 1.0)] + [("min_dwell_min", v) for v in (30.0, 120.0, 240.0)] + \
         [("max_gap_min", v) for v in (15.0, 60.0)] + [("radius_m", 300.0)]
GRID_C = [(e, m) for e in (150.0, 250.0, 400.0) for m in (2, 3) if (e, m) != (250.0, 2)]
DOWNSAMPLE = (5, 10)
GEOFENCES = {"v0.2.0-cfr": "geofences/versions/v0.2.0-cfr.geojson", "v0.3.0-usace": "geofences/versions/v0.3.0-usace.geojson",
             "v0.4.0-enc": "geofences/versions/v0.4.0-enc.geojson"}
POLY_GRID = [("berth_max_sog_knots", v) for v in (0.3, 1.0)] + [("berth_min_minutes", v) for v in (30.0, 120.0)] + \
            [("primary_max_interval_minutes", v) for v in (15.0, 60.0)] + [("entry_definition", "any_boundary")]


def load_window(path):
    cfg = load_config(path)
    w = {"cfg": cfg, "ais": pd.read_parquet(cfg.out("interim", "ais_quality.parquet")),
         "resolved": pd.read_parquet(cfg.out("interim", "ais_cohort.parquet")),
         "visits": pd.read_parquet(cfg.out("processed", "visits.parquet")),
         "events": pd.read_parquet(cfg.out("processed", "events.parquet"))}
    files = sorted(Path(f) for f in glob.glob(str(cfg.path("raw_ais"))))
    w["static"] = pa.static_by_mmsi(window_summary(files, path, GeofenceSet.load(cfg.path("geofences"))))
    w["data_start"] = w["ais"]["timestamp_utc"].min()
    return w


def arrivals_of(events):
    a = events[events["event_type"] == "terminal_arrival"].copy()
    a["mmsi"] = a["vessel_identifier"].str.removeprefix("MMSI").astype("int64")
    return a


def tier_mmsis(tv):
    return set(tv.loc[tv["evidence_tier"] == pa.TIER_PROBABLE, "mmsi"].astype(int))


def cluster_run(dev, stab, sp: StopParams, cp: ClusterParams, geo, ds=None, tier_ids=None):
    """Derive clusters on dev, freeze, assign both windows; metrics for one grid cell."""
    d_ais, s_ais = downsample(dev["ais"], ds), downsample(stab["ais"], ds)
    d_ep = stop_episodes(d_ais, sp)
    d_lab = cluster_episodes(d_ep, cp)
    frozen = build_clusters(d_ep, d_lab, geo, cp)
    d_as = assign_to_frozen(d_ep, frozen, cp.eps_m)
    s_ep = stop_episodes(s_ais, sp)
    s_lab = cluster_episodes(s_ep, cp)
    s_cl = build_clusters(s_ep, s_lab, geo, cp)
    s_as = assign_to_frozen(s_ep, frozen, cp.eps_m)
    s_as["independent_label"] = s_lab.map(dict(zip(s_cl["cluster_id"], s_cl["label"], strict=True))).fillna("noise")
    row = {"downsample_min": ds or 1, **params_dict(sp, cp), "dev_episodes": len(d_ep), "dev_clusters": len(frozen),
           "dev_noise_share": float((d_lab < 0).mean()) if len(d_lab) else None,
           "dev_container_terminal_clusters": int((frozen["label"] == "container_terminal").sum()) if len(frozen) else 0,
           **{f"stability_{k}": v for k, v in pa.stability(frozen, s_cl, s_as).items()}}
    for name, w, ep in (("dev", dev, d_as), ("stab", stab, s_as)):
        m = pa.match_polygon_to_clusters(arrivals_of(w["events"]), ep)
        ids = tier_ids[name] if tier_ids else set(m["mmsi"])
        for k, v in pa.agreement_summary(m, ep, ids).items():
            row[f"{name}_tier_{k}"] = v
        ct = ep[(ep["cluster_label"] == "container_terminal") & ep["mmsi"].isin(ids)]["dwell_observed_hours"]
        row[f"{name}_tier_cluster_dwell_median_h"] = float(ct.median()) if len(ct) else None
    return row, frozen, d_as, s_as


def polygon_run(w, geofence_path, events_cfg, matched_ep, ds=None):
    """Polygon detector under one grid cell. 'Complete' follows the cell's own entry definition;
    'within_interval_limit' applies the cell's primary_max_interval_minutes to both events."""
    geo = GeofenceSet.load(REPO_ROOT / geofence_path)
    ev, vis, _ = detect_events(downsample(w["resolved"], ds), geo, events_cfg)
    m = pa.match_polygon_to_clusters(arrivals_of(ev), matched_ep)
    tv = pa.tier_visits(vis, w["static"], m)
    t = tv[tv["evidence_tier"] == pa.TIER_PROBABLE]
    seaward = events_cfg.get("entry_definition", "any_boundary") == "seaward_entry_line"
    entry_ok = t["entry_crossing_class"].eq("seaward") if seaward else t["entry_utc"].notna()
    complete = t[entry_ok & t["terminal_arrival_utc"].notna() & t["entry_utc"].notna()]
    lim = pd.Timedelta(minutes=events_cfg["primary_max_interval_minutes"])
    within = complete[((complete["entry_latest_utc"] - complete["entry_earliest_utc"]) <= lim)
                      & ((complete["terminal_arrival_latest_utc"] - complete["terminal_arrival_earliest_utc"]) <= lim)]
    e = complete["pre_terminal_elapsed_hours"]
    d = t["berth_occupancy_hours_inferred"].dropna()
    return {"tier_visits": int(len(t)), "tier_vessels": int(t["mmsi"].nunique()),
            "tier_visits_complete": int(len(complete)), "complete_within_interval_limit": int(len(within)),
            "elapsed_median_h": float(e.median()) if len(e) else None,
            "elapsed_iqr_h": [float(e.quantile(.25)), float(e.quantile(.75))] if len(e) else None,
            "dwell_median_h": float(d.median()) if len(d) else None, "dwell_n": int(len(d)),
            "arrivals_by_terminal": t["terminal_id"].value_counts().to_dict()}, tv


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    geo = load_geography()
    dev, stab = (load_window(p) for p in WINDOWS.values())
    # --- primary configuration -----------------------------------------------------------
    row, frozen, d_as, s_as = cluster_run(dev, stab, PRIMARY_S, PRIMARY_C, geo)
    frozen.to_csv(OUT / "frozen_stop_clusters_dev.csv", index=False)
    feats = [{"type": "Feature", "properties": {k: v for k, v in r.items() if k != "hull_wkt_m"},
              "geometry": shapely.geometry.mapping(to_ll(shapely.from_wkt(r["hull_wkt_m"])))}
             for r in frozen.to_dict("records")]
    gj = json.dumps({"type": "FeatureCollection", "name": "frozen_stop_clusters_dev", "params": params_dict(PRIMARY_S, PRIMARY_C),
                     "features": feats}, indent=1, default=str)
    (OUT / "frozen_stop_clusters_dev.geojson").write_text(gj)
    tiers, measures, agreement = {}, {}, {}
    for name, w, ep in (("dev", dev, d_as), ("stab", stab, s_as)):
        m = pa.match_polygon_to_clusters(arrivals_of(w["events"]), ep)
        tv = pa.tier_visits(w["visits"], w["static"], m)
        tiers[name] = tier_mmsis(tv)
        cand = tv[tv["declared_type"].isin(pa.CARGO_TYPES) & (tv["declared_length_m"] >= 150)]
        acc = cand[["visit_id", "mmsi", "terminal_id", "entry_crossing_class", "exit_crossing_class",
                    "terminal_hours_observed", "evidence_tier", "tier_failed_on", "cluster_minus_polygon_min"]]
        acc.to_csv(OUT / f"tier_accounting_{name}.csv", index=False)
        meas = pa.proxy_measurements(tv, w["events"], w["data_start"])
        meas.to_csv(OUT / f"proxy_measurements_{name}.csv", index=False)
        measures[name] = meas
        agreement[name] = {"proxy_tier": pa.agreement_summary(m, ep, tiers[name]),
                           "all_cargo_150m": pa.agreement_summary(m, ep, set(cand["mmsi"].astype(int)))}
        ep.to_csv(OUT / f"stop_episodes_{name}.csv", index=False)
    stab_metrics = {k.removeprefix("stability_"): v for k, v in row.items() if k.startswith("stability_")}
    # --- pre-declared grids --------------------------------------------------------------
    rows = [{"cell": "primary", **cluster_run(dev, stab, PRIMARY_S, PRIMARY_C, geo, tier_ids=tiers)[0]}]
    for k, v in GRID_S:
        sp = StopParams(**{**asdict(PRIMARY_S), k: v})
        rows.append({"cell": f"{k}={v}", **cluster_run(dev, stab, sp, PRIMARY_C, geo, tier_ids=tiers)[0]})
    for e, ms in GRID_C:
        rows.append({"cell": f"eps_m={e},min_samples={ms}",
                     **cluster_run(dev, stab, PRIMARY_S, ClusterParams(e, ms), geo, tier_ids=tiers)[0]})
    for ds in DOWNSAMPLE:
        rows.append({"cell": f"downsample={ds}min", **cluster_run(dev, stab, PRIMARY_S, PRIMARY_C, geo, ds, tiers)[0]})
    pd.DataFrame(rows).to_json(OUT / "sensitivity_cluster_grid.json", orient="records", indent=1, default_handler=str)
    prow = []
    for name, w, ep in (("dev", dev, d_as), ("stab", stab, s_as)):
        base_ev = copy.deepcopy(dict(w["cfg"]["events"]))
        cells = [("primary (v0.4.0-enc)", GEOFENCES["v0.4.0-enc"], base_ev, None)]
        cells += [(f"geofence={g}", p, base_ev, None) for g, p in GEOFENCES.items() if g != "v0.4.0-enc"]
        cells += [(f"{k}={v}", GEOFENCES["v0.4.0-enc"], {**base_ev, k: v}, None) for k, v in POLY_GRID]
        cells += [(f"downsample={ds}min", GEOFENCES["v0.4.0-enc"], base_ev, ds) for ds in DOWNSAMPLE]
        for cell, gpath, evcfg, ds in cells:
            r, _ = polygon_run(w, gpath, evcfg, ep, ds)
            prow.append({"window": name, "cell": cell, **r})
    pd.DataFrame(prow).to_json(OUT / "sensitivity_polygon_grid.json", orient="records", indent=1)
    irow = []
    for name, w, ep in (("dev", dev, d_as), ("stab", stab, s_as)):
        m = pa.match_polygon_to_clusters(arrivals_of(w["events"]), ep)
        for L in (150.0, 200.0):
            for H in (2.0, 4.0):
                for voy in (True, False):
                    tv = pa.tier_visits(w["visits"], w["static"], m, L, H, voy)
                    t = tv[tv["evidence_tier"] == pa.TIER_PROBABLE]
                    c = t[t["entry_crossing_class"].eq("seaward") & t["terminal_arrival_utc"].notna()]
                    irow.append({"window": name, "min_length_m": L, "min_terminal_hours": H, "require_voyage": voy,
                                 "tier_visits": len(t), "tier_vessels": t["mmsi"].nunique(),
                                 "complete_visits": len(c),
                                 "elapsed_median_h": float(c["pre_terminal_elapsed_hours"].median()) if len(c) else None})
    pd.DataFrame(irow).to_csv(OUT / "sensitivity_inclusion.csv", index=False)
    summary = {"protocol": "docs/public_proxy_protocol.md", "windows": WINDOWS, "october_2024_used": False,
               "primary_params": params_dict(PRIMARY_S, PRIMARY_C),
               "frozen_clusters": {"n": int(len(frozen)), "by_label": frozen["label"].value_counts().to_dict(),
                                   "sha256": hashlib.sha256(gj.encode()).hexdigest()},
               "stability": stab_metrics, "agreement_polygon_vs_cluster": agreement,
               "proxy_tier": {n: {"vessels": len(tiers[n]), "visits": int(len(measures[n]))} for n in tiers},
               "evidence_categories_present": ["ais_method_agreement_checked"],
               "evidence_categories_absent": ["government_supported_container (USACE E&C not reachable)",
                                              "ais_manually_reviewed", "externally_aggregate_benchmarked",
                                              "independently_event_time_corroborated"]}
    (OUT / "proxy_track_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
