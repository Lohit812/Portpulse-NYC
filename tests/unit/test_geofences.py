import json

import numpy as np
import pytest

from portpulse.geography.geofences import GeofenceSet
from tests.conftest import ANCHOR, BAY_BERTH, IN1, NEWARK_APPROACH_NOT_BERTH, OUT1


def test_points_fall_in_expected_zones(geo):
    lon = np.array([OUT1[0], IN1[0], ANCHOR[0], BAY_BERTH[0], NEWARK_APPROACH_NOT_BERTH[0]])
    lat = np.array([OUT1[1], IN1[1], ANCHOR[1], BAY_BERTH[1], NEWARK_APPROACH_NOT_BERTH[1]])
    assert geo.in_harbor(lon, lat).tolist() == [False, True, True, True, True]
    assert geo.label(lon, lat, "anchorage").tolist() == ["", "", "anchorage_stapleton", "", ""]
    assert geo.label(lon, lat, "terminal_berth", "terminal_id").tolist() == ["", "", "", "bayonne", ""]
    assert geo.label(lon, lat, "terminal_approach", "terminal_id")[4] == "newark_elizabeth"


def test_berth_zones_lie_inside_their_approach_zone_and_do_not_overlap(geo):
    approach = {z.terminal_id: z.geometry for z in geo.of_type("terminal_approach")}
    berths = geo.of_type("terminal_berth")
    for b in berths:
        assert approach[b.terminal_id].contains(b.geometry)
    for i, a in enumerate(berths):
        for b in berths[i + 1:]:
            assert not a.geometry.intersects(b.geometry)
    for z in geo.zones:
        assert geo.harbor.geometry.contains(z.geometry) or z.zone_type == "harbor"


def test_crossing_fraction_is_on_the_boundary(geo):
    frac = geo.crossing_fraction(OUT1[0], OUT1[1], IN1[0], IN1[1])
    assert 0 < frac < 1
    lon = OUT1[0] + frac * (IN1[0] - OUT1[0])
    lat = OUT1[1] + frac * (IN1[1] - OUT1[1])
    assert geo.harbor.geometry.exterior.distance(__import__("shapely").Point(lon, lat)) < 1e-9


def test_every_feature_is_documented_and_provisional_status_is_visible(geo, demo_cfg_template):
    doc = json.loads(demo_cfg_template.path("geofences").read_text())
    for feat in doc["features"]:
        for key in ("name", "purpose", "source", "crs", "version", "review_status", "created", "modified"):
            assert feat["properties"][key]
    assert not geo.all_reviewed                      # the shipped set must not masquerade as reviewed


def test_undocumented_geofence_is_rejected(tmp_path, demo_cfg_template):
    doc = json.loads(demo_cfg_template.path("geofences").read_text())
    del doc["features"][1]["properties"]["source"]
    bad = tmp_path / "bad.geojson"
    bad.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="documentation"):
        GeofenceSet.load(bad)
