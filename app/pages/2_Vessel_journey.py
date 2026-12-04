import plotly.graph_objects as go
import streamlit as st
from common import EVENT_COLOURS, describe_time, page, pick_visit, processed, show

cfg = page("Vessel journey explorer")
visit = pick_visit(cfg, "journey")
trace = processed(cfg, "ais_states.parquet")
events = processed(cfg, "events.parquet")
tr = trace[trace["visit_id"] == visit["visit_id"]].sort_values("timestamp_utc")
ev = events[events["visit_id"] == visit["visit_id"]].sort_values("estimated_timestamp_utc")
limit = cfg["events"]["confidence_minutes"]["high"]

c = st.columns(4)
if visit["primary_eligible"]:
    c[0].metric("Pre-terminal elapsed time", f"{visit['pre_terminal_elapsed_hours']:.2f} h",
                help="AIS-inferred elapsed time; not berth waiting or congestion delay")
    c[1].metric("Plausible range", f"{visit['elapsed_lower_hours']:.2f} – {visit['elapsed_upper_hours']:.2f} h")
else:
    c[0].metric("Pre-terminal elapsed time", "not in primary analysis")
    c[1].metric("Reason", visit["exclusion_reason"])
c[2].metric("Inferred anchorage episodes", int(visit["n_anchorage_episodes"]))
c[3].metric("Data quality category", visit["data_quality_category"])

fig = go.Figure()
for state, g in tr.groupby("state"):
    fig.add_trace(go.Scatter(x=g["timestamp_utc"], y=g["speed_knots"], mode="markers", name=state, marker=dict(size=4)))
for g in tr[tr["gap_minutes_before"] > cfg["quality"]["gap_minutes"]].itertuples():
    fig.add_vrect(x0=g.timestamp_utc - __import__("pandas").Timedelta(minutes=g.gap_minutes_before), x1=g.timestamp_utc,
                  fillcolor="red", opacity=0.15, line_width=0)
for e in ev.itertuples():
    fig.add_vrect(x0=e.earliest_plausible_timestamp_utc, x1=e.latest_plausible_timestamp_utc,
                  fillcolor=EVENT_COLOURS[e.event_type], opacity=0.35, line_width=0)
    fig.add_vline(x=e.estimated_timestamp_utc, line_color=EVENT_COLOURS[e.event_type], line_width=1)
fig.update_yaxes(title="speed (knots)")
show(cfg, fig, "Speed, detector state, AIS gaps (red) and event uncertainty bands")

st.subheader("Reconstructed events")
table = ev.assign(when=[describe_time(e.estimated_timestamp_utc, e.earliest_plausible_timestamp_utc,
                                      e.latest_plausible_timestamp_utc, limit) for e in ev.itertuples()])
st.dataframe(table[["event_type", "when", "zone_name", "terminal_id", "timestamp_method", "quality_status",
                    "confidence_category", "supporting_observation_count"]], hide_index=True, use_container_width=True)
flags = [k for k in ("left_censored", "right_censored", "exit_not_observed", "long_gap", "multi_terminal") if visit[k]]
st.caption("Visit flags: " + (", ".join(flags) if flags else "none") +
           ". 'Anchorage' means a sustained stationary episode inside an anchorage polygon; it does not prove an anchor was down.")
