import numpy as np
import pandas as pd
import pytest

from portpulse.simulation import inputs as I
from portpulse.simulation.experiments import terminal_day_smoothing

START = pd.Timestamp("2031-03-07T05:00:00Z")      # midnight local; the window crosses the 2031-03-09 DST change
RNG = np.random.default_rng(5)
N = 120
ARR = np.sort(RNG.uniform(0, 24 * 10, N))
POOLS = RNG.choice(["a", "b", "c"], N)


def _local_day(t):
    return (START + pd.to_timedelta(t, unit="h")).tz_convert("America/New_York").strftime("%Y-%m-%d").to_numpy()


@pytest.mark.parametrize("alpha", [0.0, 0.25, 0.5, 1.0])
def test_terminal_and_day_are_preserved_and_displacement_is_bounded(alpha):
    out = I.smooth_within_terminal_day(ARR, POOLS, START, alpha)
    assert (_local_day(out) == _local_day(ARR)).all()                              # never leaves its local day
    before = pd.Series(1, index=pd.MultiIndex.from_arrays([POOLS, _local_day(ARR)])).groupby(level=[0, 1]).sum()
    after = pd.Series(1, index=pd.MultiIndex.from_arrays([POOLS, _local_day(out)])).groupby(level=[0, 1]).sum()
    pd.testing.assert_series_equal(before, after)                                  # counts per terminal-day kept
    assert np.abs(out - ARR).max() <= alpha * 25 + 1e-9                            # <= alpha x (longest day)
    for p in "abc":                                                                # order within a terminal kept
        m = POOLS == p
        assert np.all(np.diff(out[m][np.argsort(ARR[m])]) >= -1e-9)


def test_alpha_zero_is_identity_and_alpha_one_is_evenly_spaced_within_each_terminal_day():
    assert np.array_equal(I.smooth_within_terminal_day(ARR, POOLS, START, 0.0), ARR)
    out = I.smooth_within_terminal_day(ARR, POOLS, START, 1.0)
    df = pd.DataFrame({"t": out, "p": POOLS, "d": _local_day(ARR)})
    for _, g in df.groupby(["p", "d"]):
        if len(g) > 2:
            assert np.allclose(np.diff(np.sort(g["t"])), np.diff(np.sort(g["t"]))[0])


def test_invalid_inputs():
    with pytest.raises(ValueError):
        I.smooth_within_terminal_day(ARR, POOLS, START, 1.5)
    with pytest.raises(ValueError):
        I.smooth_within_terminal_day(ARR, POOLS[:-1], START, 0.5)
    assert I.smooth_within_terminal_day(np.empty(0), np.empty(0), START, 0.5).size == 0


def test_paired_experiment_is_exact_at_zero_and_respects_invariants():
    out = terminal_day_smoothing(ARR, POOLS, START, {"a": 1, "b": 1, "c": 1}, {"mean_hours": 10.0, "sigma_log": 0.3},
                                 [0.0, 0.5, 1.0], 4, 0.0, 1)
    z = out.set_index("alpha").loc[0.0]
    assert z["mean_queue_wait_hours_diff"] == 0 and z["max_displacement_hours"] == 0
    assert out["all_invariants_ok"].all() and np.isfinite(out.filter(like="_diff").to_numpy()).all()
    assert (out["max_displacement_hours"] <= 25).all()


def test_arrivals_moved_before_the_first_observation_are_handled_by_a_common_offset():
    arr = np.array([10.0, 11.0, 30.0])           # first arrival at 10:00 local: alpha=1 pulls it towards ~04:00
    out = terminal_day_smoothing(arr, np.array(["a"] * 3), pd.Timestamp("2031-03-02T05:00:00Z"), {"a": 1},
                                 {"mean_hours": 5.0, "sigma_log": 0.3}, [0.0, 1.0], 3, 0.0, 1)
    assert out["all_invariants_ok"].all() and out.set_index("alpha").loc[0.0, "mean_queue_wait_hours_diff"] == 0
