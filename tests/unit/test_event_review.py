"""Structured event review: no generated judgements; manual review is agreement only; an independent
record confirms an event only if it is the same, compatible event and agrees within tolerance.
Reviewer names and record ids are FIXTURES."""

import pandas as pd
import pytest

from portpulse.config import REPO_ROOT
from portpulse.reporting import event_review as erv

PACKET = REPO_ROOT / "reports/research/event_review/event_review_packet.csv"
TODAY = pd.Timestamp("2026-11-12", tz="UTC")
IMO = "9074729"
TOL = erv.INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES


@pytest.fixture
def packet():
    return pd.read_csv(PACKET, dtype=str).fillna("")


@pytest.fixture
def visit(packet):
    """First visit with a detected entry and arrival, re-labelled as a verified IMO for these tests."""
    ok = packet[(packet["item"] == "terminal_arrival") & (packet["detected_estimated_utc"] != "")]["visit_id"]
    entry_ok = packet[(packet["item"] == "harbor_entry") & (packet["detected_estimated_utc"] != "")]["visit_id"]
    vid = next(v for v in ok if v in set(entry_ok))
    p = packet[packet["visit_id"] == vid].copy().reset_index(drop=True)
    p["vessel_identifier"] = f"IMO{IMO}"
    return p


def _at(p, item, minutes, base="detected_estimated_utc"):
    t = pd.Timestamp(p.loc[p["item"] == item, base].iloc[0]) + pd.Timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def review(p, reviewer="A. Reviewer", independent=None, **override):
    """One row per item by one reviewer; `independent` = {item: {reference fields}}."""
    p = p.copy()
    for i, r in p.iterrows():
        item = r["item"]
        p.loc[i, ["decision", "evidence_type", "evidence_source", "reviewer_name", "review_date"]] = [
            "not_applicable" if item == "anchorage" else "accepted", "manual_ais_track_review", "detail figure",
            reviewer, "2026-11-12"]
        if independent and item in independent:
            ref = {"evidence_type": "independent_operational_record", "evidence_source": "terminal berth log (fixture)",
                   "reference_record_id": f"LOG-{item}", "reference_uncertainty_minutes": "1",
                   "reference_vessel_imo": IMO, "same_event_confirmed": "yes", "reference_retrieved_date": "2026-11-10",
                   "reference_terminal_id": r["detected_terminal_id"] if item != "harbor_entry" else "",
                   "reference_event_type": {"harbor_entry": "entry_line_crossing_record"}.get(item, "all_fast")}
            ref.update(independent[item])
            for k, v in ref.items():
                p.loc[i, k] = v
        for k, v in override.get(item, {}).items():
            p.loc[i, k] = v
    return p


def status(p):
    return erv.visit_review(p, p["visit_id"].iloc[0], p["vessel_identifier"].iloc[0])


# --- packet and basic validation --------------------------------------------------------------
def test_committed_packet_has_20_visits_six_items_and_no_judgements(packet):
    assert packet["visit_id"].nunique() == 20 and len(packet) == 120
    assert list(packet.columns) == erv.COLUMNS and set(packet["item"]) == set(erv.ITEMS)
    assert (packet[erv.HUMAN_COLUMNS] == "").all().all()
    assert erv.validate(packet, TODAY).empty
    s = erv.summarise(packet)
    assert s["rows_filled"] == 0 and s["valid_rows"] == 0
    assert s["independent_operational_record"]["timestamp_errors"].startswith("not computed")


@pytest.mark.parametrize("kw,expect", [
    ({"reviewer_name": "Claude"}, "named person"),
    ({"reviewer_name": ""}, "named person"),
    ({"review_date": "2030-01-01"}, "review_date"),
    ({"decision": "looks fine"}, "decision must be"),
    ({"evidence_type": "gut feeling"}, "evidence_type must be"),
    ({"evidence_source": ""}, "evidence_source required"),
    ({"decision": "rejected"}, "disagreement_reason"),
    ({"corrected_estimated_utc": "2024-06-12T18:10:00Z", "corrected_earliest_utc": "2024-06-12T18:20:00Z",
      "corrected_latest_utc": "2024-06-12T18:30:00Z"}, "earliest <= estimated <= latest"),
    ({"uncertainty_minutes": "-3"}, ">= 0"),
    ({"reference_event_utc": "2024-06-12T18:00:00Z"}, "belong only to independent"),
], ids=["ai-reviewer", "no-reviewer", "future-date", "bad-decision", "bad-evidence-type", "no-source",
        "reject-without-reason", "corrected-out-of-order", "negative-uncertainty", "manual-row-with-reference"])
def test_invalid_entries_are_flagged(visit, kw, expect):
    p = review(visit, harbor_entry=kw)
    problems = erv.validate(p, TODAY)
    assert problems["problem"].str.contains(expect).any()
    assert status(p)["status"] in ("review_incomplete", "not_human_reviewed")


def test_manual_review_counts_as_agreement_only(visit):
    p = review(visit)
    assert status(p)["status"] == "manual_ais_review_accepted"
    s = erv.summarise(p)
    assert s["manual_ais_track_review"]["by_item"]["terminal_arrival"] == {"accepted": 1}
    assert s["independent_operational_record"]["timestamp_errors"].startswith("not computed")


# --- independent confirmation -----------------------------------------------------------------
def test_agreeing_records_for_both_events_confirm_and_keep_the_reference_time(visit):
    p = review(visit, independent={"harbor_entry": {"reference_event_utc": _at(visit, "harbor_entry", 3)},
                                   "terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 12)}})
    r = status(p)
    assert r["status"] == "independent_record_confirmed"
    assert r["reference"]["terminal_arrival"]["reference_event_utc"] == _at(visit, "terminal_arrival", 12)
    assert r["reference"]["terminal_arrival"]["reference_minus_detected_minutes"] == pytest.approx(12)
    errs = erv.summarise(p)["independent_operational_record"]["timestamp_errors"]
    assert errs["terminal_arrival"]["median_abs_error_min"] == pytest.approx(12)


def test_one_independent_event_is_not_full_confirmation(visit):
    p = review(visit, independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 5)}})
    assert status(p)["status"] == "manual_ais_review_accepted"


@pytest.mark.parametrize("minutes", [180, -240, 600])
def test_large_timestamp_disagreement_is_unresolved_even_if_reviewer_accepted(visit, minutes):
    p = review(visit, independent={"harbor_entry": {"reference_event_utc": _at(visit, "harbor_entry", 2)},
                                   "terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", minutes)}})
    r = status(p)
    assert r["status"] == "independent_record_disagreement:terminal_arrival"
    assert r["reference"]["terminal_arrival"]["reference_minus_detected_minutes"] == pytest.approx(minutes)
    s = erv.summarise(p)["independent_operational_record"]
    assert s["agreement_status_counts"]["independent_record_disagreement"] == 1
    assert s["timestamp_errors"]["terminal_arrival"]["max_abs_error_min"] == pytest.approx(abs(minutes))


def test_tolerance_is_applied_outside_the_detected_interval_plus_record_resolution(visit):
    just_inside = _at(visit, "terminal_arrival", TOL - 0.5, base="detected_latest_utc")
    just_outside = _at(visit, "terminal_arrival", TOL + 2, base="detected_latest_utc")
    ok = review(visit, independent={"terminal_arrival": {"reference_event_utc": just_inside,
                                                         "reference_uncertainty_minutes": "0"}})
    bad = review(visit, independent={"terminal_arrival": {"reference_event_utc": just_outside,
                                                          "reference_uncertainty_minutes": "0"}})
    widened = review(visit, independent={"terminal_arrival": {"reference_event_utc": just_outside,
                                                              "reference_uncertainty_minutes": "5"}})
    assert status(ok)["status"] == "manual_ais_review_accepted"
    assert status(bad)["status"].startswith("independent_record_disagreement")
    assert status(widened)["status"] == "manual_ais_review_accepted"


@pytest.mark.parametrize("item,etype", [("harbor_entry", "pilot_boarding"), ("harbor_entry", "sea_buoy_passage"),
                                        ("terminal_arrival", "eta"), ("terminal_arrival", "pilot_disembarkation"),
                                        ("terminal_arrival", "scheduled_arrival"), ("terminal_arrival", "anchorage_arrival")])
def test_incompatible_event_definitions_never_confirm(visit, item, etype):
    p = review(visit, independent={item: {"reference_event_utc": _at(visit, item, 0), "reference_event_type": etype}})
    assert status(p)["status"] == f"independent_record_incompatible_definition:{item}"


@pytest.mark.parametrize("ref,expect", [
    ({"same_event_confirmed": "no"}, "independent_record_not_same_event"),
    ({"reference_vessel_imo": "9074731"}, "independent_record_vessel_mismatch"),
    ({"reference_terminal_id": "red_hook_x"}, "independent_record_terminal_mismatch"),
])
def test_record_of_a_different_event_vessel_or_terminal_never_confirms(visit, ref, expect):
    p = review(visit, independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 0), **ref}})
    assert status(p)["status"] == f"{expect}:terminal_arrival"


@pytest.mark.parametrize("missing", ["reference_record_id", "reference_event_type", "reference_event_utc",
                                     "reference_uncertainty_minutes", "reference_vessel_imo", "reference_terminal_id",
                                     "same_event_confirmed", "reference_retrieved_date"])
def test_incomplete_reference_evidence_is_invalid_and_does_not_confirm(visit, missing):
    p = review(visit, independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 0),
                                                        missing: ""}})
    problems = erv.validate(p, TODAY)
    assert len(problems) >= 1
    assert status(p)["status"] == "review_incomplete"          # the invalid row is not counted


def test_reference_imo_with_bad_check_digit_is_incomplete(visit):
    p = review(visit, independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 0),
                                                        "reference_vessel_imo": "9074728"}})
    assert erv.validate(p, TODAY)["problem"].str.contains("reference_vessel_imo").any()


# --- conflicting reviewers ----------------------------------------------------------------------
def test_reviewers_who_disagree_on_a_decision_are_a_conflict(visit):
    a = review(visit, reviewer="A. Reviewer")
    b = review(visit, reviewer="B. Reviewer", terminal_arrival={"decision": "rejected", "disagreement_reason": "wrong_time"})
    assert status(pd.concat([a, b], ignore_index=True))["status"] == "review_conflict:terminal_arrival"


def test_reviewers_citing_reference_times_beyond_tolerance_are_a_conflict(visit):
    a = review(visit, "A. Reviewer", independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", 0)}})
    b = review(visit, "B. Reviewer", independent={"terminal_arrival": {"reference_event_utc": _at(visit, "terminal_arrival", TOL + 25)}})
    assert status(pd.concat([a, b], ignore_index=True))["status"] == "review_conflict:terminal_arrival"


def test_two_reviewers_who_agree_are_accepted_and_duplicates_are_not(visit):
    a, b = review(visit, "A. Reviewer"), review(visit, "B. Reviewer")
    r = status(pd.concat([a, b], ignore_index=True))
    assert r["status"] == "manual_ais_review_accepted" and r["reviewers"] == ["A. Reviewer", "B. Reviewer"]
    dup = pd.concat([a, a], ignore_index=True)
    assert status(dup)["status"].startswith("review_conflict")


def test_rejected_terminal_needs_the_observed_terminal(visit):
    p = review(visit, terminal_assignment={"decision": "rejected", "disagreement_reason": "wrong_terminal"})
    assert erv.validate(p, TODAY)["problem"].str.contains("terminal_identity").any()


def test_old_label_files_without_reference_columns_still_validate(visit):
    p = review(visit).drop(columns=erv.REFERENCE_COLUMNS)
    assert erv.validate(p, TODAY).empty and status(p)["status"] == "manual_ais_review_accepted"


def test_event_review_check_cli_exit_status(tmp_path, packet, visit):
    from portpulse.cli import main
    f = tmp_path / "labels.csv"
    packet.to_csv(f, index=False)
    main(["event-review-check", "--labels", str(f)])
    review(visit, reviewer="bot").to_csv(f, index=False)
    with pytest.raises(SystemExit):
        main(["event-review-check", "--labels", str(f)])
