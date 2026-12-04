"""Validated real-visit dataset gates (fabricated fixture; MID 999 MMSIs, fixture captures, fixture reviewer)."""

import pandas as pd
import pytest

from portpulse.datasets.validated_visits import DATASET_COLUMNS, build_for_config
from portpulse.pipeline import step_cohort, step_events, step_ingest, step_quality
from portpulse.reporting import event_review as erv
from tests.integration.real_fixture import _write_registry


def _run(cfg):
    for step in (step_ingest, step_quality, step_cohort, step_events):
        step(cfg)


def _labels(cfg, **override):
    """Human-review rows for the fixture visit, as a named (fixture) reviewer would enter them."""
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    v = visits[visits["classification_status"] == "verified_container"].iloc[0]
    rows = []
    for item in erv.ITEMS:
        r = dict.fromkeys(erv.COLUMNS, "")
        r.update(visit_id=v["visit_id"], item=item, decision="not_applicable" if item == "anchorage" else "accepted",
                 evidence_type="manual_ais_track_review", evidence_source="detail figure", reviewer_name="A. Reviewer",
                 review_date="2026-11-12")
        r.update(override.get(item, {}))
        rows.append(r)
    return pd.DataFrame(rows)


def test_unverified_vessels_never_enter_the_dataset(pilot_cfg):
    _run(pilot_cfg)                                        # no registry
    table, s = build_for_config(pilot_cfg, None)
    assert list(table.columns) == DATASET_COLUMNS
    assert (table["inclusion"] == "excluded").all() and set(table["exclusion_reason"]) == {"vessel_not_verified"}
    assert s["eligible_validated_visits"] == 0 and isinstance(s["elapsed_hours_distribution"], str)


def test_verified_but_unreviewed_visit_is_excluded(pilot_cfg):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    table, s = build_for_config(pilot_cfg, None)
    row = table[table["vessel_identifier"] == "IMO9074729"].iloc[0]
    assert row["inclusion"] == "excluded" and row["exclusion_reason"] == "not_human_reviewed"


def test_fully_reviewed_verified_visit_is_included_with_provenance(pilot_cfg):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    table, s = build_for_config(pilot_cfg, _labels(pilot_cfg))
    inc = table[table["inclusion"] == "included"]
    assert len(inc) == 1
    r = inc.iloc[0]
    assert r["verified_imo"] == 9074729 and r["historical_mmsi"] == "366999001"
    assert r["vessel_type"] == "Container Ship" and "E1 (IMO GISIS" in r["verification_provenance"]
    assert r["event_review_status"] == "manual_ais_review_accepted" and r["reviewers"] == "A. Reviewer"
    assert r["assigned_terminal"] == "bayonne" and r["pre_terminal_elapsed_hours"] > 0
    assert s["eligible_validated_visits"] == 1 and s["elapsed_hours_distribution"]["n"] == 1
    assert s["predictive_modelling"].startswith("not justified")


@pytest.mark.parametrize("override,reason", [
    ({"terminal_arrival": {"decision": "rejected", "disagreement_reason": "wrong_time"}}, "review_rejected:terminal_arrival"),
    ({"entry_is_seaward": {"decision": ""}}, "review_incomplete"),
    ({"harbor_entry": {"reviewer_name": "claude"}}, "review_incomplete"),        # invalid row is not counted
])
def test_rejected_incomplete_or_invalid_reviews_exclude(pilot_cfg, override, reason):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    table, _ = build_for_config(pilot_cfg, _labels(pilot_cfg, **override))
    row = table[table["vessel_identifier"] == "IMO9074729"].iloc[0]
    assert row["inclusion"] == "excluded" and row["exclusion_reason"] == reason


def _independent(cfg, arrival_offset_min, entry_offset_min=2, **arrival_kw):
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    v = visits[visits["classification_status"] == "verified_container"].iloc[0]
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    ref = {"evidence_type": "independent_operational_record", "evidence_source": "berth log (fixture)",
           "reference_uncertainty_minutes": "1", "reference_vessel_imo": "9074729", "same_event_confirmed": "yes",
           "reference_retrieved_date": "2026-11-10"}
    over = {"harbor_entry": {**ref, "reference_record_id": "E-1", "reference_event_type": "entry_line_crossing_record",
                             "reference_event_utc": (v["entry_utc"] + pd.Timedelta(minutes=entry_offset_min)).strftime(fmt)},
            "terminal_arrival": {**ref, "reference_record_id": "A-1", "reference_event_type": "all_fast",
                                 "reference_terminal_id": v["terminal_id"],
                                 "reference_event_utc": (v["terminal_arrival_utc"]
                                                         + pd.Timedelta(minutes=arrival_offset_min)).strftime(fmt),
                                 **arrival_kw}}
    labels = _labels(cfg, **over)
    for item in ("harbor_entry", "terminal_arrival"):
        m = labels["item"] == item
        labels.loc[m, "detected_terminal_id"] = v["terminal_id"]
        labels.loc[m, "vessel_identifier"] = v["vessel_identifier"]
        e = v["entry_utc"] if item == "harbor_entry" else v["terminal_arrival_utc"]
        lo = v["entry_earliest_utc"] if item == "harbor_entry" else v["terminal_arrival_earliest_utc"]
        hi = v["entry_latest_utc"] if item == "harbor_entry" else v["terminal_arrival_latest_utc"]
        labels.loc[m, ["detected_estimated_utc", "detected_earliest_utc", "detected_latest_utc"]] = [
            e.strftime(fmt), lo.strftime(fmt), hi.strftime(fmt)]
    return labels


def test_agreeing_independent_records_confirm_and_reference_times_are_kept(pilot_cfg):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    table, s = build_for_config(pilot_cfg, _independent(pilot_cfg, arrival_offset_min=10))
    r = table[table["vessel_identifier"] == "IMO9074729"].iloc[0]
    assert r["inclusion"] == "included" and r["event_review_status"] == "independent_record_confirmed"
    assert r["reference_arrival_type"] == "all_fast" and r["reference_arrival_minus_detected_min"] == pytest.approx(10)
    assert r["reference_record_ids"] == "E-1;A-1"
    assert s["independent_record_confirmed_visits"] == 1


@pytest.mark.parametrize("offset,kw,reason", [
    (240, {}, "independent_record_disagreement:terminal_arrival"),
    (0, {"reference_event_type": "pilot_disembarkation"}, "independent_record_incompatible_definition:terminal_arrival"),
    (0, {"same_event_confirmed": "no"}, "independent_record_not_same_event:terminal_arrival"),
    (0, {"reference_record_id": ""}, "review_incomplete"),
])
def test_unresolved_independent_records_exclude_the_visit(pilot_cfg, offset, kw, reason):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    table, s = build_for_config(pilot_cfg, _independent(pilot_cfg, arrival_offset_min=offset, **kw))
    r = table[table["vessel_identifier"] == "IMO9074729"].iloc[0]
    assert r["inclusion"] == "excluded" and r["exclusion_reason"] == reason
    if reason != "review_incomplete":
        assert {"visit_id": r["visit_id"], "exclusion_reason": reason} in s["unresolved_cases"]


def test_edited_detection_context_in_a_label_file_cannot_manufacture_agreement(pilot_cfg):
    _write_registry(pilot_cfg)
    _run(pilot_cfg)
    labels = _independent(pilot_cfg, arrival_offset_min=300)            # record 5 h after the real detection
    m = labels["item"] == "terminal_arrival"
    shifted = (pd.to_datetime(labels.loc[m, "reference_event_utc"].iloc[0])).strftime("%Y-%m-%dT%H:%M:%SZ")
    labels.loc[m, ["detected_estimated_utc", "detected_earliest_utc", "detected_latest_utc"]] = [shifted] * 3
    table, _ = build_for_config(pilot_cfg, labels)
    r = table[table["vessel_identifier"] == "IMO9074729"].iloc[0]
    assert r["exclusion_reason"] == "independent_record_disagreement:terminal_arrival"
