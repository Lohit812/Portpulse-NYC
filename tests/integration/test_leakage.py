import numpy as np
import pandas as pd
import pytest

from portpulse.events.detector import detect_events
from portpulse.features.build import FeatureSpec, audit_features, compute_features, model_features
from portpulse.geography.geofences import GeofenceSet


def test_audit_passes_real_features_and_rejects_terminal_identity(demo_run):
    audit = pd.read_parquet(demo_run.out("processed", "feature_audit.parquet"))
    bad = audit[~audit["eligible"]]
    assert bad["feature_name"].tolist() == ["terminal_id"]
    assert (audit.loc[audit["eligible"], "rows_violating"] == 0).all()
    assert "terminal_id" not in model_features(audit)
    assert "terminal_id" in model_features(audit, allow_oracle=("terminal_id",))
    for col in ("source", "event_time", "availability_time", "prediction_time_constraint", "missing_value_policy"):
        assert audit[col].str.len().gt(0).all()


def test_a_feature_built_from_the_future_fails_the_audit(demo_run):
    table = pd.read_parquet(demo_run.out("processed", "modeling_table.parquet"))
    table["future_anchorage_hours"] = table["anchorage_hours_inferred"]
    leaky = FeatureSpec("future_anchorage_hours", "visit summary", "anchorage end", "after the anchorage ended",
                        "<= prediction time", "0", "lagged_observation", "terminal_arrival_utc")
    result = audit_features([leaky], table).iloc[0]
    assert result["rows_violating"] == len(table) and not result["eligible"]
    assert "future_anchorage_hours" not in model_features(audit_features([leaky], table))


def test_features_are_identical_when_everything_after_prediction_time_is_deleted(demo_run):
    """Strongest leakage test: rebuild the world from AIS truncated at t0 and compare features."""
    cfg = demo_run
    table = pd.read_parquet(cfg.out("processed", "modeling_table.parquet"))
    ais = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"))
    vessels = pd.read_parquet(cfg.out("processed", "vessels.parquet"))
    weather = pd.read_parquet(cfg.path("weather"))
    geo = GeofenceSet.load(cfg.path("geofences"))
    audit = pd.read_parquet(cfg.out("processed", "feature_audit.parquet"))
    feats = [f for f in model_features(audit)]
    rows = table.iloc[np.linspace(5, len(table) - 1, 6).astype(int)]
    for _, row in rows.iterrows():
        t0 = row["prediction_time_utc"]
        past = ais[ais["timestamp_utc"] <= t0]
        events, visits, trace = detect_events(past, geo, cfg["events"])
        assert row["visit_id"] in set(visits["visit_id"])          # the visit is knowable at t0
        pred = pd.DataFrame([{"visit_id": row["visit_id"], "vessel_identifier": row["vessel_identifier"],
                              "prediction_time_utc": t0}])
        again = compute_features(pred, events, trace, vessels, weather[weather["available_time_utc"] <= t0], geo,
                                 cfg["features"], cfg["cohort"]["primary_statuses"],
                                 cfg["events"]["long_gap_minutes"]).iloc[0]
        for f in feats:
            assert again[f] == pytest.approx(row[f], nan_ok=True), f"{f} changed for {row['visit_id']}"


def test_local_time_features_come_from_explicit_utc_conversion(demo_run):
    table = pd.read_parquet(demo_run.out("processed", "modeling_table.parquet"))
    local = table["prediction_time_utc"].dt.tz_convert("America/New_York")
    assert (table["day_of_week"] == local.dt.day_of_week).all()
    hour = local.dt.hour + local.dt.minute / 60
    assert np.allclose(table["arrival_hour_sin"], np.sin(2 * np.pi * hour / 24))
