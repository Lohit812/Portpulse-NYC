"""Harbour-entry eligibility under the documented sea-arrival definition (geofences v0.2.0-cfr).

Tracks are FIXTURES built on real regulatory geometry: they test the definition, not the port.
"""

import copy

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString

from portpulse.config import REPO_ROOT, load_config
from portpulse.events.detector import detect_events
from portpulse.geography.geofences import GeofenceSet
from tests.conftest import stay, track

V2 = GeofenceSet.load(REPO_ROOT / "geofences/versions/v0.2.0-cfr.geojson")
V1 = GeofenceSet.load(REPO_ROOT / "geofences/versions/v0.1.0-provisional.geojson")
SEA_DEF = load_config("configs/research.yaml")["events"]
BAYONNE_BERTH = (-74.078, 40.667)


def _defn(name):
    p = copy.deepcopy(SEA_DEF)
    p["entry_definition"] = name
    return p


def _path(points, start=0.0, step_deg=0.004, sog=10.0):
    rows, t = [], start
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:], strict=True):
        n = max(int(np.hypot(x1 - x0, y1 - y0) / step_deg), 1)
        for k in range(n):
            f = k / n
            rows.append((t, x0 + f * (x1 - x0), y0 + f * (y1 - y0), sog))
            t += 1.0
    return rows, t


def _visit(points, p=SEA_DEF, berth=True):
    rows, t = _path(points)
    if berth:
        rows += stay(t, BAYONNE_BERTH, 180)
    events, visits, _ = detect_events(track(rows), V2, p)
    return events, visits


SEA = [(-73.90, 40.44), (-73.95, 40.47), (-73.99, 40.53), (-74.045, 40.606), (-74.05, 40.645), BAYONNE_BERTH]
RIVER = [(-74.012, 40.80), (-74.015, 40.74), (-74.03, 40.69), (-74.05, 40.66), BAYONNE_BERTH]


def test_sea_arrival_is_eligible():
    events, visits = _visit(SEA)
    v = visits.iloc[0]
    assert v["entry_crossing_class"] == "seaward" and v["primary_eligible"] and v["exclusion_reason"] == ""
    entry = events[events["event_type"] == "harbor_entry"].iloc[0]
    assert entry["boundary_edge"] == 0 and entry["crossing_class"] == "seaward"


def test_river_arrival_keeps_its_events_but_is_not_a_sea_arrival():
    events, visits = _visit(RIVER)
    v = visits.iloc[0]
    assert v["entry_crossing_class"] == "closure" and not v["primary_eligible"]
    assert v["exclusion_reason"] == "entry_via_closure_edge"
    assert set(events["event_type"]) >= {"harbor_entry", "terminal_arrival"}     # diagnostics retained
    assert np.isfinite(v["pre_terminal_elapsed_hours"])                         # still computed, just not eligible


def test_river_arrival_counts_only_under_an_explicitly_selected_other_definition():
    _, visits = _visit(RIVER, _defn("any_boundary"))
    assert visits.iloc[0]["primary_eligible"]
    with pytest.raises(ValueError, match="unknown entry_definition"):
        _visit(RIVER, _defn("whatever_is_convenient"))


def _near_corner_points(metres_from_corner):
    """An inbound pair straddling the COLREGS line at a given distance from its East Rockaway end."""
    ring = list(V2.harbor.geometry.exterior.coords)
    edge = LineString([ring[0], ring[1]])                     # Sandy Hook -> East Rockaway
    frac = 1 - metres_from_corner / 21_500.0                  # edge is ~21.5 km long
    p = edge.interpolate(frac, normalized=True)
    dx, dy = ring[1][0] - ring[0][0], ring[1][1] - ring[0][1]
    nx, ny = dy / np.hypot(dx, dy), -dx / np.hypot(dx, dy)  # unit normal, pointing seaward (south-east)
    out = (p.x + 0.0008 * nx, p.y + 0.0008 * ny)       # ~90 m: the interior angle at this corner is only ~60 deg
    inside = (p.x - 0.0008 * nx, p.y - 0.0008 * ny)
    assert not V2.in_harbor([out[0]], [out[1]])[0] and V2.in_harbor([inside[0]], [inside[1]])[0]
    return out, inside


def test_crossing_next_to_a_closure_corner_is_ambiguous_and_excluded():
    out, inside = _near_corner_points(150)
    events, visits = _visit([out, inside, (-73.85, 40.56), (-74.0, 40.56), (-74.045, 40.606), (-74.05, 40.645),
                             BAYONNE_BERTH])
    v = visits.iloc[0]
    assert v["entry_crossing_class"] == "ambiguous" and v["exclusion_reason"] == "entry_crossing_ambiguous"
    far_out, far_in = _near_corner_points(3000)
    assert V2.classify_crossing(far_out[0], far_out[1], far_in[0], far_in[1])[1] == "seaward"


def test_segment_crossing_several_edges_is_ambiguous():
    # one long gap whose straight segment passes through the harbour polygon from sea to the Hudson
    edge, cls = V2.classify_crossing(-73.90, 40.44, -74.012, 40.80)
    assert cls == "ambiguous"


def test_left_censored_visit_has_no_invented_entry_and_is_excluded():
    rows = stay(0, BAYONNE_BERTH, 300)
    events, visits, _ = detect_events(track(rows), V2, SEA_DEF)
    v = visits.iloc[0]
    assert "harbor_entry" not in set(events["event_type"]) and pd.isna(v["entry_utc"])
    assert v["left_censored"] and v["exclusion_reason"] == "entry_not_observed" and v["entry_crossing_class"] == ""


def test_exits_are_classified_too():
    rows, t = _path(SEA + list(reversed(SEA))[1:])
    events, visits, _ = detect_events(track(rows), V2, SEA_DEF)
    assert visits.iloc[0]["exit_crossing_class"] == "seaward"


def test_seaward_definition_refuses_a_geofence_without_a_documented_entry_line():
    rows, _ = _path(SEA)
    with pytest.raises(ValueError, match="documents its entry line"):
        detect_events(track(rows), V1, SEA_DEF)
