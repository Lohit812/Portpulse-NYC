"""Write geofence version v0.3.0-usace: terminal zones from USACE dock records.

Sources
  * Harbour polygon and 33 CFR 110.155 anchorages: copied unchanged from v0.2.0-cfr; the
    harbour feature now states its entry line explicitly (entry_edge_indices = [0]).
  * Terminal zones: USACE Navigation Data Center dock records (USACE/BTS NTAD "Navigation
    Facilities" / Docks feature service, public domain), PORT = 398 (Port Authority of New York
    and New Jersey), PURPOSE containing "ontain". Retrieved 2026-11-12 twice, in two formats:
    attributes (f=json) and geometry (f=geojson). IDs and coordinates agreed (differences
    ~1e-6 deg, i.e. the NAD83 -> WGS84 conversion of the GeoJSON output). Coordinates below are
    the GeoJSON (WGS84) values; attributes are from the JSON retrieval.

Construction rule (fixed before any comparison with AIS; NO trajectory is used):
  * include a record only if PURPOSE states receipt and/or shipment of "containerized" cargo;
  * berth zone   = disc around the dock point, radius r = max(250 m, 0.5 x BERTHING_TOTAL ft x 0.3048);
  * approach zone = disc of radius r + 1000 m around the same point;
  * terminal_id from the record's city (see TERMINAL_OF_CITY).
Discs are geodesic (WGS84) and extend over land; vessels are only ever on water.

Known limitations (recorded on every feature): USACE operator and service-date fields are
old (many SERVICE_INITIATION_DATE = 01-JAN-1990; operators such as Sea-Land Service no longer
exist), so only the physical location is relied on. A dock point is a facility location, not a
berth line; discs are therefore approximations around documented facilities, not berth outlines.
Records whose PURPOSE mentions barges are kept (the facility is a container wharf) and flagged
(purpose_mentions_barge).

v0.1.0-provisional and v0.2.0-cfr are not modified.
Run:  uv run python scripts/build_usace_terminal_geofences.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from pyproj import Geod
from shapely.geometry import Polygon, shape

VERSION = "v0.3.0-usace"
CREATED = "2026-11-12"
ROOT = Path(__file__).resolve().parents[1]
GEOD = Geod(ellps="WGS84")
SERVICE = "https://services7.arcgis.com/n1YM8pTrFmm7L4hs/arcgis/rest/services/Docks/FeatureServer/0"
QUERY = "where=PORT=398 AND PURPOSE LIKE '%ontain%'"
TERMINAL_OF_CITY = {"Port Elizabeth": "newark_elizabeth", "Elizabeth": "newark_elizabeth", "Newark": "newark_elizabeth",
                    "Port Newark": "newark_elizabeth", "Jersey City": "bayonne", "Staten Island": "howland_hook",
                    "Brooklyn": "red_hook"}
# NAV_UNIT_ID, lon, lat (GeoJSON/WGS84), name, city, purpose, berthing_total_ft, depth_max_ft, service_date
DOCKS = [
    ("0Y4L", -74.003970446387, 40.6885012517076, "BROOKLYN PORT AUTH RED HOOK CONTAINER TERM PIER NO 9A", "Brooklyn",
     "Receipt and shipment of containerized general cargo by barge in foreign trade.", 1700, 35.0, "01-JAN-1990"),
    ("0XUD", -74.0822504704674, 40.6724492458115, "GLOBAL TERMINAL WHARF", "Jersey City",
     "Receipt and shipment of containerized general cargo by barge in foreign-and-domestic trade.", 1800, 40.0, "01-JAN-1990"),
    ("0Y5S", -74.1492534911332, 40.6597892409704, "PORT ELIZABETH, BERTHS NOS. 88,90,92,94,96 AND 98", "Port Elizabeth",
     "Receipt and shipment of containerized general cargo in foreign-and-domestic trade.", 2019, 40.0, "01-JAN-1990"),
    ("0Y5T", -74.1427794895823, 40.6683412428754, "PORT ELIZABETH, BERTHS NOS. 78, 80, 82, 84 AND 86", "Elizabeth",
     "Receipt and shipment of containerized general cargo in foreign-and-domestic trade; and receipt of automobiles, all by barge.",
     3150, 38.0, "01-JAN-1990"),
    ("0Y8W", -74.1440874905121, 40.6767522444781, "PORT ELIZABETH, BERTH NO 70", "Elizabeth",
     "Receipt of containerized general cargo by barge in domestic trade.", 920, 35.0, "01-JAN-1990"),
    ("0Y9B", -74.1518654934954, 40.6848902457988, "PORT NEWARK, BERTHS NOS. 59, 57, 55 AND 53", "Newark",
     "Receipt and shipment of containerized general cargo by barge in foreign-and-domestic trade.", 3058, 35.0, "01-JAN-1990"),
    ("0YYV", -74.1563734949126, 40.6844822455598, "PORT ELIZABETH, BERTHS NOS. 52, 54, 56, 58 AND 60", "Port Elizabeth",
     "Receipt and shipment of containerized general cargo by barge in foreign-and-domestic trade.", 2875, 32.0, "01-JAN-1990"),
    ("0YYA", -74.1492804933973, 40.6968622482357, "PORT NEWARK, BERTH NO. 6", "Newark",
     "Receipt of conventional, containerized, and roll-on/ roll-off general cargo by barge; receipt of project cargo.",
     600, 32.0, "01-JAN-1990"),
    ("0YKR", -74.15131249409, 40.6975622483012, "PORT NEWARK, BERTH NO. 4", "Newark",
     "Receipt of conventional, containerized, and roll-on/ roll-off general cargo by barge; receipt of project cargo.",
     695, 35.0, "19-MAR-1999"),
    ("0YD4", -74.1901265030199, 40.6403122357092, "HOWLAND HOOK CONTAINER TERMINAL WHARF", "Staten Island",
     "Receipt and shipment of containerized general cargo in foreign-and-domestic trade.", 2512, 40.0, "01-JAN-1990"),
    ("0QFR", -74.1613914938133, 40.6400082366628, "MAY SHIPYARD REPAIR CONTRACTING CORP", "Staten Island",
     "MAY SHIPYARD REPAIR CONTRACTING CORP: mooring vessels for repair. Mooring floating drydock. (truncated in retrieval)",
     None, None, "14-AUG-1995"),
    ("0Y84", -74.009600447989, 40.6851932508615, "BROOKLYN PORT AUTH RED HOOK CONTAINER TERM WHARF BERTHS NO 1 & 2", "Brooklyn",
     "Receipt and shipment of containerized and roll-on/roll-off general cargo in foreign trade.", 2350, 40.0, "01-JAN-1990"),
    ("0YCF", -74.1497214925391, 40.6804472450037, "PORT ELIZABETH, BERTHS NO. 62, 64, 66 AND 68", "Port Elizabeth",
     "Receipt and shipment of containerized general cargo by barge in foreign-and-domestic trade.", 3000, 35.0, "01-JAN-1990"),
    ("0YCH", -74.1578154956233, 40.6885782463116, "PORT NEWARK, NO. 51", "Port Newark",
     "Receipt and shipment of containerized general cargo in foreign-and-domestic trade.", 764, 35.0, "01-JAN-1990"),
]
MIN_RADIUS_M, APPROACH_EXTRA_M = 250.0, 1000.0


def included(purpose: str) -> bool:
    return "containerized" in purpose.lower()


def radius_m(berthing_total_ft) -> float:
    return MIN_RADIUS_M if berthing_total_ft is None else max(MIN_RADIUS_M, 0.5 * berthing_total_ft * 0.3048)


def disc(lon: float, lat: float, r: float, n: int = 72) -> list[list[float]]:
    az = np.linspace(0, 360, n, endpoint=False)
    lons, lats, _ = GEOD.fwd(np.full(n, lon), np.full(n, lat), az, np.full(n, r))
    ring = [[float(x), float(y)] for x, y in zip(lons, lats, strict=True)]
    return ring + [ring[0]]


def main() -> None:
    v2 = json.loads((ROOT / "geofences/versions/v0.2.0-cfr.geojson").read_text())
    features = []
    for f in v2["features"]:
        if f["properties"]["zone_type"] in ("terminal_approach", "terminal_berth"):
            continue                                                # provisional boxes are retired
        p = dict(f["properties"], version=VERSION, modified=CREATED, carried_over_from="v0.2.0-cfr")
        if p["zone_type"] == "harbor":
            p["entry_edge_indices"] = [0]
        features.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    harbor = shape(next(f for f in features if f["properties"]["zone_type"] == "harbor")["geometry"])
    excluded = []
    for nid, lon, lat, name, city, purpose, berth_ft, depth, since in DOCKS:
        if not included(purpose):
            excluded.append((nid, name, "PURPOSE does not state containerized cargo"))
            continue
        r = radius_m(berth_ft)
        tid = TERMINAL_OF_CITY[city]
        common = {"terminal_id": tid, "crs": "EPSG:4326", "version": VERSION, "created": CREATED, "modified": CREATED,
                  "review_status": "derived_from_authoritative_points_unreviewed", "usace_nav_unit_id": nid,
                  "usace_name": name, "usace_city": city, "usace_purpose": purpose, "usace_berthing_total_ft": berth_ft,
                  "usace_depth_max_ft": depth, "usace_service_initiation_date": since,
                  "purpose_mentions_barge": "by barge" in purpose.lower(),
                  "source": f"USACE Navigation Data Center dock record {nid} ({SERVICE}, {QUERY}; retrieved "
                            f"2026-11-12, attributes and geometry cross-checked)",
                  "construction": f"geodesic disc around the USACE dock point; radius {r:.0f} m = max(250 m, half "
                                  f"the documented total berthing length)",
                  "limitations": "USACE operator/service fields are outdated; point is a facility location, not a "
                                 "berth line; not reviewed against charts or terminal maps"}
        berth = disc(lon, lat, r)
        approach = disc(lon, lat, r + APPROACH_EXTRA_M)
        for kind, ring, purpose_txt in (("terminal_berth", berth, "Berth zone of a documented container facility"),
                                        ("terminal_approach", approach, "Approach zone around a documented container facility")):
            assert harbor.contains(Polygon(ring)) or kind == "terminal_approach", f"{nid} berth not inside harbour"
            features.append({"type": "Feature", "properties": {"name": f"{kind.split('_')[1]}_{tid}_{nid}",
                             "zone_type": kind, "purpose": purpose_txt, **common},
                             "geometry": {"type": "Polygon", "coordinates": [ring]}})
    for f in features:   # approach discs may reach outside the harbour polygon over land: clip them
        if f["properties"]["zone_type"] == "terminal_approach":
            clipped = shape(f["geometry"]).intersection(harbor)
            f["geometry"] = {"type": "Polygon", "coordinates": [[list(c) for c in clipped.exterior.coords]]}
    out = ROOT / "geofences" / "versions" / f"{VERSION}.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": VERSION, "features": features}, indent=1,
                              ensure_ascii=False))
    n_docks = sum(1 for f in features if f["properties"]["zone_type"] == "terminal_berth")
    print(f"wrote {out.relative_to(ROOT)}: {len(features)} features, {n_docks} container dock berth zones; "
          f"excluded: {excluded}")


if __name__ == "__main__":
    main()
