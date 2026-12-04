"""`run all` execution states in real-data mode (fabricated fixture, MID 999 MMSIs).

completed / skipped_insufficient_evidence / blocked_missing_input / failed.
"""

import json

import pytest

from portpulse import pipeline
from portpulse.pipeline import (
    BLOCKED_MISSING_INPUT,
    COMPLETED,
    EXECUTION_STATES,
    FAILED,
    SKIPPED_INSUFFICIENT_EVIDENCE,
    PipelineFailed,
    run_all,
)
from tests.integration.real_fixture import _write_registry

EMPIRICAL_TABLES = ("model_cv_results", "metrics_overall", "simulation_arrival_check", "simulation_scenarios",
                    "feature_audit", "model_target_summary")


def _states(results):
    return {k: v["state"] for k, v in results.items()}


def _no_empirical_outputs(cfg):
    tables = cfg.path("reports") / "tables"
    for name in EMPIRICAL_TABLES:
        assert not (tables / f"{name}.csv").exists(), name
    for name in ("modeling_table.parquet", "model_predictions.parquet", "test_predictions.parquet"):
        assert not cfg.out("processed", name).exists(), name


def test_empty_verified_cohort_skips_evidence_dependent_steps(pilot_cfg):
    results = run_all(pilot_cfg)                           # no registry at all
    assert set(_states(results).values()) <= set(EXECUTION_STATES)
    assert "generate" not in results
    for step in ("ingest", "quality", "cohort", "events", "validate-events", "report"):
        assert results[step]["state"] == COMPLETED, step
    for step in ("features", "train", "evaluate", "simulate"):
        assert results[step]["state"] == SKIPPED_INSUFFICIENT_EVIDENCE, step
        assert "0 vessels passed the evidence rule" in results[step]["reason"]
    _no_empirical_outputs(pilot_cfg)
    status = json.loads(pilot_cfg.out("processed", "run_status.json").read_text())
    assert _states(status) == _states(results)
    report = (pilot_cfg.path("reports") / "run_feasibility_report.md").read_text()
    assert "skipped_insufficient_evidence" in report and "no empirical findings" in report
    assert "Evidence-verified container vessels: **0**" in report


def test_unsupported_registry_claim_still_skips(pilot_cfg):
    _write_registry(pilot_cfg, link_record="free text")    # high-confidence claim without valid evidence
    results = run_all(pilot_cfg)
    assert results["features"]["state"] == SKIPPED_INSUFFICIENT_EVIDENCE
    _no_empirical_outputs(pilot_cfg)


def test_verified_vessel_without_weather_is_blocked_not_failed(pilot_cfg):
    _write_registry(pilot_cfg)                             # one fully evidenced (fixture) vessel
    results = run_all(pilot_cfg)
    counts = pipeline.evidence_counts(pilot_cfg)
    assert counts["verified_container_vessels"] == 1
    assert counts["primary_eligible_visits"] >= 1
    assert results["features"]["state"] == BLOCKED_MISSING_INPUT and "weather" in results["features"]["reason"]
    assert results["train"]["state"] == BLOCKED_MISSING_INPUT
    assert results["evaluate"]["state"] == BLOCKED_MISSING_INPUT
    assert results["simulate"]["state"] == SKIPPED_INSUFFICIENT_EVIDENCE   # events not independently validated
    assert results["report"]["state"] == COMPLETED
    _no_empirical_outputs(pilot_cfg)


def test_a_failing_step_is_recorded_blocks_downstream_and_still_reports(pilot_cfg, monkeypatch):
    def boom(cfg):
        raise ValueError("simulated defect")
    monkeypatch.setitem(pipeline.STEPS, "events", boom)
    with pytest.raises(PipelineFailed):
        run_all(pilot_cfg)
    status = json.loads(pilot_cfg.out("processed", "run_status.json").read_text())
    assert status["events"] == {"state": FAILED, "reason": "ValueError: simulated defect"}
    assert status["validate-events"]["state"] == BLOCKED_MISSING_INPUT
    assert status["report"]["state"] == COMPLETED
    assert "failed" in (pilot_cfg.path("reports") / "run_feasibility_report.md").read_text()
