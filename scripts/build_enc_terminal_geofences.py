"""Write geofence version v0.4.0-enc: terminal zones from USACE container records matched to
NOAA ENC charted berths and quay lines.

Inputs (downloaded by machine; provenance in configs/data_sources.yml):
  * data/raw/geography/usace/docks_port398.geojson  USACE dock records, PORT = 398 (all 523)
  * data/raw/geography/enc/US5NYC??/                  NOAA ENC harbour cells (1:12,000)
  * geofences/versions/v0.3.0-usace.geojson          harbour polygon, entry line, anchorages

Construction rule, fixed in this file BEFORE any comparison with AIS (no trajectory is read):
  1. Container facility = USACE record whose FULL PURPOSE text contains "containerized".
  2. Parse berth/pier identifiers from the USACE name ("BERTHS NOS. 88,90 AND 92", "BERTH NO 70",
     "NO. 51", "PIER NO 9A", "BERTHS NO 1 & 2"). Match ENC BERTHS points whose OBJNAM equals an
     identifier ("88", or "Pier 9A"/"9A") within MATCH_RADIUS_M of the USACE point.
  3. Berth zone = union of BUFFER_M geodesic buffers around the matched charted berth points.
  4. If nothing matches: buffer by BUFFER_M the ENC quay/wharf/pier lines (S-57 SLCONS with CATSLC
     4, 6, 15, 16) that lie inside the record's v0.3.0 disc; if there are none, keep that disc.
  5. Approach zone = berth zone + APPROACH_EXTRA_M, clipped to the harbour polygon.
  6. terminal_id from keywords in the USACE name (TERMINAL_KEYWORDS), else "other_<NAV_UNIT_ID>".
BUFFER_M = 250 m is v0.3.0's pre-existing minimum radius, re-used so that this version adds no
new free parameter. Zones are built in a local azimuthal-equidistant projection (metres).

v0.1.0, v0.2.0 and v0.3.0 are not modified.
Run:  uv run python scripts/build_enc_terminal_geofences.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import unary_union

from portpulse.geography.enc import cells, read_layer

VERSION = "v0.4.0-enc"
CREATED = "2026-11-12"
ROOT = Path(__file__).resolve().parents[1]
USACE = ROOT / "data/raw/geography/usace/docks_port398.geojson"
ENC_DIR = ROOT / "data/raw/geography/enc"
BASE = ROOT / "geofences/versions/v0.3.0-usace.geojson"
BUFFER_M, APPROACH_EXTRA_M, MATCH_RADIUS_M, MIN_DISC_M = 250.0, 1000.0, 3000.0, 250.0
QUAY_CATSLC = {4, 6, 15, 16}
TERMINAL_KEYWORDS = [("PORT ELIZABETH", "newark_elizabeth"), ("PORT NEWARK", "newark_elizabeth"),
                     ("GLOBAL TERMINAL", "bayonne"), ("HOWLAND HOOK", "howland_hook"), ("RED HOOK", "red_hook")]

_to_m = Transformer.from_crs("EPSG:4326", "+proj=aeqd +lat_0=40.66 +lon_0=-74.08 +datum=WGS84 +units=m", always_xy=True)
_to_ll = Transformer.from_crs(_to_m.target_crs, "EPSG:4326", always_xy=True)


def _apply(t: Transformer, g):
    return shapely.transform(g, lambda c: np.column_stack(t.transform(c[:, 0], c[:, 1])))


def to_m(g):
    return _apply(_to_m, g)


def to_ll(g):
    return _apply(_to_ll, g)


def container_records(usace: dict) -> list[dict]:
    return [f for f in usace["features"] if "containerized" in (f["properties"]["PURPOSE"] or "").lower()]


def berth_ids(name: str) -> list[str]:
    """Berth/pier identifiers named in a USACE facility name."""
    n = name.upper()
    m = re.search(r"\bPIER\s+NO\.?\s*([0-9]+[A-Z]?)", n)
    if m:
        return [f"Pier {m.group(1)}", m.group(1)]
    m = re.search(r"\b(?:BERTHS?\s+NOS?\.?|NO\.)\s*([0-9][0-9A-Z,&\s]*(?:AND\s+[0-9]+[A-Z]?)?)", n)
    if not m:
        return []
    return re.findall(r"[0-9]+[A-Z]?", m.group(1))


def terminal_of(name: str, nav_unit_id: str) -> str:
    for kw, tid in TERMINAL_KEYWORDS:
        if kw in name.upper():
            return tid
    return f"other_{nav_unit_id}"


def v030_radius(berthing_total) -> float:
    try:
        return max(MIN_DISC_M, 0.5 * float(berthing_total) * 0.3048)
    except (TypeError, ValueError):
        return MIN_DISC_M


def build() -> tuple[list[dict], pd.DataFrame]:
    usace = json.loads(USACE.read_text())
    enc_cells = cells(ENC_DIR)
    berths = pd.concat([read_layer(c, "BERTHS") for c in enc_cells], ignore_index=True)
    quays = pd.concat([read_layer(c, "SLCONS") for c in enc_cells], ignore_index=True)
    quays = quays[pd.to_numeric(quays["CATSLC"], errors="coerce").isin(QUAY_CATSLC)]
    quay_lines = [g.boundary if g.geom_type == "Polygon" else g for g in quays["geometry"] if g is not None]
    quay_m = unary_union([to_m(g) for g in quay_lines if g.geom_type in ("LineString", "MultiLineString", "LinearRing")])
    base = json.loads(BASE.read_text())
    harbor_ll = shape(next(f for f in base["features"] if f["properties"]["zone_type"] == "harbor")["geometry"])
    harbor_m = to_m(harbor_ll)
    features = [{**f, "properties": {**f["properties"], "version": VERSION, "modified": CREATED,
                                     "carried_over_from": "v0.3.0-usace"}}
                for f in base["features"] if f["properties"]["zone_type"] in ("harbor", "anchorage", "exclusion")]
    log = []
    for rec in container_records(usace):
        p = rec["properties"]
        nid, name = p["NAV_UNIT_ID"], p["NAV_UNIT_NAME"]
        pt_m = to_m(Point(rec["geometry"]["coordinates"]))
        ids = berth_ids(name)
        near = berths[[to_m(g).distance(pt_m) <= MATCH_RADIUS_M for g in berths["geometry"]]]
        matched = near[near["OBJNAM"].astype(str).str.strip().isin(ids)]
        if len(matched):
            zone_m = unary_union([to_m(g).buffer(BUFFER_M, 64) for g in matched["geometry"]])
            method = f"ENC BERTHS {sorted(set(matched['OBJNAM']))} ({', '.join(sorted(set(matched['cell'])))}) buffered {BUFFER_M:.0f} m"
        else:
            disc = pt_m.buffer(v030_radius(p["BERTHING_TOTAL"]), 64)
            local = quay_m.intersection(disc) if not quay_m.is_empty else quay_m
            if not local.is_empty and local.length > 0:
                zone_m = local.buffer(BUFFER_M, 64)
                method = f"no charted berth matched {ids or '(no id in name)'}; ENC quay/wharf/pier lines inside the v0.3.0 disc buffered {BUFFER_M:.0f} m"
            else:
                zone_m = disc
                method = "no charted berth or quay line found; v0.3.0 disc kept"
        zone_m = zone_m.intersection(harbor_m)
        approach_m = zone_m.buffer(APPROACH_EXTRA_M, 64).intersection(harbor_m)
        tid = terminal_of(name, nid)
        common = {"terminal_id": tid, "crs": "EPSG:4326", "version": VERSION, "created": CREATED, "modified": CREATED,
                  "review_status": "derived_from_authoritative_sources_unreviewed", "usace_nav_unit_id": nid,
                  "usace_name": name, "usace_purpose": p["PURPOSE"], "berth_ids_parsed": ids,
                  "enc_berths_matched": sorted(set(matched["OBJNAM"].astype(str))) if len(matched) else [],
                  "construction": method,
                  "source": "USACE NDC dock record (data/raw/geography/usace/docks_port398.geojson) + NOAA ENC "
                            "US5NYC?? harbour cells (S-57 BERTHS, SLCONS)",
                  "limitations": "unreviewed; USACE operator/service fields outdated; buffers include land; "
                                 "berth numbering as charted on the download date"}
        for kind, g in (("terminal_berth", zone_m), ("terminal_approach", approach_m)):
            g_ll = shapely.make_valid(to_ll(g))
            if g_ll.geom_type == "MultiPolygon":
                g_ll = max(g_ll.geoms, key=lambda x: x.area) if kind == "terminal_approach" else g_ll
            features.append({"type": "Feature", "properties": {"name": f"{kind.split('_')[1]}_{tid}_{nid}",
                             "zone_type": kind, "purpose": f"{kind.replace('_', ' ')} of a documented container facility",
                             **common}, "geometry": shapely.geometry.mapping(g_ll)})
        log.append({"nav_unit_id": nid, "terminal_id": tid, "berth_ids_parsed": ids,
                    "enc_berths_matched": common["enc_berths_matched"], "method": method,
                    "berth_zone_area_km2": round(zone_m.area / 1e6, 3)})
    return features, pd.DataFrame(log)


def main() -> None:
    features, log = build()
    out = ROOT / "geofences" / "versions" / f"{VERSION}.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": VERSION, "features": features}, indent=1,
                              ensure_ascii=False, default=list))
    log.to_csv(ROOT / "geofences" / f"{VERSION}_construction_log.csv", index=False)
    print(log.to_string(index=False))
    print(f"wrote {out.relative_to(ROOT)} ({len(features)} features)")


if __name__ == "__main__":
    main()
