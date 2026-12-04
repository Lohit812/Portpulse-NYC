"""Geofence v0.4.0-enc: USACE container records matched to NOAA ENC charted berths."""

import hashlib
import importlib.util
import json

import pytest

from portpulse.config import REPO_ROOT
from portpulse.geography.geofences import GeofenceSet

V4 = REPO_ROOT / "geofences/versions/v0.4.0-enc.geojson"
SCRIPT = REPO_ROOT / "scripts/build_enc_terminal_geofences.py"
spec = importlib.util.spec_from_file_location("build_enc", SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
RAW_PRESENT = build.USACE.exists() and bool(list(build.ENC_DIR.glob("US5NYC*/ENC_ROOT/*/*.000")))


@pytest.mark.parametrize("name,ids", [
    ("PORT ELIZABETH, BERTHS NOS. 88,90,92,94,96 AND 98", ["88", "90", "92", "94", "96", "98"]),
    ("PORT ELIZABETH, BERTHS NOS. 78, 80, 82, 84 AND 86", ["78", "80", "82", "84", "86"]),
    ("PORT ELIZABETH, BERTH NO 70", ["70"]), ("PORT NEWARK, NO. 51", ["51"]), ("PORT NEWARK, BERTH NO. 6", ["6"]),
    ("BROOKLYN PORT AUTH RED HOOK CONTAINER TERM PIER NO 9A", ["Pier 9A", "9A"]),
    ("BROOKLYN PORT AUTH RED HOOK CONTAINER TERM WHARF BERTHS NO 1 & 2", ["1", "2"]),
    ("GLOBAL TERMINAL WHARF", []), ("HOWLAND HOOK CONTAINER TERMINAL WHARF", []),
])
def test_berth_identifiers_are_parsed_from_usace_names(name, ids):
    assert build.berth_ids(name) == ids


def test_terminal_ids_come_from_name_keywords():
    assert build.terminal_of("PORT NEWARK, NO. 51", "X") == "newark_elizabeth"
    assert build.terminal_of("GLOBAL TERMINAL WHARF", "X") == "bayonne"
    assert build.terminal_of("MAY SHIPYARD REPAIR CONTRACTING CORP", "0QFR") == "other_0QFR"


def test_earlier_versions_are_unchanged():
    assert hashlib.sha256((REPO_ROOT / "geofences/versions/v0.1.0-provisional.geojson").read_bytes()).hexdigest() \
        == "9906d46b37fd5ab411d88a321b6fd4ff68575542335327e9af2415c81ffaf786"
    for v in ("v0.2.0-cfr", "v0.3.0-usace"):
        assert (REPO_ROOT / f"geofences/versions/{v}.geojson").exists()


def test_v040_structure():
    g = GeofenceSet.load(V4)
    assert g.version == "v0.4.0-enc" and g.entry_edges == {0} and not g.all_reviewed
    berths = g.of_type("terminal_berth")
    assert len(berths) == 14
    assert {z.terminal_id for z in berths} == {"newark_elizabeth", "bayonne", "howland_hook", "red_hook", "other_0QFR"}
    anch = g.of_type("anchorage") + g.of_type("exclusion")
    assert not [(b.name, a.name) for b in berths for a in anch if b.geometry.intersects(a.geometry)]
    assert not [(a.name, b.name) for i, a in enumerate(berths) for b in berths[i + 1:]
                if a.terminal_id != b.terminal_id and a.geometry.intersects(b.geometry)]


def test_every_named_newark_elizabeth_berth_matched_a_charted_berth():
    feats = json.loads(V4.read_text())["features"]
    for f in feats:
        p = f["properties"]
        if p.get("zone_type") == "terminal_berth" and p["terminal_id"] == "newark_elizabeth" and p["berth_ids_parsed"] \
                and p["usace_nav_unit_id"] not in ("0YYA", "0YKR"):
            assert sorted(p["enc_berths_matched"]) == sorted(p["berth_ids_parsed"]), p["usace_nav_unit_id"]


def test_builder_reads_no_ais():
    src = SCRIPT.read_text()
    for forbidden in ("data/raw/ais", "data/processed", "ais_states", "visits.parquet", "read_parquet"):
        assert forbidden not in src


@pytest.mark.skipif(not RAW_PRESENT, reason="USACE/ENC raw downloads not present (data/raw is not in git)")
def test_build_is_deterministic_from_the_recorded_raw_inputs():
    features, log = build.build()
    rebuilt = json.dumps({"type": "FeatureCollection", "name": build.VERSION, "features": features}, indent=1,
                         ensure_ascii=False, default=list)
    assert rebuilt == V4.read_text()
    assert len(log) == 14
