"""2023 public-proxy pilot (docs/public_proxy_protocol.md §8): window 2023-06-13..15, aligned with
the USACE Entrances & Clearances 2023 inventory. Everything is applied FROZEN; nothing is tuned.

    uv run python scripts/run_pilot_2023.py                       # the pilot (§8)
    uv run python scripts/run_pilot_2023.py --config configs/research_2023_blocks/B1.yaml   # a §10 block
    uv run python scripts/run_pilot_2023.py --config configs/research_2023_dwell/E1.yaml    # a §11 window

Needs: the polygon pipeline run with configs/research_2023.yaml (ingest -> quality -> cohort ->
events), the frozen 2024 stop clusters in reports/research/proxy_track/, and
data/raw/usace_ec/Entrances_Clearances_2023.xlsx. Writes reports/research/pilot_2023/proxy/.

What it reports (§8): government_supported_container vs probable_container_terminal_caller
membership; proxy measurements per tier, kept separate; polygon-vs-cluster agreement; cross-year
stability of the frozen 2024 clusters; and the E&C NY/NJ ICST-310 counts for the same three days
as an aggregate CONTEXT check (a CBP entrance is not an AIS terminal arrival). No vessel is
promoted to verified_container; the strict cohort is untouched.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.events.stops import (
    assign_to_frozen,
    build_clusters,
    cluster_episodes,
    params_dict,
    stop_episodes,
)
from portpulse.proxy import analysis as pa
from portpulse.proxy import usace_ec
from portpulse.proxy.facilities import load_geography

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_proxy_track as rpt  # noqa: E402  (frozen primary parameters and window loader)

CONFIG = "configs/research_2023.yaml"
EC_PATH = REPO_ROOT / "data/raw/usace_ec/Entrances_Clearances_2023.xlsx"
FROZEN_DIR = REPO_ROOT / "reports/research/proxy_track"
OUT = REPO_ROOT / "reports/research/pilot_2023/proxy"
DAYS = ("2023-06-13", "2023-06-15")
GOV = "government_supported_container"
GOV_TIERS = (GOV, "government_supported_roro_container", "government_supported_non_container")


def load_frozen() -> pd.DataFrame:
    """The 2024 development clusters, checked against the hash recorded when they were frozen."""
    recorded = json.loads((FROZEN_DIR / "proxy_track_summary.json").read_text())["frozen_clusters"]["sha256"]
    actual = hashlib.sha256((FROZEN_DIR / "frozen_stop_clusters_dev.geojson").read_bytes()).hexdigest()
    if actual != recorded:
        raise SystemExit(f"frozen clusters changed since they were frozen: {actual} != {recorded}")
    return pd.read_csv(FROZEN_DIR / "frozen_stop_clusters_dev.csv")


def raw_static(cfg) -> pd.DataFrame:
    """MMSI, time and AIS-declared IMO from the clipped MarineCadastre rows (self-declared)."""
    parts = [pd.read_csv(f, usecols=["MMSI", "BaseDateTime", "IMO"], dtype=str)
             for f in sorted(glob.glob(str(cfg.path("raw_ais"))))]
    r = pd.concat(parts, ignore_index=True)
    r["mmsi"] = pd.to_numeric(r["MMSI"], errors="coerce").astype("Int64")
    r["t"] = pd.to_datetime(r["BaseDateTime"], utc=True, errors="coerce")
    return r.rename(columns={"IMO": "imo"})[["mmsi", "t", "imo"]]


def match_government(tv: pd.DataFrame, static: pd.DataFrame, ec: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    by = {k: g for k, g in static.groupby("mmsi")}
    rows = []
    for v in tv.itertuples():
        g = by.get(v.mmsi, static.iloc[:0])
        g = g[(g["t"] >= v.first_inside_utc) & (g["t"] <= v.last_inside_utc)]
        imo, why = usace_ec.ais_imo_for_visit(g)
        dep = v.berth_departure_utc if pd.notna(v.berth_departure_utc) else v.exit_utc
        m = usace_ec.match_visit(imo, v.terminal_arrival_utc, dep, ec, mask)
        rows.append({"visit_id": v.visit_id, "ais_imo": imo, "ais_imo_reason": why, "gov_status": m["status"],
                     "gov_tier": m["tier"] or "not_government_supported", "gov_icst": m["icst"],
                     "gov_matched_rows": m["matched_rows"], "gov_matched_dates": m.get("matched_dates", "")})
    return tv.merge(pd.DataFrame(rows), on="visit_id", how="left")


def ec_window_counts(ec: pd.DataFrame, mask: pd.Series, static: pd.DataFrame, tv: pd.DataFrame, days=DAYS) -> dict:
    lo, hi = (pd.Timestamp(d, tz="UTC") for d in days)
    w = ec[mask & ec["date"].between(lo, hi)]
    out = {}
    ais_imos = set(pd.to_numeric(static["imo"].astype(str).str.upper().str.removeprefix("IMO"), errors="coerce")
                   .dropna().astype(int))
    for kind in ("entrance", "clearance"):
        for code in (310, 338):
            k = w[(w["kind"] == kind) & (w["icst"] == code)]
            imos = set(k["imo"].dropna().astype(int))
            out[f"{kind}_icst{code}"] = {
                "rows": int(len(k)), "distinct_imo": len(imos), "rows_missing_imo": int(k["imo"].isna().sum()),
                "imo_broadcast_in_clipped_ais": len(imos & ais_imos),
                "imo_on_a_polygon_visit": len(imos & set(tv["ais_imo"].dropna().astype(int))),
                "imo_on_probable_tier_visit": len(imos & set(tv.loc[tv["evidence_tier"] == pa.TIER_PROBABLE, "ais_imo"]
                                                             .dropna().astype(int))),
                "imo_on_government_container_visit": len(imos & set(tv.loc[tv["gov_tier"] == GOV, "ais_imo"]
                                                                    .dropna().astype(int)))}
    arr = tv[tv["terminal_arrival_utc"].between(lo, hi + pd.Timedelta(days=1))]
    out["ais_terminal_arrivals_in_days"] = {
        "probable_tier": int((arr["evidence_tier"] == pa.TIER_PROBABLE).sum()),
        "government_supported_container": int((arr["gov_tier"] == GOV).sum()),
        "both": int(((arr["evidence_tier"] == pa.TIER_PROBABLE) & (arr["gov_tier"] == GOV)).sum())}
    out["note"] = ("E&C dates are calendar days of a CBP entrance/clearance filing, not AIS events; counts are "
                   "context for coverage, never event accuracy.")
    return out


def describe(meas: pd.DataFrame) -> dict:
    if meas.empty:
        return {"visits": 0}
    seaward = meas[meas["entry_crossing_class"].eq("seaward") & meas["pre_terminal_elapsed_hours"].notna()]
    e, d = seaward["pre_terminal_elapsed_hours"], meas["terminal_dwell_hours_inferred"].dropna()
    q = lambda s: [float(s.quantile(.25)), float(s.quantile(.75))] if len(s) else None  # noqa: E731
    return {"visits": int(len(meas)), "vessels": int(meas["mmsi"].nunique()),
            "complete_seaward_elapsed_n": int(len(e)), "elapsed_median_h": float(e.median()) if len(e) else None,
            "elapsed_iqr_h": q(e), "dwell_n": int(len(d)), "dwell_median_h": float(d.median()) if len(d) else None,
            "dwell_iqr_h": q(d), "with_anchorage": int(meas["anchorage_intervals"].ne("").sum()),
            "cluster_detector_match": int(meas["cluster_detector_match"].sum())}


def main(config: str = CONFIG, days=DAYS, out: Path = OUT, tag: str = "2023") -> dict:
    OUT = out  # noqa: N806
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config(config)
    w = rpt.load_window(config)
    geo, frozen = load_geography(), load_frozen()
    sp, cp = rpt.PRIMARY_S, rpt.PRIMARY_C
    ep = stop_episodes(w["ais"], sp)
    lab = cluster_episodes(ep, cp)
    own = build_clusters(ep, lab, geo, cp)
    ep = assign_to_frozen(ep, frozen, cp.eps_m)
    ep["independent_label"] = lab.map(dict(zip(own["cluster_id"], own["label"], strict=True))).fillna("noise")
    ep.to_csv(OUT / f"stop_episodes_{tag}.csv", index=False)
    stability = pa.stability(frozen, own, ep)

    matched = pa.match_polygon_to_clusters(rpt.arrivals_of(w["events"]), ep)
    tv = pa.tier_visits(w["visits"], w["static"], matched)

    ec, prov = usace_ec.load(EC_PATH, "auto", year=2023)
    mask = usace_ec.nynj(ec)
    static = raw_static(cfg)
    tv = match_government(tv, static, ec, mask)
    keep = ["visit_id", "mmsi", "terminal_id", "terminal_arrival_utc", "berth_departure_utc", "exit_utc",
            "entry_crossing_class", "declared_type", "declared_length_m", "evidence_tier", "tier_failed_on",
            "ais_imo", "ais_imo_reason", "gov_status", "gov_tier", "gov_icst", "gov_matched_rows", "gov_matched_dates"]
    tv[keep].to_csv(OUT / f"tier_membership_{tag}.csv", index=False)

    at_term = tv[tv["terminal_arrival_utc"].notna()]
    xt_visits = pd.crosstab(at_term["gov_tier"], at_term["evidence_tier"], margins=True)
    xt_status = pd.crosstab(at_term["gov_status"], at_term["evidence_tier"], margins=True)
    xt_visits.to_csv(OUT / "crosstab_tiers_terminal_visits.csv")
    xt_status.to_csv(OUT / "crosstab_gov_status_terminal_visits.csv")
    ves = at_term.groupby("mmsi").agg(prob=("evidence_tier", lambda s: (s == pa.TIER_PROBABLE).any()),
                                      gov=("gov_tier", lambda s: (s == GOV).any()))
    xt_vessels = pd.crosstab(ves["gov"].map({True: GOV, False: "not_" + GOV}),
                             ves["prob"].map({True: pa.TIER_PROBABLE, False: "not_in_proxy_tier"}), margins=True)
    xt_vessels.to_csv(OUT / "crosstab_tiers_terminal_vessels.csv")

    measures = {pa.TIER_PROBABLE: pa.proxy_measurements(tv, w["events"], w["data_start"])}
    for t in GOV_TIERS:
        measures[t] = pa.proxy_measurements(tv, w["events"], w["data_start"], tier=t, tier_column="gov_tier")
    for t, m in measures.items():
        m.to_csv(OUT / f"proxy_measurements_{t}.csv", index=False)
    cand = tv[tv["declared_type"].isin(pa.CARGO_TYPES) & (tv["declared_length_m"] >= 150)]
    agreement = {
        pa.TIER_PROBABLE: pa.agreement_summary(matched, ep, set(tv.loc[tv["evidence_tier"] == pa.TIER_PROBABLE, "mmsi"])),
        GOV: pa.agreement_summary(matched, ep, set(tv.loc[tv["gov_tier"] == GOV, "mmsi"])),
        "all_cargo_150m": pa.agreement_summary(matched, ep, set(cand["mmsi"].astype(int)))}

    summary = {
        "protocol": "docs/public_proxy_protocol.md §8/§10", "window_utc": list(days), "config": config,
        "ais_days_present": sorted(Path(f).name for f in glob.glob(str(cfg.path("raw_ais")))),
        "october_2024_used": False, "frozen": {
            "stop_and_cluster_params": params_dict(sp, cp), "clusters_from": "2024-06-25..27 (development)",
            "n_frozen_clusters": int(len(frozen)), "geofence": str(cfg.path("geofences").name),
            "ec_match_rule": "portpulse.proxy.usace_ec (port 398, +/-3 days, single valid AIS IMO, single ICST)"},
        "usace_ec": {k: prov[k] for k in ("file", "sha256", "rows", "rows_unparsed_date", "rows_missing_imo")},
        "polygon_visits": int(len(tv)), "visits_with_terminal_arrival": int(len(at_term)),
        "ais_imo_reason_counts_terminal_visits": at_term["ais_imo_reason"].value_counts().to_dict(),
        "gov_status_counts_terminal_visits": at_term["gov_status"].value_counts().to_dict(),
        "crosstab_terminal_visits": json.loads(xt_visits.to_json()),
        "crosstab_terminal_vessels": json.loads(xt_vessels.to_json()),
        "cross_year_stability_of_frozen_2024_clusters": stability,
        "agreement_polygon_vs_cluster": agreement,
        "measurements_by_tier": {t: describe(m) for t, m in measures.items()},
        "ec_aggregate_context": ec_window_counts(ec, mask, static, tv, days),
        "strict_cohort": json.loads(cfg.out("processed", "cohort_evidence_status.json").read_text()),
        "verified_container_promotions": 0,
        "evidence_categories_present": ["ais_method_agreement_checked", "government_inventory_type_supported"],
        "evidence_categories_absent": ["ais_manually_reviewed", "independently_event_time_corroborated",
                                       "verified_container (strict two-source rule)"]}
    (OUT / f"pilot_{tag}_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    tv.to_parquet(OUT / f"tier_visits_{tag}.parquet", index=False)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=CONFIG)
    a = ap.parse_args()
    if a.config == CONFIG:
        res = main()
    else:
        c = load_config(a.config)
        b = c["pilot"]["block"]
        res = main(a.config, tuple(c["pilot"]["window_utc"]), c.path("reports") / "proxy", b)
    print(json.dumps(res, indent=2, default=str))
