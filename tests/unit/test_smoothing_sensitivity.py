"""Bounded arrival-smoothing: exact algebraic bounds and paired-simulation properties."""

import numpy as np
import pytest

from portpulse.simulation import inputs as I
from portpulse.simulation.experiments import run_experiments, smoothing_sensitivity

RNG = np.random.default_rng(11)
ARR = np.sort(np.concatenate([d * 24 + RNG.normal(10, 1.5, 3) for d in range(30)]))
ARR = ARR - ARR.min()
ALPHAS = [0.0, 0.25, 0.5, 0.75, 1.0]


@pytest.mark.parametrize("alpha", ALPHAS)
def test_displacement_is_bounded_by_alpha_times_distance_to_even_schedule(alpha):
    even = np.linspace(ARR[0], ARR[-1], len(ARR))
    sm = I.smooth_arrivals(ARR, alpha)
    assert np.abs(sm - ARR).max() <= alpha * np.abs(ARR - even).max() + 1e-9
    assert sm.min() >= ARR.min() - 1e-9 and sm.max() <= ARR.max() + 1e-9
    assert len(sm) == len(ARR) and np.all(np.diff(sm) >= -1e-12)


def test_gap_spread_shrinks_exactly_by_one_minus_alpha():
    g0 = np.diff(ARR)
    for a in ALPHAS:
        g = np.diff(I.smooth_arrivals(ARR, a))
        assert g.mean() == pytest.approx(g0.mean())
        assert g.std() == pytest.approx((1 - a) * g0.std(), abs=1e-9)


@pytest.mark.parametrize("alpha", [-0.01, 1.01, np.nan])
def test_out_of_range_strength_is_rejected(alpha):
    with pytest.raises(ValueError):
        I.smooth_arrivals(ARR, alpha)
    with pytest.raises(ValueError):
        smoothing_sensitivity(ARR, np.array(["a"] * len(ARR)), {"a": 1}, {"mean_hours": 8.0, "sigma_log": 0.3},
                              [alpha], 2, 0.0, 1)


def test_paired_sensitivity_grid_is_exact_at_zero_bounded_and_consistent():
    pools = np.array(["a"] * len(ARR), dtype=object)
    out = smoothing_sensitivity(ARR, pools, {"a": 1}, {"mean_hours": 8.0, "sigma_log": 0.3}, ALPHAS, 6, 0.0, 3)
    assert out["alpha"].tolist() == ALPHAS and out["all_invariants_ok"].all()
    zero = out.set_index("alpha").loc[0.0]
    for m in ("mean_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length", "unfinished_vessels"):
        assert zero[f"{m}_diff"] == 0 and zero[f"{m}_diff_ci_low"] == 0 and zero[f"{m}_diff_ci_high"] == 0
    assert (out["max_displacement_hours"] <= out["displacement_bound_hours"] + 1e-9).all()
    assert (out["mean_queue_wait_hours_diff_ci_low"] <= out["mean_queue_wait_hours_diff"]).all()
    assert np.isfinite(out.filter(like="_diff").to_numpy()).all()
    # Full smoothing of strongly bunched arrivals into one berth must shorten the simulated mean wait.
    assert out.set_index("alpha").loc[1.0, "mean_queue_wait_hours_diff_ci_high"] < 0


def test_fitted_arrival_scenario_is_skipped_when_the_arrival_check_had_too_little_data():
    arr = np.array([0.0, 5.0, 30.0, 33.0, 60.0])
    scfg = {"replications": 2, "warmup_hours": 0.0, "smoothing_alpha": 0.5, "capacity_delta": 1,
            "disruption": {"start_hour": 5.0, "duration_hours": 5.0, "berths_removed": 1},
            "service_sigma_alternatives": [], "utilisation_sensitivity": []}
    check = I.poisson_check(arr, np.floor(arr % 24))
    assert check["verdict"] == "insufficient_data"
    out = run_experiments(arr, np.array(["a"] * 5), np.floor(arr % 24), {"a": 1},
                          {"mean_hours": 5.0, "sigma_log": 0.3}, scfg, 1, check)
    names = set(out["simulation_scenarios"]["scenario"])
    assert "A2_fitted_stochastic_arrivals" not in names and "A3_synthetic_illustrative_poisson" in names
    assert out["skipped_scenarios"][0]["scenario"] == "A2_fitted_stochastic_arrivals"


def test_fitted_arrival_scenario_still_runs_with_enough_data():
    t = np.cumsum(RNG.exponential(6.0, 200))
    check = I.poisson_check(t, np.floor(t % 24))
    assert check["verdict"] in ("plausible", "rejected")
    scfg = {"replications": 2, "warmup_hours": 0.0, "smoothing_alpha": 0.5, "capacity_delta": 1,
            "disruption": {"start_hour": 5.0, "duration_hours": 5.0, "berths_removed": 1},
            "service_sigma_alternatives": [], "utilisation_sensitivity": []}
    out = run_experiments(t, np.array(["a"] * len(t)), np.floor(t % 24), {"a": 2},
                          {"mean_hours": 5.0, "sigma_log": 0.3}, scfg, 1, check)
    assert "A2_fitted_stochastic_arrivals" in set(out["simulation_scenarios"]["scenario"])
    assert out["skipped_scenarios"] == []
