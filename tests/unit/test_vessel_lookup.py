"""Manual look-up support: the recorder never invents evidence and refuses unnamed reviewers."""

import pandas as pd
import pytest

from portpulse.config import REPO_ROOT
from portpulse.geography.geofences import GeofenceSet
from portpulse.vessels.lookup import build_lookup_packet, register_evidence

TODAY = pd.Timestamp("2026-11-12T00:00Z")
KW = dict(kind="vessel_type", source_name="IMO GISIS", source_record="https://gisis.imo.org/Public/SHIPS/x",
          retrieved_date="2026-11-01", imo="9074729", observed_value="Container Ship", today=TODAY)


@pytest.fixture
def capture(tmp_path):
    p = tmp_path / "saved_page.pdf"
    p.write_bytes(b"page saved by a person")
    return p


@pytest.mark.parametrize("who", ["", "Claude", "auto", "pipeline", "test", "GPT"])
def test_refuses_unnamed_or_automated_reviewer(tmp_path, capture, who):
    with pytest.raises(ValueError):
        register_evidence(tmp_path / "ledger.csv", tmp_path / "ev", capture, reviewer=who, **KW)
    assert not (tmp_path / "ledger.csv").exists()


def test_refuses_missing_capture_and_unknown_source(tmp_path, capture):
    with pytest.raises(ValueError):
        register_evidence(tmp_path / "l.csv", tmp_path / "ev", tmp_path / "nope.pdf", reviewer="A. Person", **KW)
    with pytest.raises(ValueError):
        register_evidence(tmp_path / "l.csv", tmp_path / "ev", capture, reviewer="A. Person",
                          **{**KW, "source_name": "MarineTraffic"})


def test_records_capture_hash_and_checks_the_row(tmp_path, capture):
    eid, problems = register_evidence(tmp_path / "l.csv", tmp_path / "ev", capture, reviewer="A. Person", **KW)
    assert eid == "EV0001" and problems == []
    led = pd.read_csv(tmp_path / "l.csv", dtype=str)
    assert len(led) == 1 and len(led["capture_sha256"].iloc[0]) == 64
    assert (tmp_path / "ev" / led["capture_file"].iloc[0]).read_bytes() == capture.read_bytes()
    eid2, problems2 = register_evidence(tmp_path / "l.csv", tmp_path / "ev", capture, reviewer="A. Person",
                                        **{**KW, "observed_value": "Bulk Carrier"})
    assert eid2 == "EV0002" and any("not a container-ship type" in p for p in problems2)


def test_link_row_outside_observation_span_is_flagged(tmp_path, capture):
    span = (pd.Timestamp("2025-06-12T00:00Z"), pd.Timestamp("2025-06-12T06:00Z"))
    _, problems = register_evidence(
        tmp_path / "l.csv", tmp_path / "ev", capture, reviewer="A. Person", span=span,
        **{**KW, "kind": "identifier_link", "source_name": "ITU MARS",
           "source_record": "https://www.itu.int/mmsapp/ShipStation/list", "mmsi": "366999001",
           "observed_value": "MMSI=366999001;IMO=9074729", "valid_from_utc": "2020-01-01", "valid_to_utc": "2024-12-31"})
    assert any("does not cover" in p for p in problems)


def test_packet_selects_long_cargo_or_terminal_stationary_vessels(tmp_path):
    hdr = "mmsi,base_date_time,sog,cog,heading,vessel_name,imo,call_sign,vessel_type,status,length,width,draft,cargo,transceiver,longitude,latitude"
    rows = [hdr]
    for k in range(10):
        t = f"2024-06-11 00:{k:02d}:00"
        rows.append(f"366999001,{t},0.1,0,0,BOX,IMO9074729,X,71,5,300,40,12,71,A,-74.078,40.667")   # stationary at Bayonne
        rows.append(f"366999002,{t},6.0,0,0,TUG,,Y,52,0,30,10,4,,A,-74.05,40.64")                 # short tug
        rows.append(f"366999004,{t},10.0,0,0,BULK,IMO9074729,Z,70,0,200,30,10,70,A,-74.02,40.60") # long cargo, transit
    f = tmp_path / "ais-2024-06-11.csv"
    f.write_text("\n".join(rows) + "\n")
    geo = GeofenceSet.load(REPO_ROOT / "geofences/versions/v0.2.0-cfr.geojson")
    p = build_lookup_packet({"w": [f]}, geo)
    assert p["mmsi"].tolist() == [366999001, 366999004]
    assert p["tier"].tolist() == ["A", "C"]
    assert (p["reviewer"].fillna("") == "").all() and (p["lookup_outcome"].fillna("") == "").all()


def _ledger(tmp_path, capture):
    from portpulse.vessels.lookup import register_evidence
    led, ev = tmp_path / "l.csv", tmp_path / "ev"
    register_evidence(led, ev, capture, reviewer="A. Person", **KW)                                 # EV0001 type
    register_evidence(led, ev, capture, reviewer="A. Person",
                      **{**KW, "kind": "identifier_link", "source_name": "ITU MARS",
                         "source_record": "https://www.itu.int/mmsapp/ShipStation/list", "mmsi": "366999001",
                         "observed_value": "MMSI=366999001;IMO=9074729", "valid_from_utc": "2020-01-01",
                         "valid_to_utc": "2026-11-01"})                                            # EV0002 link
    return led, ev


ROW = dict(imo="9074729", mmsi="366999001", vessel_name="FIXTURE", vessel_category="container",
           type_evidence_id="EV0001", link_evidence_id="EV0002", valid_from_utc="2020-01-01T00:00:00Z",
           valid_to_utc="2026-11-01T00:00:00Z", reviewer="A. Person", verification_date="2026-11-12")


def test_add_registry_row_cites_ledger_records_and_passes_the_rule(tmp_path, capture):
    from portpulse.vessels.lookup import add_registry_row
    from portpulse.vessels.registry import classify_vessels, load_registry
    from portpulse.vessels.verification import apply_evidence_rule, check_manual_registry
    led, ev = _ledger(tmp_path, capture)
    add_registry_row(tmp_path / "reg.csv", led, **ROW)
    reg = load_registry(tmp_path / "reg.csv")
    span = {366999001: (pd.Timestamp("2024-06-11", tz="UTC"), pd.Timestamp("2024-06-12", tz="UTC"))}
    problems = check_manual_registry(reg, pd.read_csv(led, dtype=str), span, ev, TODAY)
    assert problems.empty
    assert classify_vessels(apply_evidence_rule(reg, problems))["classification_status"].iloc[0] == "verified_container"


@pytest.mark.parametrize("kw,expect", [
    ({"reviewer": "assistant bot"}, "named person"),
    ({"type_evidence_id": "EV0009"}, "not in the evidence ledger"),
    ({"type_evidence_id": "EV0002"}, "expected vessel_type"),
    ({"imo": "9074731"}, "recorded for IMO"),
    ({"mmsi": "366999002"}, "recorded for MMSI"),
])
def test_add_registry_row_refuses_rows_that_do_not_match_the_ledger(tmp_path, capture, kw, expect):
    from portpulse.vessels.lookup import add_registry_row
    led, _ = _ledger(tmp_path, capture)
    with pytest.raises(ValueError, match=expect):
        add_registry_row(tmp_path / "reg.csv", led, **{**ROW, **kw})
    assert not (tmp_path / "reg.csv").exists()
