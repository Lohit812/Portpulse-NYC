"""The real-data pilot path, exercised on a FIXTURE in the 2025 MarineCadastre layout.

Rows are fabricated (MID 999 MMSIs). This tests the machinery only; it says nothing
about real tracks.
"""

import json

import pandas as pd
import pytest

from portpulse.config import load_config
from portpulse.pilot import run_pilot
from tests.integration.real_fixture import _write_registry


def test_pilot_without_registry_reviews_only_unverified_candidates(pilot_cfg):
    s = run_pilot(pilot_cfg)
    assert s["ais"]["layouts"] == ["marinecadastre_2025_snake_case"] and s["ais"]["rows_rejected_no_mmsi"] == 0
    assert s["registry"] == {"status": "absent", "rows": 0, "status_counts": {}, "verified_container_vessels_in_sample": 0}
    v = s["visits"]
    assert v["review_population_basis"].startswith("UNVERIFIED")
    assert v["candidate_visits"] == 1 and v["with_entry_and_arrival"] == 1
    assert v["terminal_arrival_by_terminal"] == {"bayonne": 1}
    assert s["manual_review"]["visits_reviewed"] == 0
    assert "not computed" in s["event_accuracy"]
    out = pilot_cfg.path("reports") / "pilot"
    assert (out / "review/review_queue.csv").exists() and len(list((out / "review/figures").glob("*.png"))) == 1
    wl = pd.read_csv(out / "vessel_verification_worklist.csv")
    assert wl["mmsi"].iloc[0] == 366999001 and wl["status"].eq("not_looked_up").all()
    assert json.loads((out / "pilot_summary.json").read_text())["geofence_version"] == "v0.2.0-cfr"


def test_pilot_uses_a_registry_backed_by_the_evidence_ledger(pilot_cfg):
    _write_registry(pilot_cfg)
    s = run_pilot(pilot_cfg)
    assert s["registry"]["verified_container_vessels_in_sample"] == 1
    assert s["registry"]["rows_failing_evidence_rule"] == 0
    assert s["visits"]["review_population_basis"] == "verified_container"


def test_pilot_demotes_a_registry_row_whose_link_evidence_is_free_text(pilot_cfg):
    _write_registry(pilot_cfg, link_record="looked it up, it matches")
    s = run_pilot(pilot_cfg)
    assert s["registry"]["verified_container_vessels_in_sample"] == 0
    assert s["registry"]["rows_failing_evidence_rule"] == 1
    assert s["registry"]["status_counts"] == {"probable_container": 1}
    problems = pd.read_csv(pilot_cfg.path("reports") / "pilot/registry_problems.csv")
    assert problems["problem"].str.contains("not an https URL").any()


def test_filled_review_labels_are_summarised(pilot_cfg):
    run_pilot(pilot_cfg)
    labels = pilot_cfg.path("reports") / "pilot/review/review_labels.csv"
    q = pd.read_csv(pilot_cfg.path("reports") / "pilot/review/review_queue.csv")
    pd.DataFrame([{"visit_id": q["visit_id"].iloc[0], "reviewer": "a", "review_date": "2026-11-12",
                   "entry_correct": "yes", "terminal_arrival_correct": "unsure", "terminal_correct": "yes",
                   "anchorage_episodes_correct": "not_applicable"}]).to_csv(labels, index=False)
    s = run_pilot(pilot_cfg)                                           # labels file is never overwritten
    assert s["manual_review"]["visits_reviewed"] == 1
    assert s["manual_review"]["entry_correct"]["yes"] == 1 and s["manual_review"]["terminal_arrival_correct"]["unsure"] == 1


def test_pilot_refuses_the_synthetic_configuration():
    with pytest.raises(RuntimeError):
        run_pilot(load_config("configs/demo.yaml"))


def test_boundary_crossings_are_classified_by_edge(pilot_cfg):
    run_pilot(pilot_cfg)
    c = pd.read_csv(pilot_cfg.path("reports") / "pilot/boundary_crossings.csv")
    entry = c[(c["vessel_identifier"] == "MMSI366999001") & (c["event_type"] == "harbor_entry")]
    assert entry["crossed"].tolist() == ["entry_line_33CFR80.165"] and entry["boundary_edge"].tolist() == [0]


def test_ai_first_pass_labels_are_reported_separately_from_human_labels(pilot_cfg):
    from portpulse.pilot import FIRST_PASS_FILE
    from portpulse.reporting.review import LABEL_COLUMNS
    run_pilot(pilot_cfg)
    review = pilot_cfg.path("reports") / "pilot/review"
    vid = pd.read_csv(review / "review_queue.csv")["visit_id"].iloc[0]
    pd.DataFrame([{**dict.fromkeys(LABEL_COLUMNS, ""), "visit_id": vid, "entry_correct": "yes"}]).to_csv(
        review / FIRST_PASS_FILE, index=False)
    s = run_pilot(pilot_cfg)
    assert s["manual_review"]["visits_reviewed"] == 0
    assert s["ai_first_pass_review"]["visits_reviewed"] == 1 and "not a human review" in s["ai_first_pass_review"]["status"]


def test_human_review_file_is_created_blank_once_and_never_overwritten(pilot_cfg):
    from portpulse.reporting.human_review import JUDGEMENT_COLUMNS
    run_pilot(pilot_cfg)
    f = pilot_cfg.path("reports") / "pilot/review/human_review_labels.csv"
    labels = pd.read_csv(f, dtype=str).fillna("")
    assert len(labels) == 1 and (labels[JUDGEMENT_COLUMNS] == "").all().all()    # no judgement is generated
    assert labels["detected_entry_crossing_class"].iloc[0] == "seaward"
    labels.loc[0, "notes"] = "edited by a person"
    labels.to_csv(f, index=False)
    s = run_pilot(pilot_cfg)
    assert "edited by a person" in f.read_text()
    assert s["human_review"]["valid_reviewed_rows"] == 0
    assert s["human_review"]["reference_accuracy"]["status"] == "not_computed"
