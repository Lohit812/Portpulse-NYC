"""Empirical findings from real 2023 AIS (saved reports only; nothing is recomputed here)."""

import json

import pandas as pd
import plotly.express as px
import streamlit as st
from common import page

from portpulse.config import REPO_ROOT

cfg = page("Empirical findings — real 2023 AIS (AIS-inferred)", source="saved_real_reports")
R = REPO_ROOT / "reports/research"
TF = R / "target_feasibility/target_feasibility_summary.json"
EXP = R / "expansion_2023/model/expansion_model_summary.json"
DW = R / "dwell_2023/dwell_summary.json"


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


tf, ex, dw = load(TF), load(EXP), load(DW)
if not (tf and ex and dw):
    st.warning("Saved 2023 reports not found (target_feasibility, expansion_2023/model, dwell_2023).")
    st.stop()

st.markdown("""
**Vessel classification used here: `government_supported_container`.** That means an IMO match to the USACE
Entrances & Clearances 2023 inventory with ICST 310. It is government support for the vessel **type**. It is
**not** a fully evidence-verified vessel identity, and it says nothing about event times. Fully verified vessels:
**0**. Independently corroborated events: **0**. See `docs/evidence_tiers.md`.
""")

st.header("A. Harbour transit (pre-terminal elapsed time), AIS-inferred")
t = tf["target_hours"]
c = st.columns(4)
c[0].metric("Median", f"{t['median']:.2f} h")
c[1].metric("IQR", f"{t['p25']:.2f}–{t['p75']:.2f} h")
c[2].metric("Eligible visits", tf["eligible_visits"])
c[3].metric("Visits > 3 h", tf["tail_counts"]["over_3h"])
tr = tf["transit"]
st.caption(f"Along-track distance from the COLREGS entry line to the terminal: median {tr['track_nm']['median']:.1f} nm, "
           f"at a median {tr['mean_speed_kn']['median']:.1f} kn. This is pilotage transit, not waiting. Government-"
           f"container visits from the 2023 pilot and blocks B1–B5.")
st.dataframe(pd.DataFrame({"median elapsed (h)": tr["elapsed_median_by_terminal_h"],
                           "visits": tr["visits_by_terminal"]}), use_container_width=True)

st.subheader("Chronological prediction of transit: negative result (protocol §10)")
m = pd.DataFrame(ex["primary"]["test_metrics"])[["model", "n", "mae", "median_ae", "rmse"]].round(3)
st.dataframe(m, hide_index=True, use_container_width=True)
dec = pd.DataFrame(ex["primary"]["decision_vs_median_baseline"]).T
st.dataframe(dec, use_container_width=True)
st.info("Test week 14–20 Nov 2023, scored once. **No learned model beat the global-median baseline** (95 % "
        "vessel-bootstrap CI of the MAE difference never below 0). The features were confirmed leakage-free by a "
        "time-truncated rebuild (0 of 2,873 values differ).")

st.header("B. Terminal dwell, AIS-inferred, censoring-aware (protocol §11)")
km = pd.DataFrame(dw["kaplan_meier"]).T[["eligible_arrivals", "complete", "censored", "km_median_h",
                                         "naive_complete_median_h", "km_P_over_24h", "km_P_over_48h"]]
st.dataframe(km.astype(float).round(2), use_container_width=True)
st.caption("Kaplan–Meier medians treat stays still running at window end as censored. The naive median of finished "
           "stays is biased low in the 7-day blocks B1–B4. E1–E3 (late Nov–Dec 2023) give every scored arrival "
           "≥ 120 h of follow-up, so nothing is censored there.")
ev_path = R / "dwell_2023/evaluation_stays.parquet"
if ev_path.exists():
    ev = pd.read_parquet(ev_path)
    st.plotly_chart(px.histogram(ev, x="dwell_capped_h", nbins=30,
                                 title=f"AIS-inferred terminal dwell, E1–E3 (n={len(ev)}, all complete) — NOT verified",
                                 labels={"dwell_capped_h": "hours (capped at 120)"}), use_container_width=True)
    st.plotly_chart(px.box(ev, x="terminal_id", y="dwell_capped_h", points="all",
                           title="AIS-inferred terminal dwell by terminal, E1–E3",
                           labels={"dwell_capped_h": "hours", "terminal_id": "terminal"}), use_container_width=True)
g = dw["gate"]
st.warning(f"**Dwell prediction was not performed.** The pre-registered sample-size gate stayed closed: "
           f"{g['counts']['training_complete']} complete training stays < {g['thresholds']['min_training_complete']} "
           f"required. No dwell model was fitted or scored.")

st.header("C. Anchorage occupancy and offshore stops")
rows = [{"window": w, "series": k, "mean vessels/hour": v["mean"], "max": v["max"], "share of hours ≥ 1": v["share_hours_ge1"]}
        for w, o in dw["occupancy"].items() for k, v in o.items() if k.startswith("anchorage__")]
occ = pd.DataFrame(rows)
st.dataframe(occ.pivot(index="series", columns="window", values="mean vessels/hour"), use_container_width=True)
st.caption("Hourly count of vessels whose latest AIS state is ANCHORAGE_CONFIRMED inside the harbour anchorage polygons, "
           "by AIS category. Container ships are rarely there (share of hours with ≥ 1: up to 18.5 % in mid-December).")
off = R / "dwell_2023/pre_entry_offshore_waiting_exploratory.csv"
if off.exists():
    o = pd.read_csv(off)
    o["waited_6h_or_more"] = o["pre_entry_stationary_outside_hours_24h"] >= 6
    s = o.groupby("window").agg(entries=("visit_id", "size"), waited_6h_or_more=("waited_6h_or_more", "sum"))
    st.dataframe(s, use_container_width=True)
    st.caption("EXPLORATORY (not pre-registered): government-container entries that were stationary ≥ 6 h seaward of "
               "the entry line in the 24 h before entering. That waiting lies outside the transit target by construction.")
st.markdown("Reports: `reports/research/target_feasibility/target_feasibility_report.md`, "
            "`reports/research/expansion_2023/expansion_2023_report.md`, "
            "`reports/research/dwell_2023/dwell_and_occupancy_report.md`, "
            "`reports/research/feasibility/research_validity_review_2026-11-13.md`.")
