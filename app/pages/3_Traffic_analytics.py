import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from common import page, processed, show

cfg = page("Traffic analytics")
visits = processed(cfg, "visits.parquet")
events = processed(cfg, "events.parquet")
cohort = visits[visits["classification_status"].isin(cfg["cohort"]["primary_statuses"])]
entered = cohort.dropna(subset=["entry_utc"]).copy()
entered["local"] = entered["entry_utc"].dt.tz_convert(cfg["features"]["local_timezone"])
st.caption("Population: verified container vessels. Other traffic exists in the harbour and is not counted here.")

daily = entered.set_index("entry_utc").resample("D").size().rename("arrivals").reset_index()
show(cfg, px.bar(daily, x="entry_utc", y="arrivals"), "Harbour entries per day (UTC)")

c1, c2 = st.columns(2)
with c1:
    hourly = entered["local"].dt.hour.value_counts().sort_index().rename_axis("local hour").reset_index(name="arrivals")
    show(cfg, px.bar(hourly, x="local hour", y="arrivals"), "Arrival bunching by local hour of day")
with c2:
    gaps = entered["entry_utc"].sort_values().diff().dt.total_seconds().dropna() / 3600
    show(cfg, px.histogram(gaps, nbins=40, labels={"value": "hours between consecutive entries"}),
         "Inter-arrival times")

ev = events[events["classification_status"].isin(cfg["cohort"]["primary_statuses"])]
starts = ev[ev["event_type"] == "anchorage_start"][["visit_id", "estimated_timestamp_utc"]]
ends = ev[ev["event_type"] == "anchorage_end"][["visit_id", "estimated_timestamp_utc"]]
steps = pd.concat([starts.assign(d=1), ends.assign(d=-1)]).sort_values("estimated_timestamp_utc")
steps["vessels"] = np.clip(steps["d"].cumsum(), 0, None)
fig = px.line(steps, x="estimated_timestamp_utc", y="vessels", line_shape="hv")
show(cfg, fig, "Anchorage occupancy proxy (vessels in a confirmed stationary episode inside an anchorage polygon)")

elig = cohort[cohort["primary_eligible"]].copy()
elig["month"] = elig["entry_utc"].dt.strftime("%Y-%m")
c3, c4 = st.columns(2)
with c3:
    show(cfg, px.box(elig, x="terminal_id", y="pre_terminal_elapsed_hours", points="outliers"),
         "Pre-terminal elapsed time by terminal of eventual berth")
with c4:
    show(cfg, px.box(elig, x="month", y="pre_terminal_elapsed_hours", points="outliers"),
         "Pre-terminal elapsed time by month of entry")
st.caption("Elapsed time includes sailing, pilotage, any anchorage and any hold. Longer values are not, by themselves, "
           "evidence of congestion.")
