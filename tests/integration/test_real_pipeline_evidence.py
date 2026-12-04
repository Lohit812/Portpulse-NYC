"""P0: the MAIN pipeline (ingest -> quality -> cohort -> events -> train) in real-data mode
must never produce verified_container without evidence that passes the rule.

Rows are fabricated (MID 999 MMSIs, fixture captures). This tests the machinery only.
"""

import json

import pandas as pd
import pytest

from portpulse.pipeline import (
    step_cohort,
    step_evaluate,
    step_events,
    step_ingest,
    step_quality,
    step_train,
)
from portpulse.vessels import cohort as cohort_mod
from portpulse.vessels.cohort import EvidenceRuleViolation
from tests.integration.real_fixture import _write_registry


def _run_cohort(cfg):
    for step in (step_ingest, step_quality, step_cohort):
        step(cfg)
    vessels = pd.read_parquet(cfg.out("processed", "vessels.parquet"))
    resolved = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"))
    info = json.loads(cfg.out("processed", "cohort_evidence_status.json").read_text())
    return vessels, resolved, info


def _status(vessels):
    return dict(zip(vessels["imo"].astype(int), vessels["classification_status"], strict=True))


def test_positive_control_complete_evidence_is_verified(pilot_cfg):
    _write_registry(pilot_cfg)
    vessels, resolved, info = _run_cohort(pilot_cfg)
    assert _status(vessels) == {9074729: "verified_container"}
    assert info["verified_container_vessels"] == 1 and info["rows_failing_evidence_rule"] == 0
    assert (resolved.loc[resolved["mmsi"] == 366999001, "classification_status"] == "verified_container").all()
    assert (resolved.loc[resolved["mmsi"] == 366999002, "classification_status"] == "unknown").all()


def test_missing_ledger_fails_closed(pilot_cfg):
    _write_registry(pilot_cfg)
    pilot_cfg.path("vessel_evidence").unlink()               # registry claims high confidence, no ledger
    vessels, resolved, info = _run_cohort(pilot_cfg)
    assert _status(vessels)[9074729] != "verified_container"
    assert info["evidence_ledger"].startswith("absent")
    assert not (resolved["classification_status"] == "verified_container").any()
    problems = pd.read_csv(pilot_cfg.path("reports") / "tables/registry_problems.csv")
    assert problems["problem"].str.contains("E1|E2|evidence", regex=True).any()


def test_free_text_link_evidence_is_rejected(pilot_cfg):
    _write_registry(pilot_cfg, link_record="checked on a website, matches")
    vessels, _, info = _run_cohort(pilot_cfg)
    assert _status(vessels)[9074729] == "probable_container"
    assert info["rows_failing_evidence_rule"] == 1


def test_link_validity_must_cover_the_actual_ais_observations(pilot_cfg):
    # Fixture AIS is on 2025-06-12; the link is only claimed valid until 2024-12-31.
    _write_registry(pilot_cfg, valid_to_utc="2024-12-31T00:00:00Z")
    vessels, _, _ = _run_cohort(pilot_cfg)
    assert _status(vessels)[9074729] != "verified_container"
    problems = pd.read_csv(pilot_cfg.path("reports") / "tables/registry_problems.csv")
    assert len(problems) >= 1


def test_automated_reviewer_is_rejected(pilot_cfg):
    _write_registry(pilot_cfg, reviewer="claude")
    vessels, _, _ = _run_cohort(pilot_cfg)
    assert _status(vessels)[9074729] != "verified_container"


def test_missing_registry_means_everything_unknown(pilot_cfg):
    vessels, resolved, info = _run_cohort(pilot_cfg)
    assert info["registry"] == "absent" and len(vessels) == 0
    assert resolved["classification_status"].eq("unknown").all()


def test_one_failing_row_demotes_every_row_of_that_vessel(pilot_cfg):
    _write_registry(pilot_cfg)
    reg = pd.read_csv(pilot_cfg.path("registry"), dtype=str)
    second = reg.iloc[0].copy()                              # same IMO, second MMSI, no link evidence
    second["mmsi"], second["link_evidence_id"] = "366999003", ""
    pd.concat([reg, second.to_frame().T]).to_csv(pilot_cfg.path("registry"), index=False)
    vessels, resolved, _ = _run_cohort(pilot_cfg)
    assert _status(vessels)[9074729] != "verified_container"
    assert not (resolved["classification_status"] == "verified_container").any()


def test_invariant_guard_raises_if_classification_bypasses_the_rule(pilot_cfg, monkeypatch):
    _write_registry(pilot_cfg, link_record="free text")
    from portpulse.vessels import registry as reg_mod

    def promote_everything(reg):                             # simulate a regression in classify_vessels
        v = reg_mod.classify_vessels(reg)
        return v.assign(classification_status="verified_container")
    monkeypatch.setattr(cohort_mod, "classify_vessels", promote_everything)
    for step in (step_ingest, step_quality):
        step(pilot_cfg)
    with pytest.raises(EvidenceRuleViolation):
        step_cohort(pilot_cfg)


def test_real_mode_modelling_gate_refuses_to_report_performance(pilot_cfg):
    _write_registry(pilot_cfg)                               # even with one fully verified vessel
    _run_cohort(pilot_cfg)
    step_events(pilot_cfg)
    step_train(pilot_cfg)
    step_evaluate(pilot_cfg)
    status = json.loads(pilot_cfg.out("processed", "modeling_status.json").read_text())
    assert status["open"] is False and "NOT reported" in status["result"]
    assert not pilot_cfg.out("processed", "model_predictions.parquet").exists()
    assert not (pilot_cfg.path("reports") / "tables/metrics_overall.csv").exists()
