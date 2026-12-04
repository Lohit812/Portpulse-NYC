"""Geofence v0.2.0-cfr: regulatory coordinates, geometry checks, and v0.1.0 preserved."""

import hashlib
import json

import pytest
from shapely.geometry import Polygon

from portpulse.config import REPO_ROOT
from portpulse.geography.cfr import dms_to_decimal, parse_coordinates
from portpulse.geography.geofences import GeofenceSet

V1 = REPO_ROOT / "geofences/versions/v0.1.0-provisional.geojson"
V2 = REPO_ROOT / "geofences/versions/v0.2.0-cfr.geojson"
V1_SHA256 = "9906d46b37fd5ab411d88a321b6fd4ff68575542335327e9af2415c81ffaf786"


def test_dms_parser_on_known_values():
    assert dms_to_decimal(40, 30, 0, "N") == pytest.approx(40.5)
    assert dms_to_decimal(74, 0, 36, "W") == pytest.approx(-74.01)
    (lon, lat), = parse_coordinates("40°27′42.177″ N., 074°00′07.309″ W.")
    assert lat == pytest.approx(40 + 27 / 60 + 42.177 / 3600) and lon == pytest.approx(-(0 + 7.309 / 3600 + 74))
    # the 23-A source text has a closing point with no seconds mark; it must still parse
    assert parse_coordinates("40°38′36.5″ N., 74°04′13.5 W.") == parse_coordinates("40°38′36.5″ N., 74°04′13.5″ W.")
    with pytest.raises(ValueError):
        dms_to_decimal(40, 61, 0, "N")


def test_v010_is_preserved_byte_for_byte():
    assert hashlib.sha256(V1.read_bytes()).hexdigest() == V1_SHA256


def test_v020_loads_is_valid_and_is_not_marked_reviewed():
    geo = GeofenceSet.load(V2)
    assert geo.version == "v0.2.0-cfr" and not geo.all_reviewed
    for z in geo.zones:
        assert z.geometry.is_valid
        if z.zone_type != "harbor":
            assert geo.harbor.geometry.contains(z.geometry), z.name


def test_harbor_entry_edge_is_the_colregs_line_from_33_cfr_80_165():
    doc = json.loads(V2.read_text())
    harbor = next(f for f in doc["features"] if f["properties"]["zone_type"] == "harbor")
    ring = harbor["geometry"]["coordinates"][0]
    rockaway, sandy_hook = parse_coordinates("40°34′56.600″ N., 073°45′17.200″ W. ; 40°27′42.177″ N., 074°00′07.309″ W.")
    assert ring[0] == pytest.approx(list(sandy_hook)) and ring[1] == pytest.approx(list(rockaway))
    assert "80.165" in harbor["properties"]["source"]


def test_every_anchorage_matches_its_stored_regulation_text():
    doc = json.loads(V2.read_text())
    anchorages = [f for f in doc["features"] if f["properties"]["name"].startswith("anchorage_")]
    assert len(anchorages) == 14
    for f in anchorages:
        pts = parse_coordinates(f["properties"]["cfr_text"])
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        assert Polygon(f["geometry"]["coordinates"][0]).equals(Polygon(pts)), f["properties"]["name"]
        assert f["properties"]["cfr_paragraph"].startswith("110.155")


def test_suspect_anchorage_20b_is_flagged_and_excluded_from_detection():
    geo = GeofenceSet.load(V2)
    names = {z.name: z for z in geo.zones}
    assert names["anchorage_20-B"].zone_type == "exclusion"
    assert names["anchorage_20-B"].review_status == "source_coordinate_suspect"
    assert "anchorage_20-B" not in {z.name for z in geo.of_type("anchorage")}


def test_berth_zones_never_overlap_anchorages_and_known_approach_overlaps_are_listed():
    geo = GeofenceSet.load(V2)
    anch = geo.of_type("anchorage") + geo.of_type("exclusion")
    for b in geo.of_type("terminal_berth"):
        assert not any(b.geometry.intersects(a.geometry) for a in anch), b.name
    overlaps = {(t.name, a.name) for t in geo.of_type("terminal_approach") for a in anch
                if t.geometry.intersection(a.geometry).area > 0}
    assert overlaps == {("approach_bayonne", "anchorage_20-E"), ("approach_bayonne", "anchorage_20-F"),
                        ("approach_bayonne", "anchorage_20-G")}
    readme = (REPO_ROOT / "geofences/README.md").read_text()
    assert "20-F" in readme and "20-B" in readme
