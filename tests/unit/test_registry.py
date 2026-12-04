import pandas as pd

from portpulse.vessels.registry import (
    classify_vessels,
    cohort_flow,
    registry_conflicts,
    resolve_identity,
)


def reg_row(imo, mmsi, cat, conf="high", match="imo_exact", src="A", frm="2000-01-01", to="2099-01-01"):
    return {"imo": imo, "mmsi": mmsi, "vessel_name": f"V{imo}", "vessel_category": cat,
            "length_overall_m": 300.0, "beam_m": 40.0, "capacity_teu": 8000.0, "draft_m": None,
            "classification_source": src, "matching_method": match, "verification_date": "2031-01-02",
            "source_confidence": conf, "valid_from_utc": pd.Timestamp(frm, tz="UTC"),
            "valid_to_utc": pd.Timestamp(to, tz="UTC"), "imo_checksum_ok": True}


REG = pd.DataFrame([
    reg_row(9900011, 1, "container", to="2031-03-01"),
    reg_row(9900011, 9, "container", frm="2031-03-01"),          # same ship, new MMSI
    reg_row(9900023, 2, "container", conf="medium", match="mmsi_name"),
    reg_row(9900035, 3, "container"), reg_row(9900035, 3, "general_cargo", src="B"),
    reg_row(9900047, 4, "tanker"),
    reg_row(9900059, 5, "cargo_unspecified"),
]).astype({"imo": "Int64", "mmsi": "Int64"})


def test_classification_rules():
    status = classify_vessels(REG).set_index("imo")["classification_status"].to_dict()
    assert status == {9900011: "verified_container", 9900023: "probable_container", 9900035: "ambiguous",
                      9900047: "verified_non_container", 9900059: "ambiguous"}
    assert set(registry_conflicts(REG)["conflict"]) == {"category_disagreement"}


def test_identity_follows_mmsi_validity_and_unknowns_stay_unknown():
    ais = pd.DataFrame({
        "mmsi": [1, 9, 1, 77],
        "timestamp_utc": pd.to_datetime(["2031-02-01", "2031-04-01", "2031-04-01", "2031-02-01"], utc=True),
        "imo": pd.array([9900011, None, None, None], dtype="Int64"),
        "excluded": False, "qf_identifier_inconsistent": False,
    })
    out = resolve_identity(ais, REG, classify_vessels(REG))
    assert out["vessel_identifier"].tolist() == ["IMO9900011", "IMO9900011", "MMSI1", "MMSI77"]
    # MMSI 1 after its validity ended and an MMSI absent from the registry are never promoted.
    assert out["classification_status"].tolist() == ["verified_container", "verified_container", "unknown", "unknown"]
    flow = cohort_flow(out, ["verified_container"], ["probable_container"]).set_index("stage")
    assert flow.loc["5_primary_cohort", "observations"] == 2
    assert flow.loc["4_status_unknown", "vessels"] == 2


def test_evidence_rule_treats_blank_csv_cells_as_missing(tmp_path):
    from portpulse.vessels.verification import REGISTRY_TEMPLATE, check_manual_registry
    row = dict.fromkeys(REGISTRY_TEMPLATE, "")
    row.update(imo=9074729, mmsi=366999001, vessel_category="container", source_confidence="high",
               matching_method="imo_exact", classification_source="IMO GISIS", verification_date="2026-11-12",
               reviewer="A. Researcher", valid_from_utc="2020-01-01", valid_to_utc="2026-01-01", type_evidence_id="E1")
    path = tmp_path / "r.csv"
    pd.DataFrame([row]).to_csv(path, index=False)
    problems = check_manual_registry(pd.read_csv(path))            # blank cells come back as NaN
    assert "link_evidence_id missing" in problems["problem"].tolist()
