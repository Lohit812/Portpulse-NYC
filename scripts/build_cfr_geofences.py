"""Write geofence version v0.2.0-cfr from documented regulatory references.

What is authoritative here, and what is not:
  * Harbour-entry line: 33 CFR 80.165 (COLREGS demarcation line, New York Harbor),
    East Rockaway Inlet Breakwater Light -> Sandy Hook Light. AUTHORITATIVE.
    The other edges of the harbour polygon are closures drawn over land or across rivers
    at chosen cut-offs; they are NOT from a reference and need review.
  * Anchorage polygons: 33 CFR 110.155 paragraphs (d)(1)-(d)(15) and (e)(1), coordinates
    copied verbatim. Two independent copies (Cornell LII and customsmobile.com, both
    accessed 2026-11-12) agreed character for character. Only Anchorage 20-F states a datum
    (NAD 83); the others are treated as NAD 83 / WGS84-equivalent at this scale (< 2 m),
    which must be confirmed against the current eCFR text.
  * Terminal approach and berth zones: carried over unchanged from v0.1.0-provisional.
    No authoritative terminal polygon was obtained. Still PROVISIONAL.

v0.1.0-provisional is not modified; the synthetic demo keeps using it.

Run:  uv run python scripts/build_cfr_geofences.py
"""

from __future__ import annotations

import json
from pathlib import Path

from shapely.geometry import Polygon

from portpulse.geography.cfr import parse_coordinates

VERSION = "v0.2.0-cfr"
CREATED = "2026-11-12"
ROOT = Path(__file__).resolve().parents[1]
SOURCES_CHECKED = ("https://www.law.cornell.edu/cfr/text/33/110.155 ; "
                   "https://www.customsmobile.com/regulations/33/110.155 (accessed 2026-11-12; texts agreed)")

COLREGS_80_165 = ("A line drawn from 40°34′56.600″ N., 073°45′17.200″ W. (East Rockaway Inlet Breakwater Light) "
                  "to 40°27′42.177″ N., 074°00′07.309″ W. (Sandy Hook Light).")

# Verbatim from 33 CFR 110.155. The "thence back to <first point>" closure is included.
ANCHORAGES = {
    "20-A": ("(d)(1)", "40°42′02.5″ N., 74°02′25.5″ W.; to 40°42′06.5″ N., 74°02′19.5″ W.; to 40°42′05.0″ N., 74°01′58.4″ W.; to 40°41′54.5″ N., 74°01′59.2″ W.; thence to 40°41′53.0″ N., 74°02′23.0″ W."),
    "20-B": ("(d)(2)", "40°41′47.0″ N., 74°02′31.5″ W.; to 40°41′42.0″ N., 74°01′02.0″ W.; to 40°41′35.3″ N., 74°02′04.2″ W., to 40°41′29.9″ N., 74°02′07.8″ W.; to 40°41′42.6″ N., 74°02′32.7″ W.; thence back to 40°41′47.0″ N., 74°02′31.5″ W."),
    "20-C": ("(d)(3)", "40°41′42.0″ N., 74°02′43.0″ W.; to 40°41′25.4″ N., 74°02′10.7″ W.; to 40°41′01.7″ N., 74°02′26.2″ W.; to 40°41′09.0″ N., 74°02′41.5″ W.; to 40°41′20.0″ N., 74°02′59.2″ W.; thence back to 40°41′42.0″ N., 74°02′43.0″ W."),
    "20-D": ("(d)(4)", "40°41′09.5″ N., 74°02′49.5″ W.; to 40°40′59.2″ N., 74°02′27.9″ W.; to 40°40′44.5″ N., 74°02′37.5″ W.; to 40°40′42.7″ N., 74°03′07.6″ W.; thence back to 40°41′09.5″ N., 74°02′49.5″ W."),
    "20-E": ("(d)(5)", "40°40′38.2″ N., 74°02′59.6″ W.; to 40°40′39.4″ N., 74°02′40.9″ W.; to 40°40′09.2″ N., 74°03′00.7″ W.; to 40°40′24.4″ N., 74°03′24.6″ W.; thence back to 40°40′38.2″ N., 74°02′59.6″ W."),
    "20-F": ("(d)(7)", "40°40′12.2″ N, 074°03′39.9″ W; thence to 40°39′53.9″ N, 074°03′09.6″ W; thence to 40°39′38.9″ N, 074°03′19.5″ W; thence to 40°39′53.5″ N, 074°03′53.7″ W"),
    "20-G": ("(d)(8)", "40°39′30.1″ N., 74°04′08.0″ W.; to 40°39′32.0″ N., 74°03′53.5″ W.; to 40°39′27.5″ N., 74°03′42.5″ W.; to 40°39′13.0″ N., 74°03′51.0″ W.; to 40°39′09.5″ N., 74°04′23.1″ W.; thence back to 40°39′30.1″ N., 74°04′08.0″ W."),
    "21-A": ("(d)(10)", "40°40′22.5″ N., 74°01′35.2″ W.; to 40°40′20.5″ N., 74°01′27.7″ W.; to 40°39′48.9″ N., 74°01′22.4″ W.; to 40°38′54.7″ N., 74°02′18.9″ W.; to 40°39′03.0″ N., 74°02′26.3″ W.; thence back to 40°40′22.5″ N., 74°01′35.2″ W."),
    "21-B": ("(d)(11)", "40°40′23.8″ N., 74°02′10.9″ W.; to 40°40′26.2″ N., 74°01′49.5″ W.; to 40°40′22.5″ N., 74°01′35.2″ W.; to 40°39′03.0″ N., 74°02′26.3″ W.; to 40°38′54.7″ N., 74°02′18.9″ W.; to 40°38′43.7″ N., 74°02′30.3″ W.; to 40°39′19.3″ N., 74°03′03.3″ W.; to 40°39′22.3″ N., 74°03′02.4″ W.; to 40°40′18.6″ N., 74°02′25.5″ W.; thence back to 40°40′23.8″ N., 74°02′10.9″ W."),
    "21-C": ("(d)(12)", "40°39′19.3″ N., 74°03′03.3″ W.; to 40°38′43.7″ N., 74°02′30.3″ W.; to 40°38′41.6″ N., 74°02′32.5″ W.; to 40°38′03.0″ N., 74°02′48.7″ W.; to 40°38′03.0″ N., 74°03′03.5″ W.; to 40°38′38.4″ N., 74°03′15.5″ W.; thence back to 40°39′19.3″ N., 74°03′03.3″ W."),
    "23-A": ("(d)(13)", "40°38′36.5″ N., 74°04′13.5″ W.; to 40°38′37.0″ N., 74°03′49.0″ W.; to 40°38′23.4″ N., 74°03′37.2″ W.; to 40°37′49.5″ N., 74°03′25.7″ W.; to 40°37′49.8″ N., 74°03′50.1″ W.; to 40°37′50.0″ N., 74°03′50.2″ W.; to 40°37′53.0″ N., 74°04′07.0″ W.; thence back to 40°38′36.5″ N., 74°04′13.5 W."),
    "23-B": ("(d)(14)", "40°37′49.8″ N., 74°03′50.1″ W.; to 40°37′49.5″ N., 74°03′25.7″ W.; to 40°37′27.0″ N., 74°03′18.1″ W.; to 40°37′23.0″ N., 74°03′59.0″ W.; to 40°37′30.0″ N., 74°04′04.0″ W.; to 40°37′37.5″ N., 74°03′46.0″ W.; thence back to 40°37′49.8″ N., 74°03′50.1″ W."),
    "24": ("(d)(15)", "40°37′23.0″ N., 74°03′59.0″ W.; to 40°37′27.0″ N., 74°03′18.1″ W.; to 40°36′40.1″ N., 74°03′02.2″ W.; to 40°36′25.5″ N., 74°02′56.4″ W.; to 40°36′21.0″ N., 74°03′11.0″ W.; to 40°36′25.0″ N., 74°03′17.5″ W.; thence back to 40°37′23.0″ N., 74°03′59.0″ W."),
    "25": ("(e)(1)", "40°35′58.2″ N., 74°02′18.4″ W.; to 40°36′12.0″ N., 74°01′29.0″ W.; to 40°36′03.0″ N., 74°00′52.5″ W., to 40°34′57.5″ N., 74°00′25.0″ W.; to 40°34′40.0″ N., 74°01′03.0″ W.; to 40°34′53.0″ N., 74°01′56.1″ W.; to 40°35′23.9″ N., 74°02′04.8″ W.; thence back to 40°35′58.2″ N., 74°02′18.4″ W."),
}
# The 23-A closing point lacks a seconds mark in the source ("74°04′13.5 W."); the parser
# accepts it and the value equals the opening point, so the ring closes as intended.

# Pragmatic closure of the harbour polygon: everything except the seaward edge is drawn over
# land or across a river mouth at a chosen cut-off. (lon, lat), clockwise from Sandy Hook.
CLOSURE = [
    (-74.100, 40.400),   # over Highlands NJ: keeps Sandy Hook Bay inside
    (-74.300, 40.440),   # over NJ land south of Raritan Bay
    (-74.300, 40.760),   # over NJ land west of Newark Bay / Arthur Kill (Raritan River cut-off)
    (-74.020, 40.760),   # Hudson River cut-off near Weehawken
    (-73.960, 40.760),   # East River cut-off near Queensboro Bridge
    (-73.940, 40.700),   # over Brooklyn
]


def feature(name, zone_type, terminal_id, purpose, source, review_status, coords, extra=None):
    props = {"name": name, "zone_type": zone_type, "terminal_id": terminal_id, "purpose": purpose,
             "source": source, "crs": "EPSG:4326", "version": VERSION, "review_status": review_status,
             "created": CREATED, "modified": CREATED, **(extra or {})}
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": coords}}


def main() -> None:
    (rockaway, sandy_hook) = parse_coordinates(COLREGS_80_165)
    ring = [sandy_hook, rockaway, CLOSURE[5], CLOSURE[4], CLOSURE[3], CLOSURE[2], CLOSURE[1], CLOSURE[0], sandy_hook]
    harbor = Polygon(ring)
    assert harbor.is_valid, "harbour polygon is invalid"
    features = [feature(
        "harbor_area", "harbor", None,
        "Harbour interior. Seaward edge = harbour-entry boundary = COLREGS demarcation line.",
        "Seaward edge: 33 CFR 80.165 (verbatim: " + COLREGS_80_165 + ") [80 FR 44280, 2015]. "
        "Other edges: pragmatic closures over land/river cut-offs (scripts/build_cfr_geofences.py CLOSURE).",
        "seaward_edge_authoritative_other_edges_provisional", [[list(p) for p in ring]],
        {"entry_line_reference": "33 CFR 80.165"})]
    anomalies = {}
    for num, (para, text) in ANCHORAGES.items():
        pts = parse_coordinates(text)
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        poly = Polygon(pts)
        status, note = "transcribed_two_sources_agree_unreviewed", ""
        if not poly.is_valid:
            status = "source_geometry_invalid"
            note = "polygon from the verbatim coordinates is self-intersecting; check the official text"
        # Vertex far outside the bounding box of the others: likely a typo in the source.
        lons = [p[0] for p in pts[:-1]]
        for i, x in enumerate(lons):
            others = lons[:i] + lons[i + 1:]
            if x > max(others) + 0.012 or x < min(others) - 0.012:
                status = "source_coordinate_suspect"
                note = (f"vertex {i + 1} longitude {x:.5f} lies >1 km outside the other vertices; "
                        "both copies of the regulation agree, so the anomaly is in the source text or "
                        "a genuine shape. Excluded from event detection until checked.")
        if note:
            anomalies[num] = note
        features.append(feature(
            f"anchorage_{num}", "anchorage" if status.startswith("transcribed") else "exclusion", None,
            f"Federal anchorage ground No. {num}. Occupancy while stationary = candidate anchorage episode.",
            f"33 CFR 110.155{para}, verbatim coordinates. Sources compared: {SOURCES_CHECKED}",
            status, [[list(p) for p in pts]], {"cfr_paragraph": f"110.155{para}", "cfr_text": text,
                                                 **({"anomaly": note} if note else {})}))
    old = json.loads((ROOT / "geofences/versions/v0.1.0-provisional.geojson").read_text())
    for f in old["features"]:
        if f["properties"]["zone_type"] in ("terminal_approach", "terminal_berth"):
            p = dict(f["properties"])
            p.update(version=VERSION, modified=CREATED, carried_over_from="v0.1.0-provisional",
                     review_status="provisional_unreviewed")
            features.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    for f in features[1:]:
        poly = Polygon(f["geometry"]["coordinates"][0])
        assert harbor.contains(poly), f"{f['properties']['name']} is not inside the harbour polygon"
    out = ROOT / "geofences" / "versions" / f"{VERSION}.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": VERSION, "features": features}, indent=1,
                              ensure_ascii=False))
    print(f"wrote {out.relative_to(ROOT)}: {len(features)} features; anomalies: {anomalies or 'none'}")


if __name__ == "__main__":
    main()
