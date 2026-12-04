import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from common import page, processed, report_table, show

from portpulse.simulation import inputs as sim_inputs
from portpulse.simulation.queue import (
    Disruption,
    check_invariants,
    make_vessels,
    run_queue,
    summarise,
)

cfg = page("Simulation laboratory")
st.warning("**Simulated results from an exploratory scenario model.** Berths are identical within a terminal, service "
           "is first-come-first-served, and tides, pilots, tugs, yard and labour are absent. Inputs are AIS-inferred. "
           "Nothing here is validated against berth operations or shows what a real intervention would achieve.")

visits = processed(cfg, "visits.parquet")
cohort = visits[visits["classification_status"].isin(cfg["cohort"]["primary_statuses"])]
replay = cohort.dropna(subset=["entry_utc"]).sort_values("entry_utc")
replay = replay[replay["terminal_id"] != ""]
arrivals = sim_inputs.empirical_replay(replay["entry_utc"])
pools = replay["terminal_id"].to_numpy()
fit = report_table(cfg, "simulation_service_fit").iloc[0]
berth_table = report_table(cfg, "simulation_modelled_berths")
base_berths = berth_table.set_index("terminal_id")["modelled_berths"].to_dict()
basis = berth_table["capacity_basis"].iloc[0]
if basis.startswith(("observed_peak", "inferred")):
    st.info(f"Baseline service positions {base_berths} = the **most verified container vessels seen berthed at "
            "the same time** at each terminal. That is not a berth count or terminal capacity: if detection is "
            "complete it is a lower bound, so simulated queues tend to be overstated. Treat every setting below "
            "as hypothetical.")
else:
    st.info(f"Baseline berth counts {base_berths}; basis: **{basis}**.")
horizon = float(arrivals.max() + 24)

sb = st.sidebar
sb.header("Scenario")
pattern = sb.selectbox("Arrival pattern", ["Empirical replay", "Smoothed replay"])
alpha = sb.slider("Smoothing strength α", 0.0, 1.0, 0.5, 0.1, disabled=pattern != "Smoothed replay")
intensity = sb.slider("Arrival intensity (time compression)", 0.7, 1.5, 1.0, 0.05,
                      help=">1 squeezes the same arrivals into a shorter period")
berths = {t: sb.number_input(f"Modelled service positions — {t}", 1, 10, int(n)) for t, n in base_berths.items()}
mean_s = sb.slider("Mean service time (hours)", 6.0, 30.0, float(round(fit["mean_hours"], 1)), 0.5)
sigma = sb.slider("Service-time variability (log sd)", 0.05, 1.0, float(round(fit["sigma_log"], 2)), 0.05)
dis_on = sb.checkbox("Disruption")
dis_pool = sb.selectbox("Disrupted terminal", list(berths), disabled=not dis_on)
dis_start = sb.slider("Disruption start (hour)", 0.0, horizon, min(200.0, horizon / 2), 12.0, disabled=not dis_on)
dis_len = sb.slider("Disruption length (hours)", 12.0, 240.0, 72.0, 12.0, disabled=not dis_on)
dis_remove = sb.number_input("Berths removed", 0, 5, 1, disabled=not dis_on)
dis_mult = sb.slider("Service-time multiplier during disruption", 1.0, 2.0, 1.0, 0.1, disabled=not dis_on)
seed = sb.number_input("Random seed", 0, 10_000, int(cfg["seed"]) % 10_000)
reps = sb.slider("Replications", 5, 40, 15, 5)
warmup = cfg["simulation"]["warmup_hours"]

scen_arr = sim_inputs.smooth_arrivals(arrivals, alpha) if pattern == "Smoothed replay" else arrivals
scen_arr = scen_arr / intensity
disruption = Disruption(dis_start, dis_len, int(dis_remove), dis_mult, dis_pool) if dis_on else None

rows, ok = [], True
for r in range(reps):
    u = np.random.default_rng([int(seed), r]).uniform(size=len(arrivals))     # common random numbers
    base_log = run_queue(make_vessels(arrivals, sim_inputs.lognormal_from_uniform(u, fit["mean_hours"], fit["sigma_log"]),
                                      pools), base_berths, horizon)
    scen_log = run_queue(make_vessels(scen_arr, sim_inputs.lognormal_from_uniform(u, mean_s, sigma), pools),
                         berths, horizon, disruption)
    ok &= all(check_invariants(scen_log, berths).values())
    rows.append({"rep": r, **{f"base_{k}": v for k, v in summarise(base_log, base_berths, horizon, warmup).items()},
                 **{f"scen_{k}": v for k, v in summarise(scen_log, berths, horizon, warmup).items()}})
runs = pd.DataFrame(rows)

metrics = ["mean_queue_wait_hours", "median_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length",
           "maximum_queue_length", "berth_utilization", "vessels_completed", "unfinished_vessels"]
out = []
for m in metrics:
    d = runs[f"scen_{m}"] - runs[f"base_{m}"]
    half = 1.96 * d.std(ddof=1) / np.sqrt(len(d)) if d.std(ddof=1) > 0 else 0.0
    out.append({"metric": m, "baseline": runs[f"base_{m}"].mean(), "scenario": runs[f"scen_{m}"].mean(),
                "difference": d.mean(), "ci_low": d.mean() - half, "ci_high": d.mean() + half})
res = pd.DataFrame(out)
st.subheader("Your scenario vs the pipeline baseline (paired replications, common random numbers)")
st.dataframe(res.round(3), hide_index=True, use_container_width=True)
st.caption(f"{reps} replications; horizon {horizon:.0f} h with a {warmup:.0f} h warm-up excluded; vessels still queued "
           "at the horizon are included with their wait so far. Simulation invariants "
           + ("all passed." if ok else "FAILED — do not use these results."))

w = res[res["metric"].str.contains("wait")]
fig = go.Figure(go.Bar(x=w["metric"], y=w["difference"],
                       error_y=dict(type="data", symmetric=False, array=w["ci_high"] - w["difference"],
                                    arrayminus=w["difference"] - w["ci_low"])))
fig.update_yaxes(title="scenario − baseline (hours)")
show(cfg, fig, "SIMULATED change in queue wait, with 95% interval across replications")

st.subheader("Pre-computed scenario experiments (A–E)")
st.dataframe(report_table(cfg, "simulation_differences").query("metric == 'mean_queue_wait_hours'").round(3),
             hide_index=True, use_container_width=True)
st.dataframe(report_table(cfg, "simulation_plausibility_check"), hide_index=True, use_container_width=True)
