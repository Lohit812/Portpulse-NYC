import pandas as pd
import pytest

from portpulse.reporting import human_review as hr

DETECTED = {"visit_id": "V1", "vessel_identifier": "MMSI366999001", "detected_entry_utc": "2024-06-12 08:00:00+00:00",
            "detected_terminal_arrival_utc": "2024-06-12 10:30:00+00:00"}
GOOD = {"reviewer_name": "A. Researcher", "reviewer_affiliation": "Univ", "review_date": "2026-11-20",
        "review_minutes": "12", "entry_judgement": "correct", "arrival_judgement": "incorrect",
        "arrival_corrected_utc": "2024-06-12T10:20:00Z", "arrival_corrected_earliest_utc": "2024-06-12T10:18:00Z",
        "arrival_corrected_latest_utc": "2024-06-12T10:22:00Z", "terminal_judgement": "correct",
        "terminal_observed_name": "Example terminal", "berth_identifier": "B1", "terminal_evidence_type": "noaa_enc_berth",
        "terminal_evidence_reference": "https://charts.noaa.gov/x", "reference_type": "visual_track_only",
        "overall_confidence": "medium"}


def row(**kw):
    r = {**dict.fromkeys(hr.HUMAN_REVIEW_COLUMNS, ""), **DETECTED, **GOOD}
    r.update(kw)
    return pd.DataFrame([r], columns=hr.HUMAN_REVIEW_COLUMNS)


def test_template_fills_context_only():
    sample = pd.DataFrame([{"visit_id": "V1", "vessel_identifier": "MMSI1", "terminal_id": "bayonne", "exclusion_reason": ""}])
    events = pd.DataFrame([{"visit_id": "V1", "event_type": "harbor_entry", "estimated_timestamp_utc": "t0",
                            "earliest_plausible_timestamp_utc": "a", "latest_plausible_timestamp_utc": "b",
                            "crossing_class": "seaward"}])
    t = hr.build_template(sample, events, {"MMSI1": "NAME"}, "figures")
    assert t.loc[0, "detected_entry_crossing_class"] == "seaward" and t.loc[0, "ais_declared_name"] == "NAME"
    assert (t[hr.JUDGEMENT_COLUMNS] == "").all().all()


def test_a_complete_human_row_validates_and_is_counted_as_agreement_not_accuracy():
    labels = row()
    assert hr.validate_labels(labels).empty
    s = hr.summarise(labels)
    assert s["valid_reviewed_rows"] == 1 and "not accuracy" in s["note"]
    acc = hr.reference_accuracy(labels)
    assert acc["status"] == "not_computed" and acc["independent_reference_rows"] == 0


@pytest.mark.parametrize("kw,expect", [
    ({"reviewer_name": "Claude"}, "not a named human"),
    ({"reviewer_name": "auto-labeller script"}, "not a named human"),
    ({"reviewer_name": "", "entry_judgement": "correct"}, "reviewer_name is empty"),
    ({"review_date": "yesterday"}, "review_date"),
    ({"entry_judgement": "looks fine"}, "entry_judgement"),
    ({"arrival_corrected_latest_utc": ""}, "uncertainty"),
    ({"arrival_corrected_earliest_utc": "2024-06-12T10:21:00Z"}, "outside its own"),
    ({"arrival_corrected_utc": "10:20"}, "outside its own|ISO 8601"),
    ({"terminal_evidence_type": "gut feeling"}, "controlled list"),
    ({"terminal_evidence_reference": "I know this port"}, "URL, DOI"),
    ({"reference_type": "terminal_record", "reference_source": ""}, "independent reference needs"),
    ({"overall_confidence": "very"}, "overall_confidence"),
])
def test_invalid_rows_are_reported(kw, expect):
    problems = hr.validate_labels(row(**kw))
    assert problems["problem"].str.contains(expect).any()
    assert hr.summarise(row(**kw))["valid_reviewed_rows"] == 0


def test_accuracy_is_computed_only_against_independent_references():
    labels = row(reference_type="terminal_record", reference_source="doc:terminal-gate-log-2024-06-12",
                 reference_retrieved_date="2026-11-20", reference_arrival_utc="2024-06-12T10:20:00Z")
    acc = hr.reference_accuracy(labels)
    assert acc["status"] == "computed_on_independent_references"
    assert acc["arrival"] == {"n": 1, "median_abs_error_min": 10.0, "max_abs_error_min": 10.0}
    assert acc["entry"] == {"n": 0}


def test_unreviewed_template_produces_no_problems_and_no_numbers():
    blank = pd.DataFrame([{**dict.fromkeys(hr.HUMAN_REVIEW_COLUMNS, ""), **DETECTED}])
    assert hr.validate_labels(blank).empty
    assert hr.summarise(blank)["valid_reviewed_rows"] == 0
    assert hr.reference_accuracy(blank)["status"] == "not_computed"


def test_review_check_cli_is_read_only_and_flags_bad_rows(tmp_path):
    from portpulse.cli import main
    from portpulse.config import REPO_ROOT
    src = REPO_ROOT / "reports/research/pilot_r4/review/human_review_labels.csv"
    f = tmp_path / "labels.csv"
    f.write_bytes(src.read_bytes())
    main(["review-check", "--labels", str(f)])                     # blank template: no problems
    assert f.read_bytes() == src.read_bytes()
    labels = pd.read_csv(f, dtype=str)
    labels.loc[0, "reviewer_name"] = "claude"                       # automated reviewer, no judgements
    labels.to_csv(f, index=False)
    with pytest.raises(SystemExit):
        main(["review-check", "--labels", str(f)])
