import streamlit as st
from common import page, report_table

cfg = page("Methodology and limitations")
docs = {"Event definitions": "event_definitions.md", "Methodology": "methodology.md",
        "Validation protocol": "validation_protocol.md", "Limitations": "limitations.md",
        "Data dictionary": "data_dictionary.md"}
tabs = st.tabs(list(docs) + ["Audits from this run"])
for tab, name in zip(tabs[:-1], docs.values(), strict=True):
    with tab:
        path = cfg.root / "docs" / name
        st.markdown(path.read_text() if path.exists() else f"`docs/{name}` not found in this deployment.")
with tabs[-1]:
    for title, name in (("AIS quality checks", "quality_summary"), ("Visit eligibility", "visit_eligibility_flow"),
                        ("Event validation by type", "event_validation_by_type"),
                        ("Feature availability audit", "feature_audit"), ("Simulation invariants", "simulation_invariants")):
        st.subheader(title)
        df = report_table(cfg, name)
        if df.empty:
            st.info("Not available for this run (pending).")
        else:
            st.dataframe(df, hide_index=True, use_container_width=True)
