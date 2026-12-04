import pytest

from portpulse.config import load_config
from portpulse.events import detector as d
from tests.conftest import (
    ANCHOR,
    BAY_BERTH,
    IN1,
    NARROWS,
    NEWARK_APPROACH_NOT_BERTH,
    OUT1,
    OUT2,
    UPPER,
    stay,
    track,
)

P = load_config()["events"]
INBOUND = [(0, *OUT1, 14), (5, *OUT2, 14), (12, *IN1, 11), (40, *NARROWS, 10), (55, *UPPER, 9)]


def run(points):
    ev, visits, trace = d.detect_events(track(points), pytest.geo, P)
    return ev, visits, trace


@pytest.fixture(autouse=True)
def _geo(geo):
    pytest.geo = geo


def types(ev):
    return ev["event_type"].tolist() if len(ev) else []


def test_direct_visit_entry_arrival_departure_exit():
    pts = INBOUND + stay(70, BAY_BERTH, 600) + [(680, *UPPER, 8), (700, *NARROWS, 10), (730, *IN1, 12), (740, *OUT2, 14)]
    ev, visits, trace = run(pts)
    assert types(ev) == ["harbor_entry", "terminal_arrival", "berth_departure", "harbor_exit"]
    v = visits.iloc[0]
    assert v["terminal_id"] == "bayonne" and v["n_anchorage_episodes"] == 0     # no anchorage required
    assert v["primary_eligible"] and not v["left_censored"] and not v["right_censored"]
    entry = ev.iloc[0]
    assert entry["timestamp_method"] == "interpolated"
    assert entry["earliest_plausible_timestamp_utc"] < entry["estimated_timestamp_utc"] < entry["latest_plausible_timestamp_utc"]
    assert v["elapsed_lower_hours"] <= v["pre_terminal_elapsed_hours"] <= v["elapsed_upper_hours"]
    assert v["berth_occupancy_hours_inferred"] == pytest.approx(10.0, abs=0.3)
    assert set(trace["state"]) <= set(d.ALLOWED_TRANSITIONS)


def test_anchorage_episode_is_confirmed_only_when_sustained():
    pts = INBOUND[:4] + stay(50, ANCHOR, 120) + [(180, *UPPER, 8)] + stay(200, BAY_BERTH, 300)
    ev, visits, _ = run(pts)
    assert types(ev) == ["harbor_entry", "anchorage_start", "anchorage_end", "terminal_arrival"]
    assert visits.iloc[0]["anchorage_hours_inferred"] == pytest.approx(2.0, abs=0.3)
    assert visits.iloc[0]["right_censored"]                       # data ended at the berth
    # A short slow passage through the anchorage polygon is a rejected candidate, not an episode.
    brief = INBOUND[:4] + stay(50, ANCHOR, 10) + [(70, *UPPER, 8)] + stay(90, BAY_BERTH, 300)
    ev2, _, trace2 = run(brief)
    assert "anchorage_start" not in types(ev2)
    assert d.ANCH_CAND in set(trace2["state"]) and d.ANCH_CONF not in set(trace2["state"])


def test_single_stationary_point_at_berth_is_not_an_arrival():
    pts = INBOUND + [(70, *BAY_BERTH, 0.1), (75, *UPPER, 8), (95, *NARROWS, 10), (125, *IN1, 12), (135, *OUT2, 14)]
    ev, visits, _ = run(pts)
    assert types(ev) == ["harbor_entry", "harbor_exit"]
    assert visits.iloc[0]["exclusion_reason"] == "no_terminal_arrival_detected"


def test_stationary_near_terminal_but_outside_berth_zone_is_not_berthed():
    pts = INBOUND + stay(80, NEWARK_APPROACH_NOT_BERTH, 300)
    ev, _, trace = run(pts)
    assert "terminal_arrival" not in types(ev)
    assert d.APPROACH in set(trace["state"])


def test_gap_across_entry_widens_interval_and_excludes_from_primary():
    pts = [(0, *OUT1, 14), (95, *NARROWS, 10), (110, *UPPER, 9)] + stay(125, BAY_BERTH, 300)
    ev, visits, _ = run(pts)
    entry = ev[ev["event_type"] == "harbor_entry"].iloc[0]
    assert entry["interval_minutes"] == pytest.approx(95) and entry["quality_status"] == "uncertain_gap"
    assert entry["confidence_category"] == "low"
    assert not visits.iloc[0]["primary_eligible"]
    assert visits.iloc[0]["exclusion_reason"] == "entry_interval_too_wide"


def test_first_seen_inside_is_left_censored_without_fabricated_entry():
    ev, visits, _ = run(stay(0, BAY_BERTH, 300) + [(310, *UPPER, 8), (330, *NARROWS, 10), (360, *IN1, 12), (370, *OUT2, 14)])
    assert "harbor_entry" not in types(ev)
    v = visits.iloc[0]
    assert v["left_censored"] and str(v["entry_utc"]) == "NaT" and not v["primary_eligible"]
    arrival = ev[ev["event_type"] == "terminal_arrival"].iloc[0]
    assert arrival["quality_status"] == "start_unobserved" and arrival["confidence_category"] == "uncertain"


def test_transient_boundary_excursion_is_not_a_visit():
    ev, visits, _ = run([(0, *OUT1, 14), (5, *OUT2, 14), (8, *IN1, 11), (11, *OUT2, 14), (20, *OUT1, 14)])
    assert len(visits) == 0 and set(ev["quality_status"]) == {"transient_crossing"}


def test_long_silence_resets_state_to_unknown_and_never_invents_an_exit():
    pts = INBOUND + [(55 + 600, *OUT1, 14), (55 + 610, *OUT1, 14)]
    ev, visits, trace = run(pts)
    assert types(ev) == ["harbor_entry"]
    assert visits.iloc[0]["exit_not_observed"] and str(visits.iloc[0]["exit_utc"]) == "NaT"


def test_repeat_visits_get_distinct_stable_ids():
    one = INBOUND + stay(70, BAY_BERTH, 200) + [(280, *UPPER, 8), (300, *NARROWS, 10), (330, *IN1, 12), (340, *OUT2, 14)]
    two = [(m + 3000, lon, lat, s) for m, lon, lat, s in one]
    _, visits, _ = run(one + two)
    _, again, _ = run(one + two)
    assert len(visits) == 2 and visits["visit_id"].nunique() == 2
    assert visits["visit_id"].tolist() == again["visit_id"].tolist()
    _, first_only, _ = run(one)
    assert first_only["visit_id"].iloc[0] == visits["visit_id"].iloc[0]   # id does not depend on later data


def test_illegal_transition_raises(geo):
    det = d.VesselDetector("X", track(INBOUND), geo, P)
    det.state = d.OUTSIDE
    with pytest.raises(d.IllegalTransition):
        det._set(d.BERTH_CONF)


def test_confidence_is_a_pure_function_of_interval_width():
    th = P["confidence_minutes"]
    assert [d.confidence_category(m, th) for m in (1, 10, 11, 30, 31, 120, 121, float("nan"))] == \
        ["high", "high", "medium", "medium", "low", "low", "uncertain", "uncertain"]
