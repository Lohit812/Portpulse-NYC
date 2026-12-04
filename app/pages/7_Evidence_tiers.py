"""Evidence tiers and the public-data proxy track (real AIS). Every number is labelled with its tier."""

import json

import pandas as pd
import plotly.express as px
import streamlit as st
from common import page

from portpulse.config import REPO_ROOT

cfg = page("Evidence tiers and public-data proxy track", source="saved_real_reports")
PROXY = REPO_ROOT / "reports/research/proxy_track"
VALID = REPO_ROOT / "reports/research/validated_dataset/validated_dataset_summary.json"
PILOT = REPO_ROOT / "reports/research/pilot_2023/proxy"
BTS = PROXY / "bts_benchmark.json"
EXPANSION = REPO_ROOT / "reports/research/expansion_2023/model/expansion_model_summary.json"

st.warning("**REAL AIS, PROXY EVIDENCE.** This page reads `reports/research/proxy_track/` whatever configuration is "
           "selected. These are vessels and visits identified by **AIS self-declaration and stop behaviour**. They are "
           "**not independently verified container ships**. The quantities are AIS-inferred proxies: terminal dwell is "
           "not measured berth time, pre-terminal elapsed time is not berth waiting, and nothing here is causal congestion.")

st.subheader("Evidence ladder: these categories are not interchangeable")
ladder = pd.DataFrame([
    ("synthetic_ground_truth_validated", "Synthetic demo only", "Detector accuracy against generated truth", "yes (synthetic)"),
    ("ais_method_agreement_checked", "Real AIS", "Polygon and stop-cluster detectors agree on the same AIS", "yes"),
    ("ais_manually_reviewed", "Real AIS", "A named person reviewed the track (agreement, not accuracy)", "no (0 reviews)"),
    ("government_inventory_type_supported", "Real AIS + USACE E&C 2023", "Vessel TYPE supported by an IMO match to the "
     "government inventory (ICST 310); says nothing about event times", "yes (2023 pilot only)"),
    ("externally_aggregate_benchmarked", "Real AIS vs BTS", "Aggregate plausibility against compatible official statistics",
     "partly: the E&C reading reproduces BTS's NY/NJ 2023 call count exactly; no compatible dwell benchmark"),
    ("independently_event_time_corroborated", "Real AIS vs records", "Event times confirmed by operational records",
     "no (0 records)"),
], columns=["category", "data", "meaning", "achieved today"])
st.dataframe(ladder, hide_index=True, use_container_width=True)

st.subheader("Vessel evidence tiers: separate samples, never pooled")
summary = json.loads((PROXY / "proxy_track_summary.json").read_text()) if (PROXY / "proxy_track_summary.json").exists() else {}
valid = json.loads(VALID.read_text()) if VALID.exists() else {}
rows = [{"tier": "verified_container", "rule": "evidence ledger + human review", "vessels": valid.get(
    "vessels_independently_verified", 0), "status": "strict track"},
]
pilot = json.loads((PILOT / "pilot_2023_summary.json").read_text()) if (PILOT / "pilot_2023_summary.json").exists() else {}
if pilot:
    for t, d in pilot["measurements_by_tier"].items():
        rule = ("USACE E&C 2023 IMO match, port 398, ±3 days, single ICST" if t.startswith("government")
                else "AIS type 70-79, ≥150 m, ≥2 h at a container-terminal location, seaward crossing")
        rows.append({"tier": f"{t} (2023 pilot)", "rule": rule, "vessels": d.get("vessels", 0),
                     "status": f"{d.get('visits', 0)} visits; NOT verified_container"})
else:
    rows.append({"tier": "government_supported_container", "rule": "USACE E&C IMO match, ICST 310, port 398, ±3 days",
                 "vessels": None, "status": "2023 pilot outputs not found"})
for w, v in summary.get("proxy_tier", {}).items():
    rows.append({"tier": f"probable_container_terminal_caller ({w})",
                 "rule": "AIS type 70-79, ≥150 m, ≥2 h at a container-terminal location, seaward crossing",
                 "vessels": v["vessels"], "status": f"{v['visits']} visits; NOT verified"})
st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

if pilot:
    st.subheader("2023 pilot (2023-06-13..15): government tier vs AIS proxy tier, terminal visits")
    st.dataframe(pd.DataFrame(pilot["crosstab_terminal_visits"]), use_container_width=True)
    st.caption("Rows: USACE-supported type (ICST 310 container, 338 Ro/Ro container, other). Columns: AIS proxy tier. "
               "Both tiers are kept separate; neither makes a vessel verified_container.")
    st.dataframe(pd.DataFrame(pilot["agreement_polygon_vs_cluster"]).T, use_container_width=True)
    st.json({"cross_year_stability_of_frozen_2024_clusters": pilot["cross_year_stability_of_frozen_2024_clusters"],
             "ec_aggregate_context (not event accuracy)": pilot["ec_aggregate_context"]})
    g = PILOT / "proxy_measurements_government_supported_container.csv"
    if g.exists():
        m = pd.read_csv(g)
        st.plotly_chart(px.histogram(m, x="pre_terminal_elapsed_hours", nbins=20,
                                     title="AIS-inferred pre-terminal elapsed time — GOVERNMENT-SUPPORTED TYPE (2023), "
                                           "event times NOT verified"), use_container_width=True)
if EXPANSION.exists():
    ex = json.loads(EXPANSION.read_text())
    st.subheader("2023 expansion: chronological holdout on the government-supported container tier (protocol §10)")
    st.warning("PROXY EXPERIMENT. Rows are government_supported_container visits (USACE ICST 310); the target is "
               "AIS-inferred pre-terminal elapsed time, not verified event time and not berth waiting. The strict "
               "modelling gate is untouched.")
    st.dataframe(pd.DataFrame(ex["blocks"]).drop(columns=["seed"], errors="ignore"), hide_index=True,
                 use_container_width=True)
    for key in ("primary", "sensitivity_S1"):
        r = ex[key]
        st.markdown(f"**{r['analysis']}** — gate {'open' if r['gate']['open'] else 'CLOSED'}: {r['gate']['counts']}")
        if r["gate"]["open"]:
            st.dataframe(pd.DataFrame(r["test_metrics"]), hide_index=True, use_container_width=True)
            st.dataframe(pd.DataFrame(r["decision_vs_median_baseline"]).T, use_container_width=True)
            st.dataframe(pd.DataFrame(r["interval_coverage"]), hide_index=True, use_container_width=True)

if BTS.exists():
    st.subheader("BTS comparisons (only 'compatible' rows are comparisons; the rest are context)")
    b = json.loads(BTS.read_text())
    st.dataframe(pd.DataFrame([{k: r.get(k) for k in ("id", "comparison", "value", "unit", "agreement")}
                               for r in b["benchmarks"]]), hide_index=True, use_container_width=True)
    st.caption(b["conclusion"])

if summary:
    st.subheader("Detector agreement (category: ais_method_agreement_checked)")
    ag = pd.DataFrame({w: d["all_cargo_150m"] for w, d in summary["agreement_polygon_vs_cluster"].items()}).T
    st.dataframe(ag, use_container_width=True)
    st.caption("Both detectors read the same AIS, so agreement is a consistency check, not accuracy.")
    st.subheader("Temporal stability of stop clusters (development → stability period)")
    st.json(summary["stability"])

for w, label in (("dev", "development 2024-06-25..27"), ("stab", "stability 2024-06-11..13")):
    f = PROXY / f"proxy_measurements_{w}.csv"
    if f.exists():
        m = pd.read_csv(f)
        st.subheader(f"Proxy measurements, probable_container_terminal_caller tier — {label} (n = {len(m)})")
        fig = px.histogram(m, x="pre_terminal_elapsed_hours", nbins=20,
                           title="AIS-inferred pre-terminal elapsed time — PROXY TIER, NOT VERIFIED")
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(m[["visit_id", "terminal_id", "pre_terminal_elapsed_hours", "terminal_dwell_hours_inferred",
                        "observed_simultaneous_occupancy_at_arrival", "data_quality_category",
                        "cluster_detector_match", "evidence_tier", "evidence_categories"]], hide_index=True)

grid = PROXY / "sensitivity_polygon_grid.json"
if grid.exists():
    st.subheader("Sensitivity (pre-declared grid, every cell shown)")
    st.dataframe(pd.read_json(grid), hide_index=True, use_container_width=True)
