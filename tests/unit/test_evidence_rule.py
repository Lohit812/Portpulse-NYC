"""The vessel evidence rule: only fully documented, independent, consistent, temporally valid
evidence can produce verified_container. All identities and captures here are FIXTURES."""

import hashlib

import pandas as pd
import pytest

from portpulse.vessels.registry import classify_vessels
from portpulse.vessels.verification import apply_evidence_rule, check_manual_registry

IMO, MMSI = 9074729, 366999001          # 9074729 has a valid check digit; MID 366 is a ship-station MID
TODAY = pd.Timestamp("2026-11-12", tz="UTC")
SPAN = {MMSI: (pd.Timestamp("2024-06-11", tz="UTC"), pd.Timestamp("2024-06-13 23:59", tz="UTC"))}


@pytest.fixture
def world(tmp_path):
    d = tmp_path / "evidence"
    d.mkdir()
    for name, body in (("type.pdf", b"fixture capture: GISIS type page"), ("link.pdf", b"fixture capture: MARS page")):
        (d / name).write_bytes(body)
    sha = {n: hashlib.sha256((d / n).read_bytes()).hexdigest() for n in ("type.pdf", "link.pdf")}
    evidence = pd.DataFrame([
        {"evidence_id": "E1", "evidence_kind": "vessel_type", "source_name": "IMO GISIS",
         "source_record": "https://gisis.imo.org/Public/SHIPS/ShipDetails.aspx?IMO=9074729", "retrieved_date": "2026-11-01",
         "imo": str(IMO), "mmsi": "", "observed_value": "Container Ship", "valid_from_utc": "", "valid_to_utc": "",
         "reviewer": "A. Researcher", "capture_file": "type.pdf", "capture_sha256": sha["type.pdf"], "notes": ""},
        {"evidence_id": "E2", "evidence_kind": "identifier_link", "source_name": "ITU MARS",
         "source_record": "https://www.itu.int/mmsapp/ShipStation/list", "retrieved_date": "2026-11-01",
         "imo": str(IMO), "mmsi": str(MMSI), "observed_value": f"MMSI={MMSI};IMO={IMO}",
         "valid_from_utc": "2020-01-01", "valid_to_utc": "2026-11-01", "reviewer": "A. Researcher",
         "capture_file": "link.pdf", "capture_sha256": sha["link.pdf"], "notes": ""},
    ])
    reg = pd.DataFrame([{
        "imo": IMO, "mmsi": MMSI, "vessel_name": "FIXTURE", "vessel_category": "container", "length_overall_m": 300.0,
        "beam_m": 40.0, "capacity_teu": None, "draft_m": None, "classification_source": "IMO GISIS|ITU MARS",
        "matching_method": "imo_exact", "verification_date": "2026-11-02", "source_confidence": "high",
        "valid_from_utc": pd.Timestamp("2020-01-01", tz="UTC"), "valid_to_utc": pd.Timestamp("2026-11-01", tz="UTC"),
        "type_evidence_id": "E1", "link_evidence_id": "E2", "reviewer": "A. Researcher", "notes": ""}])
    return reg, evidence, d


def status(reg, evidence, d, span=SPAN):
    problems = check_manual_registry(reg, evidence, span, d, TODAY)
    return classify_vessels(apply_evidence_rule(reg, problems)).iloc[0]["classification_status"], problems


def test_positive_control_fully_documented_evidence_is_verified(world):
    st, problems = status(*world)
    assert problems.empty and st == "verified_container"


# --- fabricated --------------------------------------------------------------------------
@pytest.mark.parametrize("edit", [
    lambda r, e, d: e.loc.__setitem__((0, "source_name"), "My notes"),
    lambda r, e, d: e.loc.__setitem__((0, "source_record"), "checked it, definitely a box ship"),
    lambda r, e, d: e.loc.__setitem__((0, "source_record"), "https://gisis.imo.org.evil.example/x"),
    lambda r, e, d: e.loc.__setitem__((1, "source_record"), "https://www.marinetraffic.com/x"),
    lambda r, e, d: e.loc.__setitem__((0, "capture_file"), "missing.pdf"),
    lambda r, e, d: e.loc.__setitem__((0, "capture_sha256"), "0" * 64),
    lambda r, e, d: (d / "type.pdf").write_bytes(b"edited after hashing"),
    lambda r, e, d: e.loc.__setitem__((0, "capture_sha256"), ""),
    lambda r, e, d: r.loc.__setitem__((0, "type_evidence_id"), "E-does-not-exist"),
    lambda r, e, d: e.loc.__setitem__((1, "reviewer"), "Claude"),
    lambda r, e, d: r.loc.__setitem__((0, "reviewer"), "automated pipeline"),
    lambda r, e, d: r.loc.__setitem__((0, "reviewer"), ""),
], ids=["unaccepted-source", "free-text-record", "lookalike-domain", "wrong-domain-for-source", "capture-missing",
        "hash-mismatch", "capture-altered", "no-hash", "unknown-evidence-id", "ai-reviewer", "automated-reviewer",
        "no-reviewer"])
def test_fabricated_evidence_cannot_verify(world, edit):
    reg, ev, d = world
    edit(reg, ev, d)
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and not problems.empty


# --- incomplete --------------------------------------------------------------------------
@pytest.mark.parametrize("col", ["type_evidence_id", "link_evidence_id", "verification_date", "valid_from_utc"])
def test_incomplete_registry_row_cannot_verify(world, col):
    reg, ev, d = world
    reg.loc[0, col] = None
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and not problems.empty


def test_source_name_alone_without_ledger_is_not_evidence(world):
    reg, _, d = world
    st, problems = status(reg, None, d)
    assert st != "verified_container" and problems["problem"].str.contains("not found").any()


def test_one_source_for_both_type_and_link_is_not_independent(world):
    reg, ev, d = world
    ev.loc[1, ["source_name", "source_record"]] = ["IMO GISIS", "https://gisis.imo.org/Public/SHIPS/x"]
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and problems["problem"].str.contains("same source").any()


# --- conflicting -------------------------------------------------------------------------
@pytest.mark.parametrize("edit,expect", [
    (lambda e: e.loc.__setitem__((0, "observed_value"), "Bulk Carrier"), "not a container-ship type"),
    (lambda e: e.loc.__setitem__((0, "imo"), "9074731"), "type evidence is for IMO"),
    (lambda e: e.loc.__setitem__((1, "observed_value"), f"MMSI=366999002;IMO={IMO}"), "link evidence shows"),
    (lambda e: e.loc.__setitem__((1, "observed_value"), f"MMSI={MMSI};IMO=9074731"), "link evidence shows"),
    (lambda e: e.loc.__setitem__((1, "evidence_kind"), "vessel_type"), "evidence_kind"),
])
def test_inconsistent_evidence_cannot_verify(world, edit, expect):
    reg, ev, d = world
    edit(ev)
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and problems["problem"].str.contains(expect).any()


@pytest.mark.parametrize("extra", [
    {"evidence_id": "E3", "evidence_kind": "vessel_type", "imo": str(IMO), "observed_value": "Vehicles Carrier"},
    {"evidence_id": "E3", "evidence_kind": "identifier_link", "observed_value": f"MMSI={MMSI};IMO=9074731"},
    {"evidence_id": "E3", "evidence_kind": "identifier_link", "observed_value": f"MMSI=366999002;IMO={IMO}"},
], ids=["second-type-disagrees", "mmsi-linked-to-other-imo", "imo-linked-to-other-mmsi"])
def test_conflicting_ledger_entries_make_the_vessel_ambiguous(world, extra):
    reg, ev, d = world
    ev = pd.concat([ev, pd.DataFrame([extra])], ignore_index=True)
    st, problems = status(reg, ev, d)
    assert st == "ambiguous" and problems["problem"].str.startswith("conflict").any()


def test_duplicate_evidence_ids_are_refused(world):
    reg, ev, d = world
    ev = pd.concat([ev, ev.iloc[[0]]], ignore_index=True)
    st, _ = status(reg, ev, d)
    assert st != "verified_container"


# --- temporally invalid ------------------------------------------------------------------
def test_registry_validity_not_covering_the_ais_observations(world):
    reg, ev, d = world
    reg.loc[0, "valid_to_utc"] = pd.Timestamp("2024-06-12", tz="UTC")
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and problems["problem"].str.contains("registry validity does not cover").any()


@pytest.mark.parametrize("edit,expect", [
    (lambda r, e: e.loc.__setitem__((1, "valid_to_utc"), "2024-06-12"), "link validity does not cover"),
    (lambda r, e: e.loc.__setitem__((1, "valid_from_utc"), "2024-06-12T12:00"), "link validity does not cover"),
    (lambda r, e: e.loc.__setitem__((1, "valid_to_utc"), ""), "link validity period missing"),
    (lambda r, e: e.loc.__setitem__((1, ["valid_from_utc", "valid_to_utc"]), ["2025-01-01", "2024-01-01"]), "invalid"),
    (lambda r, e: e.loc.__setitem__((0, "retrieved_date"), "2027-01-01"), "in the future"),
    (lambda r, e: e.loc.__setitem__((0, "retrieved_date"), "last week"), "retrieved_date"),
    (lambda r, e: r.loc.__setitem__((0, "verification_date"), "2030-01-01"), "in the future"),
    (lambda r, e: r.loc.__setitem__((0, "verification_date"), "soon"), "verification_date"),
    (lambda r, e: r.loc.__setitem__((0, ["valid_from_utc", "valid_to_utc"]),
                                    [pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2020-01-01", tz="UTC")]),
     "registry validity period"),
])
def test_temporally_invalid_evidence_cannot_verify(world, edit, expect):
    reg, ev, d = world
    edit(reg, ev)
    st, problems = status(reg, ev, d)
    assert st != "verified_container" and problems["problem"].str.contains(expect).any()


# --- identifiers -------------------------------------------------------------------------
@pytest.mark.parametrize("col,value,expect", [("imo", 9074728, "check digit"), ("imo", 123, "check digit"),
                                              ("mmsi", 999000001, "ship-station MMSI"), ("mmsi", 36699900, "ship-station MMSI")])
def test_invalid_identifiers_cannot_verify(world, col, value, expect):
    reg, ev, d = world
    reg.loc[0, col] = value
    st, problems = status(reg, ev, d, span=None)
    assert st != "verified_container" and problems["problem"].str.contains(expect).any()


def test_non_container_or_medium_claims_are_not_checked_and_never_verified(world):
    reg, ev, d = world
    reg.loc[0, "source_confidence"] = "medium"
    st, problems = status(reg, None, d)
    assert problems.empty and st == "probable_container"


def test_worklist_fills_observation_span_when_static_mmsi_is_text():
    from portpulse.vessels.verification import build_worklist
    static = pd.DataFrame({"mmsi": ["366999001"], "imo": ["IMO9074729"], "vesseltype": ["71"], "length": ["300"],
                           "n_records": [5]})
    t = pd.Series([pd.Timestamp("2024-06-11T00:00Z")], index=pd.Index([366999001]))
    w = build_worklist(static, t, t + pd.Timedelta(hours=3))
    assert w["first_seen_utc"].iloc[0] == t.iloc[0]
    assert w["last_seen_utc"].iloc[0] == t.iloc[0] + pd.Timedelta(hours=3)


# --- historical MMSI changes (successive vs overlapping assignments) ---------------------------
OLD_MMSI = 366999002


def _old_link(d, **kw):
    """A fully evidenced ledger link: the same IMO used OLD_MMSI from 2012 to 2019."""
    (d / "old_link.pdf").write_bytes(b"fixture capture: earlier MMSI assignment")
    row = {"evidence_id": "E3", "evidence_kind": "identifier_link", "source_name": "Equasis",
           "source_record": "https://www.equasis.org/EquasisWeb/restricted/ShipHistory?P_IMO=9074729",
           "retrieved_date": "2026-11-01", "imo": str(IMO), "mmsi": str(OLD_MMSI),
           "observed_value": f"MMSI={OLD_MMSI};IMO={IMO}", "valid_from_utc": "2012-01-01", "valid_to_utc": "2019-12-31",
           "reviewer": "B. Reviewer", "capture_file": "old_link.pdf",
           "capture_sha256": hashlib.sha256(b"fixture capture: earlier MMSI assignment").hexdigest(), "notes": ""}
    row.update(kw)
    return row


def test_successive_non_overlapping_mmsi_assignment_is_accepted(world):
    reg, ev, d = world
    ev = pd.concat([ev, pd.DataFrame([_old_link(d)])], ignore_index=True)
    st, problems = status(reg, ev, d)
    assert problems.empty and st == "verified_container"


def test_both_successive_mmsis_can_be_verified_and_resolved(world):
    from portpulse.vessels.registry import resolve_identity
    reg, ev, d = world
    ev = pd.concat([ev, pd.DataFrame([_old_link(d)])], ignore_index=True)
    old = reg.iloc[0].copy()
    old["mmsi"], old["link_evidence_id"] = OLD_MMSI, "E3"
    old["valid_from_utc"], old["valid_to_utc"] = pd.Timestamp("2012-01-01", tz="UTC"), pd.Timestamp("2019-12-31", tz="UTC")
    reg2 = pd.concat([reg, old.to_frame().T], ignore_index=True)
    spans = {**SPAN, OLD_MMSI: (pd.Timestamp("2018-03-01", tz="UTC"), pd.Timestamp("2018-03-02", tz="UTC"))}
    problems = check_manual_registry(reg2, ev, spans, d, TODAY)
    checked = apply_evidence_rule(reg2, problems)
    vessels = classify_vessels(checked)
    assert problems.empty and vessels["classification_status"].tolist() == ["verified_container"]
    ais = pd.DataFrame({"mmsi": [MMSI, OLD_MMSI], "imo": pd.array([pd.NA, pd.NA], dtype="Int64"),
                        "timestamp_utc": [pd.Timestamp("2024-06-12", tz="UTC"), pd.Timestamp("2018-03-01 12:00", tz="UTC")]})
    out = resolve_identity(ais, checked, vessels)
    assert out["vessel_identifier"].tolist() == [f"IMO{IMO}", f"IMO{IMO}"]
    assert out["classification_status"].eq("verified_container").all()


@pytest.mark.parametrize("kw,expect", [
    ({"valid_from_utc": "2019-01-01", "valid_to_utc": "2026-11-01"}, "overlapping period"),
    ({"valid_from_utc": "", "valid_to_utc": "2019-12-31"}, "dates missing"),
    ({"valid_to_utc": ""}, "dates missing"),
    ({"valid_from_utc": "2020-05-01", "valid_to_utc": "2019-01-01"}, "dates missing or invalid"),
    ({"observed_value": f"MMSI=123456789;IMO={IMO}"}, "invalid identifier"),          # MID 123 is not a ship station
    ({"observed_value": f"MMSI={MMSI};IMO=9074728"}, "invalid identifier"),            # bad IMO check digit
    ({"capture_sha256": "0" * 64}, "not supported by valid evidence"),
    ({"source_record": "seen on a tracking site"}, "not supported by valid evidence"),
    ({"reviewer": "auto"}, "not supported by valid evidence"),
], ids=["overlapping", "missing-from", "missing-to", "reversed", "invalid-mmsi", "invalid-imo",
        "capture-mismatch", "free-text-source", "automated-reviewer"])
def test_competing_assignment_fails_closed(world, kw, expect):
    reg, ev, d = world
    ev = pd.concat([ev, pd.DataFrame([_old_link(d, **kw)])], ignore_index=True)
    st, problems = status(reg, ev, d)
    assert st == "ambiguous"
    assert problems["problem"].str.startswith("conflict").any() and problems["problem"].str.contains(expect).any()


def test_same_mmsi_reassigned_to_another_ship_after_our_period_is_accepted(world):
    reg, ev, d = world
    other = _old_link(d, observed_value=f"MMSI={MMSI};IMO=9074731", imo="9074731", mmsi=str(MMSI),
                      valid_from_utc="2026-11-01", valid_to_utc="2030-01-01")
    ev = pd.concat([ev, pd.DataFrame([other])], ignore_index=True)       # 9074731: valid check digit
    st, problems = status(reg, ev, d)
    assert problems.empty and st == "verified_container"


def test_registry_rows_with_two_mmsis_at_once_are_ambiguous(world):
    reg, ev, d = world
    twin = reg.iloc[0].copy()
    twin["mmsi"] = OLD_MMSI                      # same IMO, same period, different MMSI
    vessels = classify_vessels(pd.concat([reg, twin.to_frame().T], ignore_index=True))
    assert vessels["classification_status"].tolist() == ["ambiguous"]
    assert "imo_two_mmsi_overlapping_validity" in vessels["classification_basis"].iloc[0]
