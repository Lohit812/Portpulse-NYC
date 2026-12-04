"""Dwell outcome with explicit censoring (protocol §11) on FABRICATED stays (MID 999 vessels)."""

import numpy as np
import pandas as pd
import pytest

from portpulse.proxy import dwell as dw


def test_ipcw_upweights_long_stays_that_are_rarely_observed():
    # follow-up of 10, 30, 50, 130 h; complete stays of 5 h and 40 h
    t = pd.DataFrame({"follow_up_h": [10.0, 30.0, 50.0, 130.0], "dwell_h": [5.0, np.nan, 40.0, np.nan],
                      "complete": [True, False, True, False]})
    w = dw.ipcw_weights(t)
    assert w.iloc[0] == pytest.approx(1.0)               # every arrival had >= 5 h follow-up
    assert w.iloc[2] == pytest.approx(2.0)               # only 2 of 4 had >= 40 h follow-up
    assert np.isnan(w.iloc[1]) and np.isnan(w.iloc[3])


def test_ipcw_corrects_the_short_stay_bias_of_complete_stays():
    """Fabricated: true dwell 10 h or 60 h with equal probability; windows truncate follow-up uniformly."""
    rng = np.random.default_rng(3)
    n = 20000
    d = rng.choice([10.0, 60.0], n)
    f = rng.uniform(0, 120, n)
    t = pd.DataFrame({"follow_up_h": f, "dwell_h": np.where(d <= f, d, np.nan), "complete": d <= f})
    w = dw.ipcw_weights(t)
    comp = t["complete"]
    naive = (t.loc[comp, "dwell_h"] == 60).mean()
    weighted = np.average(t.loc[comp, "dwell_h"] == 60, weights=w[comp])
    assert naive < 0.4 and weighted == pytest.approx(0.5, abs=0.02)


def test_kaplan_meier_handles_censoring():
    km = dw.kaplan_meier(np.array([1.0, 2.0, 3.0, 4.0]), np.array([1, 0, 1, 1]))
    assert list(km["survival"].round(4)) == [0.75, 0.375, 0.0]


def test_weighted_median_and_group_fallback():
    X = pd.DataFrame({"terminal_id": ["a", "a", "b", "b", "b"]})
    y = np.array([1.0, 3.0, 10.0, 20.0, 30.0])
    m = dw.WeightedMedian("terminal_id").fit(X, y, sample_weight=np.array([1, 3, 1, 1, 1]))
    assert m.medians_["a"] == 3.0 and m.medians_["b"] == 20.0
    assert m.predict(pd.DataFrame({"terminal_id": ["c"]}))[0] == m.global_


def _cfg(start="2023-01-17", end="2023-01-23"):
    return {"pilot": {"window_utc": [start, end]}}


def test_stays_apply_quality_lookback_and_censoring_rules():
    t = lambda h: pd.Timestamp("2023-01-17T00:00Z") + pd.Timedelta(hours=h)  # noqa: E731
    visits = pd.DataFrame({
        "visit_id": list("ABCDEF"), "vessel_identifier": [f"MMSI99900000{i}" for i in range(6)],
        "terminal_arrival_utc": [t(60), t(20), t(60), t(100), t(60), t(150)],
        "berth_departure_utc": [t(80), t(40), t(80), pd.NaT, t(80), pd.NaT],
        "left_censored": [False, False, True, False, False, False], "long_gap": [False] * 6})
    events = pd.DataFrame([{"visit_id": v, "event_type": "terminal_arrival", "estimated_timestamp_utc": a,
                            "quality_status": "ok", "interval_minutes": 45.0 if v == "E" else 2.0}
                           for v, a in zip(visits["visit_id"], visits["terminal_arrival_utc"], strict=True)])
    tiers = pd.DataFrame({"visit_id": list("ABCDEF"), "gov_tier": ["government_supported_container"] * 6})
    s = dw.stays(visits, events, tiers, _cfg()).set_index("visit_id")
    assert s.loc["A", "dwell_exclusion_reason"] == "" and s.loc["A", "dwell_capped_h"] == 20.0
    assert s.loc["B", "dwell_exclusion_reason"] == "within_48h_lookback"
    assert s.loc["C", "dwell_exclusion_reason"] == "left_censored"
    assert s.loc["E", "dwell_exclusion_reason"] == "arrival_interval_too_wide"
    assert not s.loc["D", "complete"] and np.isnan(s.loc["D", "dwell_capped_h"])      # censored, follow-up < 120 h
    long = dw.stays(visits, events, tiers, _cfg(end="2023-01-31")).set_index("visit_id")
    assert long.loc["D", "dwell_capped_h"] == dw.CAP_H                                # >= 120 h follow-up, still berthed


def test_gate_counts():
    tr = pd.DataFrame({"complete": [True] * 80})
    ev = pd.DataFrame({"vessel_identifier": [f"MMSI9990000{i:02d}" for i in range(60)]})
    assert dw.gate(tr, ev)["open"]
    assert not dw.gate(tr.iloc[:79], ev.iloc[:29])["open"]


def _anch_events(end_available_h, t=lambda h: pd.Timestamp("2023-01-17T00:00Z") + pd.Timedelta(hours=h)):
    return pd.DataFrame([
        {"visit_id": "V1", "event_type": "anchorage_start", "estimated_timestamp_utc": t(1), "available_time_utc": t(1.5)},
        {"visit_id": "V1", "event_type": "anchorage_end", "estimated_timestamp_utc": t(4), "available_time_utc": t(end_available_h)},
    ])


def test_anchorage_episode_estimated_before_t0_but_available_after_t0_is_excluded():
    """Regression (v1.0): the episode is estimated to end at 04:00, before t0 = 05:00, but the detector
    only confirms the end at 06:00. At t0 it is unknown, so it must not count."""
    t0 = pd.Timestamp("2023-01-17T05:00Z")
    late = dw.anchorage_before(["V1"], [t0], _anch_events(end_available_h=6))
    assert late["V1"] == 0.0
    known = dw.anchorage_before(["V1"], [t0], _anch_events(end_available_h=4.5))
    assert known["V1"] == pytest.approx(3.0)
    # an episode not yet known to have started by t0 does not count either
    assert dw.anchorage_before(["V1"], [pd.Timestamp("2023-01-17T01:00Z")], _anch_events(4.5))["V1"] == 0.0


def test_visit_elapsed_time_is_used_only_if_its_entry_event_was_available_by_t0():
    t = lambda h: pd.Timestamp("2023-01-17T00:00Z") + pd.Timedelta(hours=h)  # noqa: E731
    visits = pd.DataFrame({"visit_id": ["V1", "V2"], "entry_utc": [t(1), t(1)],
                           "terminal_arrival_available_utc": [t(4), t(4)], "pre_terminal_elapsed_hours": [2.0, 2.0]})
    events = pd.DataFrame([
        {"visit_id": "V1", "event_type": "harbor_entry", "estimated_timestamp_utc": t(1), "available_time_utc": t(1.1)},
        {"visit_id": "V2", "event_type": "harbor_entry", "estimated_timestamp_utc": t(1), "available_time_utc": t(5)}])
    e = dw.elapsed_known_at(visits, events)
    assert e["V1"] == 2.0 and np.isnan(e["V2"])
