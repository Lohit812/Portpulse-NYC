"""Stop-episode + DBSCAN detector on constructed tracks (fictional MID 999 vessels)."""

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point, box

from portpulse.events.stops import (
    ClusterParams,
    Geography,
    StopParams,
    assign_to_frozen,
    build_clusters,
    cluster_episodes,
    downsample,
    stop_episodes,
    to_m,
)
from portpulse.proxy import analysis as pa

T0 = pd.Timestamp("2024-06-25T00:00Z")


def track(mmsi, segments):
    """segments: list of (minutes, lon, lat, sog, step_min) blocks; positions drift by `drift` deg."""
    rows, t = [], 0.0
    for minutes, lon, lat, sog, step in segments:
        for k in np.arange(0, minutes, step):
            rows.append({"mmsi": mmsi, "timestamp_utc": T0 + pd.Timedelta(minutes=t + k), "longitude": lon,
                         "latitude": lat, "speed_over_ground_knots": sog, "excluded": False})
        t += minutes
    return pd.DataFrame(rows)


BERTH = (-74.1416, 40.6702)


def berth_call(mmsi=999000001, stay=180, step=1.0, gap_at=None, gap_len=0):
    a = track(mmsi, [(60, -74.10, 40.65, 8.0, 1.0), (stay, *BERTH, 0.1, step), (60, -74.10, 40.65, 8.0, 1.0)])
    if gap_at is not None:
        t = a["timestamp_utc"]
        drop = (t >= T0 + pd.Timedelta(minutes=gap_at)) & (t < T0 + pd.Timedelta(minutes=gap_at + gap_len))
        a = a[~drop]
    return a


def test_one_berth_stay_gives_one_episode_with_bracketing_intervals():
    ep = stop_episodes(berth_call())
    assert len(ep) == 1
    e = ep.iloc[0]
    assert e["first_obs_utc"] == T0 + pd.Timedelta(minutes=60)
    assert e["start_earliest_utc"] == T0 + pd.Timedelta(minutes=59)          # last moving report before
    assert e["last_obs_utc"] == T0 + pd.Timedelta(minutes=239)
    assert e["end_latest_utc"] == T0 + pd.Timedelta(minutes=240)
    assert not e["start_unobserved"] and not e["end_unobserved"]
    assert e["dwell_observed_hours"] == pytest.approx(179 / 60)
    assert abs(e["median_lon"] - BERTH[0]) < 1e-9


def test_short_stay_below_min_dwell_is_not_an_episode():
    assert stop_episodes(berth_call(stay=45)).empty


def test_gap_longer_than_limit_splits_the_stay():
    ep = stop_episodes(berth_call(stay=300, gap_at=150, gap_len=45))
    assert len(ep) == 2
    assert ep.iloc[0]["end_unobserved"] and ep.iloc[1]["start_unobserved"]


def test_gap_shorter_than_limit_does_not_split():
    assert len(stop_episodes(berth_call(stay=300, gap_at=150, gap_len=20))) == 1


def test_position_outside_radius_ends_the_episode():
    a = track(999000002, [(90, *BERTH, 0.1, 1.0), (90, BERTH[0] + 0.01, BERTH[1], 0.1, 1.0)])   # ~840 m east
    ep = stop_episodes(a, StopParams(radius_m=150))
    assert len(ep) == 2
    assert len(stop_episodes(a, StopParams(radius_m=2000))) == 2                  # the jump also breaks implied speed
    assert len(stop_episodes(a, StopParams(radius_m=2000, implied_speed_margin_kn=100))) == 1


def test_missing_sog_with_fast_implied_speed_is_not_a_stop():
    a = track(999000003, [(120, -74.0, 40.6, np.nan, 1.0)])
    a["longitude"] = -74.0 + np.arange(len(a)) * 0.003          # ~250 m/min = 8 kn
    assert stop_episodes(a).empty


def test_window_edge_is_flagged_unobserved():
    a = track(999000004, [(120, *BERTH, 0.0, 1.0)])
    e = stop_episodes(a).iloc[0]
    assert e["start_unobserved"] and e["end_unobserved"]


def test_downsampling_keeps_one_report_per_bin():
    a = berth_call()
    assert len(downsample(a, 5)) == pytest.approx(len(a) / 5, abs=2)
    assert len(downsample(a, None)) == len(a)


def _geo():
    zone = to_m(box(BERTH[0] - 0.002, BERTH[1] - 0.002, BERTH[0] + 0.002, BERTH[1] + 0.002))
    anch = to_m(box(-74.06, 40.60, -74.04, 40.62))
    return Geography(berth_zones_m=[("newark_elizabeth", zone)], anchorages_m=[("anchorage_x", anch)],
                     container_points_m=[], other_points_m=[to_m(Point(-73.95, 40.70))])


def test_clusters_are_labelled_from_geography_and_frozen_assignment_works():
    calls = pd.concat([berth_call(999000010 + i) for i in range(3)] +
                      [track(999000020 + i, [(120, -74.05, 40.61, 0.0, 1.0)]) for i in range(2)] +
                      [track(999000030 + i, [(120, -73.80, 40.40, 0.0, 1.0)]) for i in range(2)], ignore_index=True)
    ep = stop_episodes(calls)
    lab = cluster_episodes(ep, ClusterParams(250, 2))
    cl = build_clusters(ep, lab, _geo(), ClusterParams(250, 2))
    assert sorted(cl["label"]) == ["anchorage", "container_terminal", "unassigned"]
    later = stop_episodes(berth_call(999000099))
    a = assign_to_frozen(later, cl, 250)
    assert a["cluster_label"].iloc[0] == "container_terminal" and a["facility"].iloc[0] == "newark_elizabeth"
    far = stop_episodes(track(999000098, [(120, -73.60, 40.30, 0.0, 1.0)]))
    assert assign_to_frozen(far, cl, 250)["cluster_label"].iloc[0] == "unclustered"


def test_polygon_arrival_matching_and_tier_rule():
    ep = stop_episodes(berth_call(999000041)).assign(cluster_label="container_terminal", facility="newark_elizabeth")
    arrivals = pd.DataFrame({"visit_id": ["V1", "V2"], "mmsi": [999000041, 999000041],
                             "estimated_timestamp_utc": [T0 + pd.Timedelta(minutes=62), T0 + pd.Timedelta(hours=10)]})
    m = pa.match_polygon_to_clusters(arrivals, ep)
    assert m.loc[0, "matched_episode"] != "" and m.loc[0, "cluster_minus_polygon_min"] == pytest.approx(-2)
    assert m.loc[1, "matched_episode"] == ""
    s = pa.agreement_summary(m.assign(mmsi=999000041), ep, {999000041})
    assert s["matched"] == 1 and s["polygon_only"] == 1 and s["cluster_only_episodes"] == 0
    visits = pd.DataFrame({"visit_id": ["V1"], "vessel_identifier": ["MMSI999000041"],
                           "terminal_arrival_utc": [T0 + pd.Timedelta(minutes=62)], "berth_occupancy_hours_inferred": [3.0],
                           "entry_crossing_class": ["seaward"], "exit_crossing_class": [""]})
    static = pd.DataFrame({"declared_type": [70], "declared_length_m": [300.0]}, index=pd.Index([999000041], name="mmsi"))
    tv = pa.tier_visits(visits, static, m)
    assert tv["evidence_tier"].iloc[0] == pa.TIER_PROBABLE
    tug = pa.tier_visits(visits, static.assign(declared_type=52), m)
    assert tug["evidence_tier"].iloc[0] == "not_in_proxy_tier" and tug["tier_failed_on"].iloc[0] == "declared_type_not_cargo"
    river = pa.tier_visits(visits.assign(entry_crossing_class="closure"), static, m)
    assert river["tier_failed_on"].iloc[0] == "no_seaward_crossing"
    assert pa.tier_visits(visits.assign(entry_crossing_class="closure"), static, m, require_voyage=False)[
        "evidence_tier"].iloc[0] == pa.TIER_PROBABLE


def test_visit_with_several_terminal_calls_stays_one_row_and_uses_its_own_first_call():
    """Regression: the first proxy-track run merged every arrival event of a multi-call visit and
    duplicated the visit (2024 stability window: 34 measurement rows for 25 visits)."""
    ep = stop_episodes(berth_call(999000042)).assign(cluster_label="container_terminal", facility="newark_elizabeth")
    first, second = T0 + pd.Timedelta(minutes=62), T0 + pd.Timedelta(hours=10)
    arrivals = pd.DataFrame({"visit_id": ["V1", "V1"], "mmsi": [999000042] * 2,
                             "estimated_timestamp_utc": [second, first]})
    m = pa.match_polygon_to_clusters(arrivals, ep)
    visits = pd.DataFrame({"visit_id": ["V1"], "vessel_identifier": ["MMSI999000042"], "terminal_arrival_utc": [first],
                           "berth_occupancy_hours_inferred": [3.0], "entry_crossing_class": ["seaward"],
                           "exit_crossing_class": [""]})
    static = pd.DataFrame({"declared_type": [70], "declared_length_m": [300.0]}, index=pd.Index([999000042], name="mmsi"))
    tv = pa.tier_visits(visits, static, m)
    assert len(tv) == 1 and tv["matched_episode"].iloc[0] != ""
    assert tv["cluster_minus_polygon_min"].iloc[0] == pytest.approx(-2)
