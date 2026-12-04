"""Geofence v0.3.0-usace: built only from documented sources by a fixed rule; earlier versions preserved."""

import hashlib
import importlib.util
import json

import pytest
from pyproj import Geod

from portpulse.config import REPO_ROOT
from portpulse.geography.geofences import GeofenceSet

V3 = REPO_ROOT / "geofences/versions/v0.3.0-usace.geojson"
SCRIPT = REPO_ROOT / "scripts/build_usace_terminal_geofences.py"
spec = importlib.util.spec_from_file_location("build_usace", SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
GEOD = Geod(ellps="WGS84")


def test_previous_versions_are_preserved():
    for name, sha in (("v0.1.0-provisional", "9906d46b37fd5ab411d88a321b6fd4ff68575542335327e9af2415c81ffaf786"),):
        assert hashlib.sha256((REPO_ROOT / f"geofences/versions/{name}.geojson").read_bytes()).hexdigest() == sha
    assert (REPO_ROOT / "geofences/versions/v0.2.0-cfr.geojson").exists()


def test_v030_loads_documents_its_entry_line_and_is_not_marked_reviewed():
    g = GeofenceSet.load(V3)
    assert g.version == "v0.3.0-usace" and g.entry_edges == {0} and not g.all_reviewed
    assert {z.terminal_id for z in g.of_type("terminal_berth")} == {"newark_elizabeth", "bayonne", "howland_hook", "red_hook"}


def test_every_berth_zone_is_the_fixed_rule_applied_to_a_usace_container_record():
    doc = json.loads(V3.read_text())
    berths = [f for f in doc["features"] if f["properties"]["zone_type"] == "terminal_berth"]
    records = {d[0]: d for d in build.DOCKS}
    assert len(berths) == 13
    for f in berths:
        p = f["properties"]
        nid, lon, lat, _, _, purpose, berth_ft, _, _ = records[p["usace_nav_unit_id"]]
        assert "containerized" in purpose.lower() and p["usace_purpose"] == purpose
        r = max(250.0, 0.5 * berth_ft * 0.3048)
        ring = f["geometry"]["coordinates"][0]
        _, _, d = GEOD.inv([lon] * len(ring), [lat] * len(ring), [c[0] for c in ring], [c[1] for c in ring])
        assert d == pytest.approx([r] * len(ring), abs=0.5)
        assert "services7.arcgis.com" in p["source"] and p["review_status"] == "derived_from_authoritative_points_unreviewed"


def test_non_container_record_is_excluded_by_rule():
    ids = {f["properties"].get("usace_nav_unit_id") for f in json.loads(V3.read_text())["features"]}
    assert "0QFR" not in ids and not build.included("mooring vessels for repair")


def test_berth_zones_overlap_no_anchorage():
    g = GeofenceSet.load(V3)
    anch = g.of_type("anchorage") + g.of_type("exclusion")
    assert not [(b.name, a.name) for b in g.of_type("terminal_berth") for a in anch if b.geometry.intersects(a.geometry)]


def test_builder_uses_no_ais_or_pipeline_output():
    src = SCRIPT.read_text()
    for forbidden in ("data/raw", "data/processed", "ais_states", "visits.parquet", "read_parquet", "read_csv"):
        assert forbidden not in src
