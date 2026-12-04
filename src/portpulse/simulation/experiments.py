"""Scenario experiments with common random numbers and paired comparisons."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from portpulse.simulation import inputs as I
from portpulse.simulation.queue import (
    Disruption,
    check_invariants,
    make_vessels,
    run_queue,
    summarise,
)

METRICS = ["mean_queue_wait_hours", "median_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length",
           "maximum_queue_length", "berth_utilization", "vessels_completed", "unfinished_vessels"]


def _ci(x: np.ndarray) -> tuple[float, float, float]:
    x = np.asarray(x, float)
    m = x.mean()
    if len(x) < 2 or np.allclose(x, x[0]):
        return m, m, m
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return m, m - h, m + h


def run_experiments(arrivals: np.ndarray, pools: np.ndarray, hour_of_day: np.ndarray, berths: dict[str, int],
                    service_fit: dict, scfg: dict, seed: int, arrival_check: dict) -> dict[str, pd.DataFrame]:
    """Run scenarios A-E plus sensitivity runs.

    ``pools`` gives each arrival's terminal; ``berths`` the modelled berths per terminal.
    Every replication draws one uniform per vessel; all scenarios in that replication
    turn the same uniforms into service times (common random numbers), so paired
    differences isolate the scenario change from sampling noise.
    """
    arrivals = np.asarray(arrivals, dtype=float)
    if len(arrivals) < 2:
        raise I.InsufficientDataError(f"need at least two arrivals to run scenarios; got {len(arrivals)}")
    missing = sorted(set(map(str, pools)) - set(berths))
    if missing:
        raise ValueError(f"arrivals reference terminals with no modelled berths: {missing}")
    if scfg["replications"] < 2:
        raise ValueError("at least two replications are needed for confidence intervals")
    reps, warmup = scfg["replications"], scfg["warmup_hours"]
    mean_s, sigma = service_fit["mean_hours"], service_fit["sigma_log"]
    horizon = float(arrivals.max() + 24.0)
    dz = scfg["disruption"]
    largest = max(berths, key=berths.get)
    disruption = Disruption(dz["start_hour"], dz["duration_hours"], dz["berths_removed"], pool=largest)
    order = np.argsort(arrivals, kind="stable")
    arrivals, pools, hour_of_day = arrivals[order], np.asarray(pools, dtype=object)[order], hour_of_day[order]
    smoothed = I.smooth_arrivals(arrivals, scfg["smoothing_alpha"])
    profile = I.hourly_rate_profile(arrivals, hour_of_day)
    # A fitted stochastic arrival process is only fitted when the arrival check had enough
    # data to test anything. Otherwise scenario A2 is skipped (and recorded as skipped),
    # instead of silently "fitting" an hour-of-day profile to a handful of arrivals.
    fit_ok = arrival_check.get("verdict", "rejected") != "insufficient_data" and \
        len(arrivals) >= I.MIN_ARRIVALS_FOR_POISSON_CHECK
    if arrival_check["homogeneous_poisson_plausible"]:
        profile = np.full(24, profile.mean())
    flat = np.full(24, profile.mean())
    stochastic = [("A2_fitted_stochastic_arrivals", profile)] if fit_ok else []
    stochastic.append(("A3_synthetic_illustrative_poisson", flat))
    skipped = [] if fit_ok else [{"scenario": "A2_fitted_stochastic_arrivals",
                                  "reason": f"arrival check verdict '{arrival_check.get('verdict')}' with "
                                            f"{len(arrivals)} arrivals: no process fitted"}]
    names, counts = np.unique(pools, return_counts=True)
    shares = counts / counts.sum()
    pooled = {"all": sum(berths.values())}

    scenarios: dict[str, dict] = {
        "A_baseline_empirical_replay": dict(arr=arrivals, berths=berths, sigma=sigma, dis=None),
        "B_arrival_smoothing": dict(arr=smoothed, berths=berths, sigma=sigma, dis=None),
        "E_disruption": dict(arr=arrivals, berths=berths, sigma=sigma, dis=disruption),
    }
    for term in berths:
        scenarios[f"C_capacity_plus_{scfg['capacity_delta']}_{term}"] = dict(
            arr=arrivals, berths={**berths, term: berths[term] + scfg["capacity_delta"]}, sigma=sigma, dis=None)
    for s in scfg["service_sigma_alternatives"]:
        scenarios[f"D_service_sigma_{s}"] = dict(arr=arrivals, berths=berths, sigma=s, dis=None)
    # Structural sensitivity: what if all berths were interchangeable?
    scenarios["S_pooled_homogeneous_berths"] = dict(arr=arrivals, berths=pooled, sigma=sigma, dis=None, pooled=True)

    runs, invariants = [], []
    example_log = None
    for r in range(reps):
        rng = np.random.default_rng([seed, r])
        u = rng.uniform(size=len(arrivals))
        for name, sc in scenarios.items():
            services = I.lognormal_from_uniform(u, mean_s, sc["sigma"])
            vessels = make_vessels(sc["arr"], services, None if sc.get("pooled") else pools)
            log = run_queue(vessels, sc["berths"], horizon, sc["dis"])
            runs.append({"scenario": name, "replication": r, "arrival_process": "empirical_replay",
                         **summarise(log, sc["berths"], horizon, warmup)})
            invariants.append({"scenario": name, "replication": r, **check_invariants(log, sc["berths"])})
            if name.startswith("A_") and r == 0:
                example_log = log
        # Unpaired baselines under other arrival processes (same berths and service model).
        for label, prof in stochastic:
            arr = I.sample_arrivals(prof, horizon - 24.0, rng)
            services = I.lognormal_from_uniform(rng.uniform(size=len(arr)), mean_s, sigma)
            log = run_queue(make_vessels(arr, services, rng.choice(names, len(arr), p=shares)), berths, horizon)
            runs.append({"scenario": label, "replication": r, "arrival_process": label[3:],
                         **summarise(log, berths, horizon, warmup)})
        # Sensitivity: scale the mean service time (the least certain input).
        for f in scfg["utilisation_sensitivity"]:
            for name in ("A_baseline_empirical_replay", "B_arrival_smoothing"):
                sc = scenarios[name]
                services = I.lognormal_from_uniform(u, mean_s * f, sigma)
                log = run_queue(make_vessels(sc["arr"], services, pools), berths, horizon)
                runs.append({"scenario": f"sens_{name[:1]}_service_x{f}", "replication": r,
                             "arrival_process": "empirical_replay", **summarise(log, berths, horizon, warmup)})
    runs_df = pd.DataFrame(runs)

    summary = []
    for name, g in runs_df.groupby("scenario", sort=False):
        row = {"scenario": name, "replications": len(g)}
        for m in METRICS:
            row[m], row[f"{m}_ci_low"], row[f"{m}_ci_high"] = _ci(g[m].to_numpy())
        summary.append(row)

    base = runs_df[runs_df["scenario"] == "A_baseline_empirical_replay"].set_index("replication")
    diffs = []
    paired = [n for n in scenarios if not n.startswith("A_")]
    for name in paired:
        other = runs_df[runs_df["scenario"] == name].set_index("replication")
        for m in METRICS:
            d = (other[m] - base[m]).to_numpy()
            mean, lo, hi = _ci(d)
            diffs.append({"scenario": name, "versus": "A_baseline_empirical_replay", "metric": m,
                          "mean_difference": mean, "ci_low": lo, "ci_high": hi, "replications": len(d),
                          "design": "paired, common random numbers"})
    sens = []
    for f in scfg["utilisation_sensitivity"]:
        a = runs_df[runs_df["scenario"] == f"sens_A_service_x{f}"].set_index("replication")
        b = runs_df[runs_df["scenario"] == f"sens_B_service_x{f}"].set_index("replication")
        for m in ("mean_queue_wait_hours", "p90_queue_wait_hours", "unfinished_vessels"):
            mean, lo, hi = _ci((b[m] - a[m]).to_numpy())
            sens.append({"service_time_multiplier": f, "metric": m, "baseline_mean": a[m].mean(),
                         "baseline_utilization": a["berth_utilization"].mean(),
                         "smoothing_minus_baseline": mean, "ci_low": lo, "ci_high": hi})
    inv_df = pd.DataFrame(invariants)
    checks = [c for c in inv_df.columns if c not in ("scenario", "replication")]
    inv_summary = pd.DataFrame({"invariant": checks, "runs_checked": len(inv_df),
                                "runs_passing": [int(inv_df[c].sum()) for c in checks]})
    return {"skipped_scenarios": skipped,
            "simulation_runs": runs_df, "simulation_scenarios": pd.DataFrame(summary),
            "simulation_differences": pd.DataFrame(diffs), "simulation_sensitivity": pd.DataFrame(sens),
            "simulation_invariants": inv_summary, "example_log": example_log}


def smoothing_sensitivity(arrivals: np.ndarray, pools: np.ndarray, berths: dict[str, int], service_fit: dict,
                          alphas: list[float], replications: int, warmup: float, seed: int) -> pd.DataFrame:
    """Paired effect of arrival smoothing over a bounded grid of strengths ``alpha`` in [0, 1].

    Each replication draws one uniform per vessel and reuses it for every alpha (common
    random numbers), so alpha = 0 reproduces the baseline exactly and the differences
    isolate the smoothing. Also reports the largest arrival displacement, which is bounded
    by alpha times the largest gap between the observed and the evenly spaced schedule.
    """
    if any(not 0.0 <= a <= 1.0 for a in alphas):
        raise ValueError("smoothing strengths must lie in [0, 1]")
    if replications < 2:
        raise ValueError("at least two replications are needed for confidence intervals")
    order = np.argsort(arrivals, kind="stable")
    arrivals = np.asarray(arrivals, float)[order]
    pools = np.asarray(pools, dtype=object)[order]
    horizon = float(arrivals.max() + 24.0)
    even = np.linspace(arrivals[0], arrivals[-1], len(arrivals))
    max_dev = float(np.abs(arrivals - even).max()) if len(arrivals) > 1 else 0.0
    rows = []
    for r in range(replications):
        u = np.random.default_rng([seed, 10_000 + r]).uniform(size=len(arrivals))
        services = I.lognormal_from_uniform(u, service_fit["mean_hours"], service_fit["sigma_log"])
        base = summarise(run_queue(make_vessels(arrivals, services, pools), berths, horizon), berths, horizon, warmup)
        for a in alphas:
            sm = I.smooth_arrivals(arrivals, a)
            log = run_queue(make_vessels(sm, services, pools), berths, horizon)
            res = summarise(log, berths, horizon, warmup)
            rows.append({"alpha": a, "replication": r, "max_displacement_hours": float(np.abs(sm - arrivals).max()),
                         "displacement_bound_hours": a * max_dev,
                         "invariants_ok": all(check_invariants(log, berths).values()),
                         **{f"diff_{m}": res[m] - base[m] for m in ("mean_queue_wait_hours", "p90_queue_wait_hours",
                                                                   "mean_queue_length", "unfinished_vessels")}})
    runs = pd.DataFrame(rows)
    out = []
    for a, g in runs.groupby("alpha"):
        row = {"alpha": a, "replications": len(g), "max_displacement_hours": g["max_displacement_hours"].max(),
               "displacement_bound_hours": g["displacement_bound_hours"].iloc[0],
               "all_invariants_ok": bool(g["invariants_ok"].all())}
        for m in ("mean_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length", "unfinished_vessels"):
            row[f"{m}_diff"], row[f"{m}_diff_ci_low"], row[f"{m}_diff_ci_high"] = _ci(g[f"diff_{m}"].to_numpy())
        out.append(row)
    return pd.DataFrame(out)


def terminal_day_smoothing(arrivals: np.ndarray, pools: np.ndarray, start_utc, berths: dict[str, int],
                           service_fit: dict, alphas: list[float], replications: int, warmup: float, seed: int,
                           timezone: str = "America/New_York") -> pd.DataFrame:
    """Paired effect of day-constrained, terminal-specific smoothing (see
    :func:`portpulse.simulation.inputs.smooth_within_terminal_day`).

    Separate from :func:`run_experiments`: its own random streams, so the frozen scenarios are
    untouched. Vessel i keeps its terminal and its service-time draw in every alpha.
    """
    if any(not 0.0 <= a <= 1.0 for a in alphas):
        raise ValueError("smoothing strengths must lie in [0, 1]")
    if replications < 2:
        raise ValueError("at least two replications are needed for confidence intervals")
    arrivals = np.asarray(arrivals, float)
    pools = np.asarray(pools, dtype=object)
    shifted = {a: I.smooth_within_terminal_day(arrivals, pools, start_utc, a, timezone) for a in alphas}
    # Smoothing towards the local day can move an arrival before time 0 (the first observed
    # arrival). Shift baseline and every scenario by the same offset so the comparison stays paired.
    offset = max(0.0, -min(float(x.min()) for x in shifted.values()))
    arrivals = arrivals + offset
    shifted = {a: x + offset for a, x in shifted.items()}
    horizon = float(max(arrivals.max(), max(x.max() for x in shifted.values())) + 24.0)
    rows = []
    for r in range(replications):
        u = np.random.default_rng([seed, 20_000 + r]).uniform(size=len(arrivals))
        services = I.lognormal_from_uniform(u, service_fit["mean_hours"], service_fit["sigma_log"])
        base = summarise(run_queue(make_vessels(arrivals, services, pools), berths, horizon), berths, horizon, warmup)
        for a in alphas:
            log = run_queue(make_vessels(shifted[a], services, pools), berths, horizon)
            res = summarise(log, berths, horizon, warmup)
            rows.append({"alpha": a, "replication": r, "invariants_ok": all(check_invariants(log, berths).values()),
                         "max_displacement_hours": float(np.abs(shifted[a] - arrivals).max()),
                         **{f"diff_{m}": res[m] - base[m] for m in ("mean_queue_wait_hours", "p90_queue_wait_hours",
                                                                   "mean_queue_length", "unfinished_vessels")}})
    runs = pd.DataFrame(rows)
    out = []
    for a, g in runs.groupby("alpha"):
        row = {"alpha": a, "replications": len(g), "max_displacement_hours": g["max_displacement_hours"].max(),
               "all_invariants_ok": bool(g["invariants_ok"].all()),
               "constraint": "same terminal, same local calendar day; counts per terminal-day preserved"}
        for m in ("mean_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length", "unfinished_vessels"):
            row[f"{m}_diff"], row[f"{m}_diff_ci_low"], row[f"{m}_diff_ci_high"] = _ci(g[f"diff_{m}"].to_numpy())
        out.append(row)
    return pd.DataFrame(out)
