"""PortPulse NYC dashboard — project overview. Launch:  uv run streamlit run app/Home.py"""

import streamlit as st
import yaml
from common import page, processed, report_table

cfg = page("PortPulse NYC — project overview")

st.subheader("Research questions")
st.markdown("""
1. **Primary.** Can historical AIS trajectories, verified vessel characteristics, weather and recent traffic be used
   to reconstruct and predict container-vessel *pre-terminal elapsed time* in the Port of New York and New Jersey?
2. **Secondary.** Under a calibrated, explicitly simplified discrete-event simulation, how do hypothetical changes in
   arrival patterns and modelled service capacity affect queueing performance?
""")
st.subheader("Primary outcome")
st.code("pre_terminal_elapsed_hours = inferred_terminal_arrival_utc - inferred_harbor_entry_utc")
st.markdown("An operationally defined, AIS-inferred elapsed time. It is **not** berth waiting time, congestion delay, "
            "anchorage waiting caused by berth unavailability, economic loss or avoidable delay.")

c1, c2 = st.columns(2)
with c1:
    st.subheader("Scope")
    st.markdown("- **Where:** harbour approaches, anchorages and container terminals (Newark–Elizabeth, Bayonne, "
                "Staten Island), as drawn in the geofence file\n- **Which vessels:** independently verified container "
                "vessels only\n- **Unit:** one reconstructed visit\n- **Prediction time:** first observation inside "
                "the harbour-entry boundary")
    visits = processed(cfg, "visits.parquet")
    st.metric("Reconstructed visits (all vessels)", len(visits))
    st.metric("Visits eligible for the primary analysis", int(visits["primary_eligible"].sum()))
with c2:
    st.subheader("Data sources in this run")
    sources = yaml.safe_load((cfg.root / "configs" / "data_sources.yml").read_text()) if (
        cfg.root / "configs" / "data_sources.yml").exists() else {"sources": []}
    used = [s for s in sources["sources"] if s.get("used_in_mode") == cfg["mode"]]
    for s in used:
        st.markdown(f"- **{s['name']}** — {s['status']}")
    st.caption("Candidate real-world sources and their licence notes are listed in configs/data_sources.yml.")

st.subheader("Cohort flow")
st.dataframe(report_table(cfg, "cohort_flow"), hide_index=True, use_container_width=True)
st.subheader("Main limitations")
st.markdown("""
- AIS is incomplete: gaps, duplicates and bad positions are flagged, never silently repaired.
- Geofences in this repository are **provisional and unreviewed**.
- Elapsed time mixes sailing, pilotage, anchorage and holds; it cannot be read as congestion.
- Predictive relationships and SHAP values are associations, not causes.
- The queue simulation is an exploratory scenario model with no validation against berth operations.
""")
