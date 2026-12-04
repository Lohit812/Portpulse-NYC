import numpy as np
import pandas as pd
import pytest

from portpulse.config import load_config
from portpulse.geography.geodesy import distance_m, implied_speed_knots
from portpulse.quality.checks import (
    FLAG_POLICY,
    imo_checksum_ok,
    quality_summary,
    run_quality_checks,
)

Q = load_config()["quality"]


def frame(rows):
    """rows: (mmsi, minute|None, lat, lon, sog, hdg, imo)"""
    t0 = pd.Timestamp("2031-01-06T00:00:00Z")
    df = pd.DataFrame(rows, columns=["mmsi", "minute", "latitude", "longitude",
                                     "speed_over_ground_knots", "heading_degrees", "imo"])
    df["timestamp_utc"] = t0 + pd.to_timedelta(df["minute"].astype(float), unit="m")
    df["course_over_ground_degrees"] = 10.0
    df["imo"] = df["imo"].astype("Int64")
    df["source_row_number"] = range(len(df))
    df["source_record_id"] = [f"r{i}" for i in range(len(df))]
    return df.drop(columns="minute")


def flags(df, i):
    return {f for f in FLAG_POLICY if df[f].iloc[i]}


def test_each_defect_is_flagged_and_clean_rows_are_not():
    df = run_quality_checks(frame([
        (1, 0, 40.50, -73.90, 10.0, 90, 9900019),    # 0 clean
        (1, 2, 40.505, -73.905, 10.0, 90, 9900019),  # 1 clean
        (1, 2, 40.505, -73.905, 10.0, 90, 9900019),  # 2 exact duplicate
        (1, 4, 41.50, -72.90, 10.0, 90, 9900019),    # 3 isolated spike (~140 km away)
        (1, 6, 40.51, -73.91, 102.3, 511, 9900019),  # 4 sentinel SOG and heading
        (1, 8, 91.0, 181.0, 10.0, 90, 9900019),      # 5 invalid coordinates
        (1, None, 40.52, -73.92, 10.0, 90, 9900019), # 6 bad timestamp
        (1, 10, 40.515, -73.915, 10.0, 90, 9900012), # 7 IMO fails check digit
        (1, 90, 40.52, -73.92, 10.0, 90, 9900019),   # 8 gap of 80 min
        (1, 92, 40.52, -73.92, 10.0, 90, 9900019),   # 9 conflicting pair ...
        (1, 92, 40.55, -73.92, 10.0, 90, 9900019),   # 10 ... same time, 3 km apart
        (1, 93, 40.80, -73.92, 10.0, 90, 9900019),   # 11 31 km in 1 min from row 8 -> implied speed
    ]), Q)
    assert flags(df, 0) == set() and flags(df, 1) == set()
    assert "qf_duplicate" in flags(df, 2)
    assert "qf_position_spike" in flags(df, 3)
    assert {"qf_invalid_sog", "qf_invalid_heading"} <= flags(df, 4)
    assert np.isnan(df["speed_over_ground_knots"].iloc[4])         # sentinel nulled, row kept
    assert not df["excluded"].iloc[4]
    assert "qf_invalid_coordinates" in flags(df, 5)
    assert "qf_bad_timestamp" in flags(df, 6)
    assert "qf_identifier_inconsistent" in flags(df, 7)
    assert "qf_gap_before" in flags(df, 8) and df["gap_minutes_before"].iloc[8] == pytest.approx(80)
    assert "qf_conflicting_position" in flags(df, 9) and "qf_conflicting_position" in flags(df, 10)
    assert "qf_implied_speed" in flags(df, 11)
    assert len(df) == 12                                           # nothing silently dropped
    assert df.loc[df["excluded"], "exclusion_reason"].ne("").all()
    assert "position_spike" in df["quality_flags"].iloc[3]


def test_out_of_order_uses_delivery_order():
    df = frame([(1, 0, 40.5, -73.9, 10, 90, None), (1, 4, 40.51, -73.91, 10, 90, None),
                (1, 2, 40.505, -73.905, 10, 90, None)])
    out = run_quality_checks(df, Q)
    assert out["qf_out_of_order"].tolist() == [False, False, True]
    assert not out["excluded"].iloc[2]                              # flagged, still usable once sorted


def test_real_course_change_is_not_a_spike():
    # A steady track must not be flagged even though points are kilometres apart.
    rows = [(1, 10 * k, 40.40 + 0.03 * k, -73.80, 12, 0, None) for k in range(6)]
    out = run_quality_checks(frame(rows), Q)
    assert not out["qf_position_spike"].any() and not out["qf_implied_speed"].any()


def test_imo_check_digit():
    s = pd.Series([9074729, 9074728, 123, None], dtype="Int64")   # 9074729 is the textbook valid example
    assert imo_checksum_ok(s).tolist() == [True, False, False, True]


def test_distances_are_geodesic_not_planar():
    # One degree of longitude at 40.6N is ~84.6 km; a planar degree would give ~111 km.
    d = float(distance_m(-74.0, 40.6, -73.0, 40.6))
    assert 84_000 < d < 85_500
    assert float(distance_m(-74.0, 40.0, -74.0, 41.0)) == pytest.approx(111_000, rel=0.01)
    assert np.isnan(implied_speed_knots(np.array([100.0]), np.array([0.0]))[0])
    assert implied_speed_knots(np.array([1852.0]), np.array([3600.0]))[0] == pytest.approx(1.0)


def test_quality_summary_lists_every_check():
    out = run_quality_checks(frame([(1, 0, 40.5, -73.9, 10, 90, None)]), Q)
    summary = quality_summary(out)
    assert set(summary["check_number"]) >= {str(i) for i in range(1, 11)}


def test_out_of_order_is_source_aware():
    rows = [(1, 0, 40.5, -73.9, 10, 90, None), (1, 4, 40.51, -73.91, 10, 90, None), (1, 2, 40.505, -73.905, 10, 90, None)]
    stream = frame(rows).assign(source_dataset="SYNTHETIC_DEMO")
    archive = frame(rows).assign(source_dataset="MARINECADASTRE_AIS")
    unknown = frame(rows).assign(source_dataset="SOME_NEW_FEED")
    assert run_quality_checks(stream, Q)["qf_out_of_order"].tolist() == [False, False, True]
    assert not run_quality_checks(archive, Q)["qf_out_of_order"].any()
    assert run_quality_checks(unknown, Q)["qf_out_of_order"].tolist() == [False, False, True]   # default: check applies
