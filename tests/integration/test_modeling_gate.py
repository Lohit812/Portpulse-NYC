"""Real-data modelling gate is recomputed from evidence (fabricated fixture: MID 999 MMSI, fixture
captures, fixture reviewers and fixture berth-log ids). Thresholds are lowered to the fixture's size."""

import json

import pandas as pd
import pytest

from portpulse.datasets import validation_state as vs
from portpulse.pipeline import real_modeling_gate, run_all, step_validate_events
from tests.integration.real_fixture import _write_registry
from tests.integration.test_validated_dataset import _independent, _labels, _run

FIXTURE_GATE = {"min_verified_container_vessels": 1, "min_validated_visits": 1, "min_reviewers_per_visit": 2,
                "min_double_reviewed_fraction": 1.0, "min_independent_confirmed_visits": 1,
                "min_independent_confirmed_fraction": 1.0, "max_independent_disagreement_fraction": 0.0}


def _write_labels(cfg, frames: dict):
    d = cfg.root / "review"
    d.mkdir(exist_ok=True)
    for name, df in frames.items():
        df.to_csv(d / f"event_review_labels_{name}.csv", index=False)


def _two_reviewers(cfg, offset=10):
    a = _independent(cfg, arrival_offset_min=offset)
    b = a.copy()
    b["reviewer_name"] = "B. Reviewer"
    return {"ar": a, "br": b}


@pytest.fixture
def ready(pilot_cfg):
    """One evidence-verified vessel, one visit, independent records, two reviewers; gate thresholds for 1 visit."""
    pilot_cfg["modeling"]["real_data_gate"] = dict(FIXTURE_GATE)
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    _write_labels(pilot_cfg, _two_reviewers(pilot_cfg))
    step_validate_events(pilot_cfg)
    return pilot_cfg


def test_gate_opens_only_when_every_threshold_is_met(ready):
    g = real_modeling_gate(ready)
    assert g["open"], g["reasons"]
    assert g["counts"]["distinct_verified_vessels_with_validated_visits"] == 1
    assert g["counts"]["independent_confirmed_visits"] == 1 and g["counts"]["double_reviewed_visits"] == 1


@pytest.mark.parametrize("key,value,expect", [
    ("min_verified_container_vessels", 2, "distinct verified vessels"),
    ("min_validated_visits", 2, "validated visits < 2"),
    ("min_reviewers_per_visit", 3, "fewer than 3 accepting reviewer"),
    ("min_independent_confirmed_visits", 2, "confirmed by independent records < 2"),
])
def test_each_threshold_closes_the_gate(ready, key, value, expect):
    ready["modeling"]["real_data_gate"][key] = value
    g = real_modeling_gate(ready)
    assert not g["open"] and any(expect in r for r in g["reasons"])


def test_default_thresholds_keep_the_gate_closed_for_one_visit(ready):
    ready["modeling"].pop("real_data_gate")
    g = real_modeling_gate(ready)
    assert not g["open"] and any("< 30" in r for r in g["reasons"]) and any("< 100" in r for r in g["reasons"])


def test_manual_review_alone_does_not_meet_independent_validation(ready):
    a, b = _labels(ready), _labels(ready)
    b["reviewer_name"] = "B. Reviewer"
    _write_labels(ready, {"ar": a, "br": b})
    step_validate_events(ready)
    g = real_modeling_gate(ready)
    assert g["counts"]["validated_visits"] == 1 and g["counts"]["independent_confirmed_visits"] == 0
    assert not g["open"]


def test_disagreeing_independent_record_closes_the_gate(ready):
    _write_labels(ready, _two_reviewers(ready, offset=300))
    step_validate_events(ready)
    g = real_modeling_gate(ready)
    assert not g["open"] and g["counts"]["validated_visits"] == 0
    assert g["counts"]["unresolved_independent_visits"] == 1


def test_missing_evidence_closes_the_gate_and_flags_stale_outputs(ready):
    ready.path("vessel_evidence").unlink()                 # evidence ledger removed after the run
    g = real_modeling_gate(ready)
    assert not g["open"]
    assert any("stale pipeline outputs" in r for r in g["reasons"])
    assert g["counts"]["validated_visits"] == 0             # vessel no longer verified now


def test_invalid_review_labels_do_not_count(ready):
    frames = _two_reviewers(ready)
    for df in frames.values():
        df["reviewer_name"] = "claude"
    _write_labels(ready, frames)
    step_validate_events(ready)
    g = real_modeling_gate(ready)
    assert not g["open"] and g["counts"]["validated_visits"] == 0


def test_stored_artifacts_cannot_open_the_gate(ready):
    for f in (ready.root / "review").glob("*.csv"):
        f.unlink()                                          # no review labels at all ...
    status = ready.out("processed", "event_validation_status.json")
    status.write_text(json.dumps({"status": "validated", "validated_visits": 999}))   # ... but a forged status file
    fake = ready.out("processed", "validated_visits.csv")
    pd.DataFrame({"visit_id": [f"V{i}" for i in range(500)], "inclusion": "included"}).to_csv(fake, index=False)
    g = real_modeling_gate(ready)
    assert not g["open"] and g["counts"]["validated_visits"] == 0
    assert any("stale validation manifest" in r for r in g["reasons"])   # labels changed since validate-events


def test_changed_inputs_after_validate_events_are_reported_as_stale(ready):
    assert real_modeling_gate(ready)["open"]
    frames = _two_reviewers(ready)
    frames["cr"] = frames["ar"].assign(reviewer_name="C. Reviewer")
    _write_labels(ready, frames)                            # a new label file, validate-events not rerun
    g = real_modeling_gate(ready)
    assert not g["open"] and any("stale validation manifest" in r and "labels" in r for r in g["reasons"])
    step_validate_events(ready)
    assert real_modeling_gate(ready)["open"]


def test_reruns_record_every_promotion_and_demotion(ready):
    history = ready.out("processed", "validation_history.jsonl")
    first = [json.loads(x) for x in history.read_text().splitlines()]
    assert len(first) == 1 and len(first[0]["promoted_visits"]) == 1
    step_validate_events(ready)                             # unchanged inputs: no new entry
    assert len(history.read_text().splitlines()) == 1
    _write_labels(ready, _two_reviewers(ready, offset=300))  # now the records disagree
    step_validate_events(ready)
    entries = [json.loads(x) for x in history.read_text().splitlines()]
    assert len(entries) == 2 and len(entries[1]["demoted_visits"]) == 1 and "labels" in entries[1]["changed_inputs"]


def test_run_all_keeps_modelling_skipped_without_weather_even_when_gate_open(ready):
    results = run_all(ready)
    assert results["features"]["state"] == "blocked_missing_input"
    assert results["train"]["state"] == "blocked_missing_input"
    assert not ready.out("processed", "model_predictions.parquet").exists()


def test_fingerprint_covers_every_input(ready):
    fp = vs.fingerprint(ready)
    assert {"registry", "evidence_ledger", "geofences", "detector_source", "ais_quality", "visits", "labels"} <= set(fp)
    assert len(fp["labels"]) == 2
