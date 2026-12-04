import plotly.graph_objects as go
import streamlit as st
from common import EVENT_COLOURS, add_geofences, describe_time, page, pick_visit, processed, show

cfg = page("Harbor map")
visit = pick_visit(cfg, "map")
trace = processed(cfg, "ais_states.parquet")
events = processed(cfg, "events.parquet")
tr = trace[trace["visit_id"] == visit["visit_id"]].sort_values("timestamp_utc")
ev = events[events["visit_id"] == visit["visit_id"]]
limit = cfg["events"]["confidence_minutes"]["high"]

fig = go.Figure()
add_geofences(fig, cfg)
fig.add_trace(go.Scatter(x=tr["longitude"], y=tr["latitude"], mode="lines+markers", name="AIS track",
                         marker=dict(size=3), line=dict(color="#1f78b4", width=1),
                         text=tr["timestamp_utc"].dt.strftime("%d %b %H:%M") + " · " + tr["state"], hoverinfo="text"))
gaps = tr[tr["gap_minutes_before"] > cfg["quality"]["gap_minutes"]]
fig.add_trace(go.Scatter(x=gaps["longitude"], y=gaps["latitude"], mode="markers", name="first point after AIS gap",
                         marker=dict(size=12, color="rgba(0,0,0,0)", line=dict(color="red", width=2)),
                         text=[f"gap of {g:.0f} min before this point" for g in gaps["gap_minutes_before"]],
                         hoverinfo="text"))
for e in ev[ev["event_type"].isin(["harbor_entry", "terminal_arrival"])].itertuples():
    near = tr.iloc[(tr["timestamp_utc"] - e.estimated_timestamp_utc).abs().argsort()[:1]]
    fig.add_trace(go.Scatter(
        x=near["longitude"], y=near["latitude"], mode="markers", name=e.event_type,
        marker=dict(size=14, symbol="star", color=EVENT_COLOURS[e.event_type]),
        text=f"{e.event_type}: " + describe_time(e.estimated_timestamp_utc, e.earliest_plausible_timestamp_utc,
                                                 e.latest_plausible_timestamp_utc, limit)
             + f" · confidence {e.confidence_category}", hoverinfo="text"))
fig.update_layout(height=620)
show(cfg, fig, f"Track, geofences and events — {visit['vessel_identifier']}")
st.caption(f"Geofence version {ev['geofence_version'].iloc[0] if len(ev) else 'n/a'} — provisional, hand-drawn zones. "
           "Event markers sit on the nearest observation; hover for the plausible time interval.")
