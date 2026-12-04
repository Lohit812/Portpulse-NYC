"""Write the PROVISIONAL geofence set used by the synthetic demo.

These polygons are hand-drawn rectangles and one coarse harbour outline. They were
NOT digitised from nautical charts, federal anchorage regulations or port-authority
drawings. They exist so the software can be developed and tested. Every feature is
marked ``review_status = provisional_unreviewed`` and must be replaced or reviewed
against authoritative references before any real-data analysis (geofences/README.md).

Run:  uv run python scripts/build_provisional_geofences.py
"""

from __future__ import annotations

import json
from pathlib import Path

VERSION = "v0.1.0-provisional"
CREATED = "2026-11-11"


def box(w: float, e: float, s: float, n: float) -> list[list[list[float]]]:
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


FEATURES = [
    # name, zone_type, terminal_id, purpose, coordinates
    ("harbor_area", "harbor", None,
     "Harbour interior. Its seaward edge (Sandy Hook - Rockaway Point line, approximate) is the harbour-entry boundary.",
     [[[-74.010, 40.478], [-73.940, 40.545], [-73.940, 40.760], [-74.280, 40.760],
       [-74.280, 40.478], [-74.010, 40.478]]]),
    ("anchorage_gravesend", "anchorage", None, "Candidate anchorage occupancy, Gravesend Bay area (approximate).",
     box(-74.030, -74.005, 40.580, 40.600)),
    ("anchorage_stapleton", "anchorage", None, "Candidate anchorage occupancy off Staten Island (approximate).",
     box(-74.072, -74.052, 40.612, 40.635)),
    ("anchorage_bay_ridge", "anchorage", None, "Candidate anchorage occupancy, Bay Ridge flats (approximate).",
     box(-74.040, -74.022, 40.640, 40.665)),
    ("approach_newark_elizabeth", "terminal_approach", "newark_elizabeth",
     "Newark Bay approach to the Port Newark-Elizabeth container terminals (approximate).",
     box(-74.170, -74.110, 40.652, 40.705)),
    ("berth_newark_elizabeth", "terminal_berth", "newark_elizabeth",
     "Waterfront zone, Port Newark-Elizabeth container terminals, treated as ONE zone (approximate).",
     box(-74.165, -74.140, 40.660, 40.700)),
    ("approach_bayonne", "terminal_approach", "bayonne", "Approach to the Bayonne container terminal (approximate).",
     box(-74.100, -74.055, 40.650, 40.680)),
    ("berth_bayonne", "terminal_berth", "bayonne", "Waterfront zone, Bayonne container terminal (approximate).",
     box(-74.095, -74.070, 40.658, 40.675)),
    ("approach_howland_hook", "terminal_approach", "howland_hook",
     "Arthur Kill approach to the Staten Island (Howland Hook) container terminal (approximate).",
     box(-74.200, -74.150, 40.630, 40.650)),
    ("berth_howland_hook", "terminal_berth", "howland_hook",
     "Waterfront zone, Staten Island (Howland Hook) container terminal (approximate).",
     box(-74.195, -74.176, 40.634, 40.648)),
]


def main() -> None:
    features = []
    for name, zone_type, terminal_id, purpose, coords in FEATURES:
        features.append({
            "type": "Feature",
            "properties": {
                "name": name,
                "zone_type": zone_type,
                "terminal_id": terminal_id,
                "purpose": purpose,
                "source": "Hand-drawn provisional polygon (scripts/build_provisional_geofences.py); not from an authoritative reference",
                "crs": "EPSG:4326",
                "version": VERSION,
                "review_status": "provisional_unreviewed",
                "created": CREATED,
                "modified": CREATED,
            },
            "geometry": {"type": "Polygon", "coordinates": coords},
        })
    out = Path(__file__).resolve().parents[1] / "geofences" / "versions" / f"{VERSION}.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": VERSION, "features": features}, indent=1))
    print(f"wrote {out} ({len(features)} features)")


if __name__ == "__main__":
    main()
