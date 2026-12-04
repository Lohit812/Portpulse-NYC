"""Edge cases for simulation inputs and the queue: empty, sparse, invalid, incomplete."""

import numpy as np
import pandas as pd
import pytest

from portpulse.config import load_config
from portpulse.pipeline import resolve_berths
from portpulse.simulation import inputs as I
from portpulse.simulation.experiments import run_experiments
from portpulse.simulation.queue import check_invariants, make_vessels, run_queue, summarise

RNG = np.random.default_rng(0)


# --- arrival sampling ----------------------------------------------------------------
def test_all_zero_rate_profile_gives_no_arrivals_instead_of_dividing_by_zero():
    assert I.sample_arrivals(np.zeros(24), 500.0, RNG).size == 0


def test_non_positive_horizon_gives_no_arrivals():
    assert I.sample_arrivals(np.ones(24), 0.0, RNG).size == 0
    assert I.sample_arrivals(np.ones(24), -5.0, RNG).size == 0


@pytest.mark.parametrize("rate", [np.full(24, -0.1), np.r_[np.ones(23), np.nan], np.ones(23)])
def test_invalid_rate_profiles_are_rejected(rate):
    with pytest.raises(ValueError):
        I.sample_arrivals(rate, 100.0, RNG)


def test_single_nonzero_hour_only_produces_arrivals_in_that_hour():
    rate = np.zeros(24)
    rate[9] = 2.0
    t = I.sample_arrivals(rate, 24 * 30, RNG)
    assert len(t) > 0 and set(np.floor(t % 24).astype(int)) == {9}


def test_rate_profile_of_empty_input_is_zero():
    assert np.array_equal(I.hourly_rate_profile(np.empty(0), np.empty(0)), np.zeros(24))
    with pytest.raises(ValueError):
        I.hourly_rate_profile(np.array([1.0]), np.array([25.0]))


# --- Poisson check -------------------------------------------------------------------
@pytest.mark.parametrize("n", [0, 1, 5, I.MIN_ARRIVALS_FOR_POISSON_CHECK - 1])
def test_poisson_check_refuses_small_samples_and_does_not_declare_poisson(n):
    t = np.sort(RNG.uniform(0, 500, n))
    r = I.poisson_check(t, np.floor(t % 24))
    assert r["verdict"] == "insufficient_data" and not r["homogeneous_poisson_plausible"]
    assert np.isnan(r["ks_exponential_p"]) and r["n_arrivals"] == n


def test_poisson_check_handles_simultaneous_and_single_day_arrivals():
    same = np.zeros(30)
    assert I.poisson_check(same, np.zeros(30))["verdict"] == "insufficient_data"
    one_day = np.sort(RNG.uniform(0, 20, 30))
    assert I.poisson_check(one_day, np.floor(one_day))["verdict"] == "insufficient_data"


def test_poisson_check_rejects_malformed_input():
    with pytest.raises(ValueError):
        I.poisson_check(np.array([1.0, np.nan]), np.array([1.0, 2.0]))
    with pytest.raises(ValueError):
        I.poisson_check(np.arange(30.0), np.zeros(29))


# --- service-time fit ----------------------------------------------------------------
@pytest.mark.parametrize("durations", [[], [12.0], list(np.linspace(5, 20, I.MIN_DURATIONS_FOR_FIT - 1))])
def test_fit_lognormal_refuses_too_few_durations(durations):
    with pytest.raises(I.InsufficientDataError):
        I.fit_lognormal(np.array(durations))


def test_fit_lognormal_drops_and_counts_invalid_durations():
    good = RNG.lognormal(2.5, 0.4, 50)
    fit = I.fit_lognormal(np.r_[good, 0.0, -3.0, np.nan, np.inf])
    assert fit["n"] == 50 and fit["n_invalid_dropped"] == 4
    with pytest.raises(I.InsufficientDataError, match="invalid"):
        I.fit_lognormal(np.r_[good[:5], np.full(20, np.nan)])


def test_fit_lognormal_refuses_zero_variability():
    with pytest.raises(I.InsufficientDataError, match="identical"):
        I.fit_lognormal(np.full(30, 12.0))


@pytest.mark.parametrize("mean,sigma", [(0.0, 0.3), (-1.0, 0.3), (np.nan, 0.3), (10.0, -0.1)])
def test_invalid_service_parameters_are_rejected(mean, sigma):
    with pytest.raises(ValueError):
        I.lognormal_from_uniform(np.array([0.5]), mean, sigma)


def test_zero_variability_service_is_deterministic():
    assert np.allclose(I.lognormal_from_uniform(RNG.uniform(size=10), 12.0, 0.0), 12.0)


# --- arrivals and queue --------------------------------------------------------------
def test_empirical_replay_and_smoothing_of_empty_or_single_input():
    assert I.empirical_replay(pd.Series([], dtype="datetime64[ns, UTC]")).size == 0
    one = pd.Series(pd.to_datetime(["2031-01-01T05:00Z", None], utc=True))
    assert I.empirical_replay(one).tolist() == [0.0]
    assert I.smooth_arrivals(np.empty(0), 0.5).size == 0
    assert I.smooth_arrivals(np.array([3.0]), 0.5).tolist() == [3.0]
    with pytest.raises(ValueError):
        I.smooth_arrivals(np.array([1.0, 2.0]), 1.5)


def test_empty_queue_runs_and_reports_no_waits():
    log = run_queue([], 2, horizon=48)
    s = summarise(log, 2, 48)
    assert s["vessels_arrived"] == 0 and s["berth_utilization"] == 0 and np.isnan(s["mean_queue_wait_hours"])
    assert all(check_invariants(log, 2).values())


@pytest.mark.parametrize("arr,svc", [
    ([0.0, np.nan], [1.0, 1.0]), ([0.0, 1.0], [1.0, np.inf]), ([-1.0], [1.0]), ([0.0, 1.0], [1.0])])
def test_invalid_vessel_inputs_are_rejected(arr, svc):
    with pytest.raises(ValueError):
        make_vessels(np.array(arr), np.array(svc))


def test_zero_length_service_is_allowed_and_consistent():
    log = run_queue(make_vessels(np.array([0.0, 0.0]), np.array([0.0, 0.0])), 1, 10)
    s = summarise(log, 1, 10)
    assert s["vessels_completed"] == 2 and s["mean_queue_wait_hours"] == 0
    assert all(check_invariants(log, 1).values())


def test_incomplete_queue_at_horizon_keeps_every_vessel_in_the_accounting():
    # Vessel in service and two queued when the run stops.
    log = run_queue(make_vessels(np.array([0.0, 1.0, 2.0]), np.full(3, 100.0)), 1, horizon=50)
    s = summarise(log, 1, 50)
    assert (s["vessels_arrived"], s["vessels_completed"], s["unfinished_vessels"], s["vessels_still_queued"]) == (3, 0, 3, 2)
    assert s["mean_queue_wait_hours"] == pytest.approx((0 + 49 + 48) / 3)
    assert s["berth_utilization"] == pytest.approx(1.0)
    assert all(check_invariants(log, 1).values())


def test_warmup_longer_than_horizon_counts_nobody():
    log = run_queue(make_vessels(np.array([0.0, 5.0]), np.array([1.0, 1.0])), 1, horizon=10)
    assert summarise(log, 1, 10, warmup=20)["vessels_arrived"] == 0


# --- experiment runner and capacity configuration -------------------------------------
SCFG = {"replications": 3, "warmup_hours": 0.0, "smoothing_alpha": 0.5, "capacity_delta": 1,
        "disruption": {"start_hour": 5.0, "duration_hours": 5.0, "berths_removed": 1},
        "service_sigma_alternatives": [0.2], "utilisation_sensitivity": [1.0]}
FIT = {"mean_hours": 5.0, "sigma_log": 0.3}


def test_experiments_refuse_too_few_arrivals_and_unmodelled_terminals():
    check = {"homogeneous_poisson_plausible": False}
    with pytest.raises(I.InsufficientDataError):
        run_experiments(np.array([0.0]), np.array(["a"]), np.array([0]), {"a": 1}, FIT, SCFG, 1, check)
    with pytest.raises(ValueError, match="no modelled berths"):
        run_experiments(np.array([0.0, 30.0]), np.array(["a", "b"]), np.array([0, 6]), {"a": 1}, FIT, SCFG, 1, check)


def test_experiments_run_on_a_sparse_but_valid_input():
    arr = np.array([0.0, 2.0, 30.0, 31.0, 60.0])
    out = run_experiments(arr, np.array(["a"] * 5), np.floor(arr % 24), {"a": 1}, FIT, SCFG, 1,
                          {"homogeneous_poisson_plausible": False})
    inv = out["simulation_invariants"]
    assert (inv["runs_passing"] == inv["runs_checked"]).all()


def _cfg(**sim):
    cfg = load_config()
    cfg["simulation"] = {**cfg["simulation"], **sim}
    return cfg


def test_explicit_berth_counts_require_a_stated_basis():
    cohort = pd.DataFrame(columns=["terminal_id", "terminal_arrival_utc", "berth_departure_utc"])
    with pytest.raises(ValueError, match="berth_capacity_basis"):
        resolve_berths(_cfg(berths_by_terminal={"a": 2}, berth_capacity_basis=None), cohort, {"a"})
    berths, basis = resolve_berths(_cfg(berths_by_terminal={"a": 2}, berth_capacity_basis="hypothetical"), cohort, {"a"})
    assert berths == {"a": 2} and basis == "hypothetical"
    with pytest.raises(ValueError, match="no modelled berths"):
        resolve_berths(_cfg(berths_by_terminal={"a": 2}, berth_capacity_basis="hypothetical"), cohort, {"a", "b"})
    with pytest.raises(ValueError, match="at least one berth"):
        resolve_berths(_cfg(berths_by_terminal={"a": 0}, berth_capacity_basis="verified_inventory"), cohort, {"a"})
