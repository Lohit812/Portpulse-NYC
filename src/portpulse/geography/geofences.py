"""Loading and querying versioned geofences (GeoJSON, WGS84)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, shape
from shapely.geometry.base import BaseGeometry

REQUIRED_PROPERTIES = (
    "name", "zone_type", "purpose", "source", "crs", "version", "review_status", "created", "modified",
)
ZONE_TYPES = ("harbor", "anchorage", "terminal_approach", "terminal_berth", "exclusion")


@dataclass(frozen=True)
class Zone:
    name: str
    zone_type: str
    terminal_id: str | None
    review_status: str
    geometry: BaseGeometry
    properties: dict = field(default_factory=dict, compare=False)


class GeofenceSet:
    """A validated collection of zones from one geofence version."""

    def __init__(self, zones: list[Zone], version: str) -> None:
        self.zones = zones
        self.version = version
        harbors = [z for z in zones if z.zone_type == "harbor"]
        if len(harbors) != 1:
            raise ValueError("a geofence set needs exactly one 'harbor' zone")
        self.harbor = harbors[0]

    @classmethod
    def load(cls, path: str | Path) -> GeofenceSet:
        doc = json.loads(Path(path).read_text())
        zones: list[Zone] = []
        versions = set()
        for feat in doc["features"]:
            props = feat["properties"]
            missing = [k for k in REQUIRED_PROPERTIES if not props.get(k)]
            if missing:
                raise ValueError(f"geofence {props.get('name')!r} lacks documentation fields: {missing}")
            if props["zone_type"] not in ZONE_TYPES:
                raise ValueError(f"unknown zone_type {props['zone_type']!r}")
            if props["crs"] != "EPSG:4326":
                raise ValueError("geofences must be stored in EPSG:4326 (WGS84)")
            geom = shape(feat["geometry"])
            if not geom.is_valid:
                raise ValueError(f"invalid geometry for {props['name']}")
            zones.append(Zone(props["name"], props["zone_type"], props.get("terminal_id"),
                              props["review_status"], geom, dict(props)))
            versions.add(props["version"])
        if len(versions) != 1:
            raise ValueError(f"mixed geofence versions in one file: {versions}")
        return cls(zones, versions.pop())

    @property
    def entry_edges(self) -> set[int] | None:
        """Ring-edge indices of the documented harbour-entry line, or None if not documented.

        Read from the harbour feature's ``entry_edge_indices``; for v0.2.0-cfr, which predates
        that property, ``entry_line_reference`` documents that edge 0 is the 33 CFR 80.165 line.
        """
        props = self.harbor.properties
        if props.get("entry_edge_indices") is not None:
            return {int(i) for i in props["entry_edge_indices"]}
        if props.get("entry_line_reference"):
            return {0}
        return None

    def classify_crossing(self, lon1: float, lat1: float, lon2: float, lat2: float,
                          vertex_tolerance_m: float = 500.0) -> tuple[int, str]:
        """(edge index, class) for the straight segment between two observations.

        class: 'seaward' (one crossing, on the documented entry line, not near a corner shared
        with a closure edge), 'closure' (one crossing of any other edge), 'ambiguous' (zero or
        several edges crossed, or within ``vertex_tolerance_m`` of such a corner), or
        'entry_line_undocumented' when the geofence version documents no entry line.
        """
        from portpulse.geography.geodesy import distance_m
        ring = list(self.harbor.geometry.exterior.coords)
        seg = LineString([(lon1, lat1), (lon2, lat2)])
        hits = [i for i in range(len(ring) - 1) if seg.intersects(LineString([ring[i], ring[i + 1]]))]
        if len(hits) != 1:
            return (hits[0] if hits else -1), "ambiguous"
        edge = hits[0]
        entry = self.entry_edges
        if entry is None:
            return edge, "entry_line_undocumented"
        if edge not in entry:
            return edge, "closure"
        n = len(ring) - 1
        corners = [ring[i] for i in entry if (i - 1) % n not in entry] + \
                  [ring[i + 1] for i in entry if (i + 1) % n not in entry]
        p = seg.intersection(LineString([ring[edge], ring[edge + 1]])).representative_point()
        if any(float(distance_m(p.x, p.y, c[0], c[1])) < vertex_tolerance_m for c in corners):
            return edge, "ambiguous"
        return edge, "seaward"

    @property
    def all_reviewed(self) -> bool:
        return all(z.review_status == "reviewed" for z in self.zones)

    def of_type(self, zone_type: str) -> list[Zone]:
        return [z for z in self.zones if z.zone_type == zone_type]

    def in_harbor(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        return shapely.contains_xy(self.harbor.geometry, np.asarray(lon, float), np.asarray(lat, float))

    def label(self, lon: np.ndarray, lat: np.ndarray, zone_type: str, attr: str = "name") -> np.ndarray:
        """Label each point with the first zone of ``zone_type`` containing it ('' if none)."""
        lon, lat = np.asarray(lon, float), np.asarray(lat, float)
        out = np.full(lon.shape, "", dtype=object)
        for z in self.of_type(zone_type):
            hit = shapely.contains_xy(z.geometry, lon, lat) & (out == "")
            out[hit] = getattr(z, attr)
        return out

    def crossing_fraction(self, lon1: float, lat1: float, lon2: float, lat2: float) -> float:
        """Fraction along segment 1->2 at which it first meets the harbour boundary.

        Returns 0.5 when no clean intersection is found (the caller keeps the full
        [t1, t2] interval as uncertainty, so this only moves the point estimate).
        """
        seg = LineString([(lon1, lat1), (lon2, lat2)])
        hit = seg.intersection(self.harbor.geometry.exterior)
        if hit.is_empty or seg.length == 0:
            return 0.5
        pts = list(hit.geoms) if hasattr(hit, "geoms") else [hit]
        fracs = [seg.project(p.representative_point(), normalized=True) for p in pts]
        return float(min(fracs))
