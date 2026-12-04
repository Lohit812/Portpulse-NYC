import numpy as np
import pytest

from portpulse.simulation import inputs as I
from portpulse.simulation.queue import (
    VESSEL_EVENTS,
    Disruption,
    check_invariants,
    make_vessels,
    run_queue,
    summarise,
)


def test_known_single_berth_example():
    # arrivals 0,1,2 with 2 h services on one berth -> waits 0,1,2
    log = run_queue(make_vessels(np.array([0.0, 1.0, 2.0]), np.array([2.0, 2.0, 2.0])), 1, horizon=10)
    s = summarise(log, 1, 10)
    assert s["mean_queue_wait_hours"] == pytest.approx(1.0) and s["median_queue_wait_hours"] == pytest.approx(1.0)
    assert s["maximum_queue_length"] == 1 and s["vessels_completed"] == 3 and s["unfinished_vessels"] == 0
    assert s["berth_utilization"] == pytest.approx(0.6)
    assert s["mean_queue_length"] == pytest.approx(0.3)             # 3 vessel-hours queued over 10 h
    assert all(check_invariants(log, 1).values())


def test_event_order_for_every_vessel():
    rng = np.random.default_rng(1)
    arr = np.sort(rng.uniform(0, 200, 60))
    log = run_queue(make_vessels(arr, rng.lognormal(2, 0.5, 60)), 2, horizon=400)
    rank = {e: i for i, e in enumerate(VESSEL_EVENTS)}
    for _, g in log[log["vessel_id"] >= 0].groupby("vessel_id"):
        assert g["time"].is_monotonic_increasing
        assert [rank[e] for e in g["event"]] == sorted(rank[e] for e in g["event"])
    assert all(check_invariants(log, 2).values())


def test_unfinished_vessels_are_counted_and_keep_the_wait_statistics_honest():
    arr, svc = np.zeros(5), np.full(5, 10.0)
    log = run_queue(make_vessels(arr, svc), 1, horizon=25)
    s = summarise(log, 1, 25)
    assert s["vessels_completed"] == 2 and s["unfinished_vessels"] == 3 and s["vessels_still_queued"] == 2
    # waits: 0, 10, 20 started; two still queued count as 25 h so far (a lower bound), not dropped
    assert s["mean_queue_wait_hours"] == pytest.approx((0 + 10 + 20 + 25 + 25) / 5)
    assert check_invariants(log, 1)["vessel_accounting_balances"]


def test_pools_are_not_interchangeable_and_capacity_holds_per_pool():
    arr = np.array([0.0, 0.0, 0.0])
    pools = np.array(["a", "a", "b"], dtype=object)
    split = run_queue(make_vessels(arr, np.full(3, 5.0), pools), {"a": 1, "b": 1}, 20)
    pooled = run_queue(make_vessels(arr, np.full(3, 5.0)), 2, 20)
    assert summarise(split, {"a": 1, "b": 1}, 20)["mean_queue_wait_hours"] == pytest.approx(5 / 3)
    assert summarise(pooled, 2, 20)["mean_queue_wait_hours"] == pytest.approx(5 / 3)
    lone = run_queue(make_vessels(np.zeros(2), np.full(2, 5.0), np.array(["a", "a"], dtype=object)), {"a": 1, "b": 5}, 20)
    assert summarise(lone, {"a": 1, "b": 5}, 20)["mean_queue_wait_hours"] == pytest.approx(2.5)   # idle pool b cannot help
    assert all(check_invariants(split, {"a": 1, "b": 1}).values())
    with pytest.raises(ValueError):
        run_queue(make_vessels(arr, np.full(3, 5.0), pools), {"a": 1}, 20)


def test_disruption_removes_capacity_without_breaking_invariants():
    arr = np.arange(0, 40, 2.0)
    svc = np.full(len(arr), 3.0)
    base = summarise(run_queue(make_vessels(arr, svc), 2, 100), 2, 100)
    d = Disruption(start_hour=10, duration_hours=20, berths_removed=1)
    log = run_queue(make_vessels(arr, svc), 2, 100, d)
    hit = summarise(log, 2, 100)
    assert hit["mean_queue_wait_hours"] > base["mean_queue_wait_hours"]
    assert all(check_invariants(log, 2).values())
    slow = summarise(run_queue(make_vessels(arr, svc), 2, 100, Disruption(10, 20, 0, service_multiplier=2.0)), 2, 100)
    assert slow["mean_queue_wait_hours"] > base["mean_queue_wait_hours"]


def test_invalid_inputs_are_rejected():
    with pytest.raises(ValueError):
        make_vessels(np.array([0.0]), np.array([-1.0]))
    with pytest.raises(ValueError):
        run_queue([], 0, 10)


def test_smoothing_preserves_count_order_and_span():
    rng = np.random.default_rng(2)
    arr = np.sort(rng.uniform(0, 500, 80))
    for alpha in (0.0, 0.5, 1.0):
        sm = I.smooth_arrivals(arr, alpha)
        assert len(sm) == len(arr) and np.all(np.diff(sm) >= 0)
        assert sm[0] == pytest.approx(arr[0]) and sm[-1] == pytest.approx(arr[-1])
    assert np.allclose(I.smooth_arrivals(arr, 0.0), arr)
    assert np.diff(I.smooth_arrivals(arr, 1.0)).std() < 1e-9


def test_common_random_numbers_and_mean_preserving_service_variability():
    u = np.random.default_rng(3).uniform(size=20000)
    a = I.lognormal_from_uniform(u, 14.0, 0.2)
    b = I.lognormal_from_uniform(u, 14.0, 0.6)
    assert a.mean() == pytest.approx(14.0, rel=0.02) and b.mean() == pytest.approx(14.0, rel=0.03)
    assert b.std() > 2 * a.std()
    assert np.array_equal(np.argsort(a), np.argsort(b))             # same uniforms => same ranking of vessels


def test_poisson_check_accepts_poisson_and_rejects_bunched_arrivals():
    rng = np.random.default_rng(4)
    pois = np.cumsum(rng.exponential(6.0, 600))
    ok = I.poisson_check(pois, np.floor(pois % 24))
    assert ok["homogeneous_poisson_plausible"]
    bunched = np.sort(np.concatenate([d * 24 + rng.normal(10, 1, 4) for d in range(150)]))
    bad = I.poisson_check(bunched, np.floor(bunched % 24))
    assert not bad["homogeneous_poisson_plausible"] and bad["fitted_process"].startswith("nonhomogeneous")
    sampled = I.sample_arrivals(I.hourly_rate_profile(bunched, np.floor(bunched % 24)), 24 * 150, rng)
    assert abs(len(sampled) - 600) < 100
    assert np.bincount(np.floor(sampled % 24).astype(int), minlength=24)[8:12].sum() > 0.9 * len(sampled)
