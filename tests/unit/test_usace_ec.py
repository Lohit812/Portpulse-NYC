"""USACE E&C adapter. Fixtures are FABRICATED rows laid out like the real 2023 release
(sheets "2023 Inbound"/"2023 Outbound", TYPEDOC, ECDATE mmydd, PORT 398); no real vessel is used."""

import pandas as pd
import pytest

from portpulse.proxy import usace_ec as ec

ARR = pd.Timestamp("2023-06-12T10:00Z")
DEP = pd.Timestamp("2023-06-13T20:00Z")


def _fixture(tmp_path, rows, name="entrances_fixture.csv"):
    p = tmp_path / name
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


BASE = {"TYPEDOC": "0", "ECDATE": "06312", "PORT": "398",
        "PORT_NAME": "Port Authority of New York and New Jersey, NY & NJ", "VESSNAME": "FIXTURE BOX",
        "RIG": "1", "ICST": "310", "IMO": "9074729", "FLAG": "LR"}


def _load(tmp_path, rows, kind="entrance", year=2023):
    return ec.load(_fixture(tmp_path, rows), kind, year=year)


def test_schema_is_inspected_and_unmappable_files_are_refused(tmp_path):
    with pytest.raises(ec.SchemaError):
        _load(tmp_path, [{"WHEN": "06312", "WHERE": "398", "SHIP": "X"}])
    with pytest.raises(ec.SchemaError):                       # two candidate IMO columns: ambiguous
        _load(tmp_path, [{**BASE, "IMO_NUMBER": "9074731"}])
    df, prov = _load(tmp_path, [BASE])
    t = prov["tables"]["entrances_fixture.csv"]
    assert t["mapping"]["icst"] == "ICST" and len(prov["sha256"]) == 64
    assert df["date"].iloc[0] == pd.Timestamp("2023-06-12T00:00Z")


def test_mmydd_needs_the_year_and_the_year_digit_must_agree(tmp_path):
    with pytest.raises(ec.SchemaError, match="year"):
        _load(tmp_path, [BASE], year=None)
    with pytest.raises(ec.SchemaError, match="disagrees"):
        _load(tmp_path, [BASE], year=2024)
    with pytest.raises(ec.SchemaError, match="mixes"):
        _load(tmp_path, [BASE, {**BASE, "ECDATE": "2023-06-12"}])
    df, _ = _load(tmp_path, [BASE, {**BASE, "ECDATE": "12331"}])
    assert list(df["date"].dt.strftime("%Y-%m-%d")) == ["2023-06-12", "2023-12-31"]


def test_workbook_sheets_take_their_kind_from_typedoc(tmp_path):
    p = tmp_path / "ec.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame([BASE]).to_excel(w, sheet_name="2023 Inbound", index=False)
        pd.DataFrame([{**BASE, "TYPEDOC": "1", "ECDATE": "06314"}]).to_excel(w, sheet_name="2023 Outbound", index=False)
        pd.DataFrame({"FIELD NAME": ["Typedoc"], "DESCRIPTION": ["Type Document"]}).to_excel(w, sheet_name="Definition", index=False)
    df, prov = ec.load(p, year=2023)
    assert sorted(prov["tables"]) == ["2023 Inbound", "2023 Outbound"]
    assert list(df["kind"]) == ["entrance", "clearance"] and df["source_file"].iloc[1] == "ec.xlsx[2023 Outbound]"
    bad = tmp_path / "bad.xlsx"
    pd.DataFrame([BASE, {**BASE, "TYPEDOC": "1"}]).to_excel(bad, sheet_name="mixed", index=False)
    with pytest.raises(ec.SchemaError, match="TYPEDOC"):
        ec.load(bad, year=2023)


def test_icst_310_with_imo_port_and_date_is_government_supported_container(tmp_path):
    df, _ = _load(tmp_path, [BASE])
    m = ec.match_visit(9074729, ARR, DEP, df, ec.nynj(df))
    assert m["status"] == "matched_imo_port_date" and m["tier"] == "government_supported_container"
    assert m["matched_rows"] == "entrances_fixture.csv#0"


@pytest.mark.parametrize("icst,tier", [(338, "government_supported_roro_container"),
                                       (321, "government_supported_non_container")])
def test_roro_container_and_other_codes_are_separate_tiers(tmp_path, icst, tier):
    df, _ = _load(tmp_path, [{**BASE, "ICST": str(icst)}])
    assert ec.match_visit(9074729, ARR, DEP, df, ec.nynj(df))["tier"] == tier


def test_conflicting_icst_codes_are_rejected(tmp_path):
    df, _ = _load(tmp_path, [BASE, {**BASE, "ECDATE": "06313", "ICST": "338"}])
    m = ec.match_visit(9074729, ARR, DEP, df, ec.nynj(df))
    assert m["status"] == "ambiguous_icst" and m["tier"] == ""


@pytest.mark.parametrize("row,status", [
    ({"ECDATE": "06325"}, "inventory_type_only"),                      # outside +/- 3 days
    ({"PORT": "5201", "PORT_NAME": "MIAMI, FL"}, "inventory_type_only"),  # other port
    ({"IMO": "9074731"}, "imo_not_in_inventory"),
])
def test_calls_outside_window_or_port_are_not_promoted(tmp_path, row, status):
    df, _ = _load(tmp_path, [{**BASE, **row}])
    m = ec.match_visit(9074729, ARR, DEP, df, ec.nynj(df))
    assert m["status"] == status and m["tier"] == ""


def test_visit_without_a_single_valid_ais_imo_is_rejected():
    assert ec.ais_imo_for_visit(pd.DataFrame({"imo": ["IMO9074729", "IMO9074729"]})) == (9074729, "single_valid_ais_imo")
    assert ec.ais_imo_for_visit(pd.DataFrame({"imo": ["IMO9074728"]}))[0] is None            # bad check digit
    assert ec.ais_imo_for_visit(pd.DataFrame({"imo": ["IMO9074729", "IMO9074731"]}))[0] is None
    assert ec.ais_imo_for_visit(pd.DataFrame({"imo": [None]}))[1] == "no_ais_imo"
    assert ec.match_visit(None, ARR, DEP, pd.DataFrame(), pd.Series(dtype=bool))["status"] == "no_reliable_identifier"


def test_clearance_file_matches_on_departure(tmp_path):
    df, _ = ec.load(_fixture(tmp_path, [{**BASE, "TYPEDOC": "1", "ECDATE": "06314"}], "clear.csv"), "clearance", year=2023)
    assert ec.match_visit(9074729, ARR, DEP, df, ec.nynj(df))["tier"] == "government_supported_container"


def test_default_port_is_398_and_other_codes_can_be_given(tmp_path):
    df, _ = _load(tmp_path, [{**BASE, "PORT": "1001", "PORT_NAME": ""}])
    assert ec.nynj(df, {"1001"}).all() and not ec.nynj(df).any()
