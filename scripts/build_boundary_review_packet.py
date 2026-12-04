"""Boundary-by-boundary review packet for the FROZEN terminal geofences v0.4.0-enc.

    uv run python scripts/build_boundary_review_packet.py

Geography only: reads the frozen GeoJSON, the USACE dock records, the NOAA ENC cells and the
data-source register. No AIS is read, nothing in geofences/ is written, and the earlier
review atlas files are left as they are. Output: reports/research/geofence_review/boundary_review_packet.csv
(one row per terminal berth zone; reviewer columns blank).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import shapely
import yaml
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_enc_terminal_geofences import ENC_DIR, USACE, container_records, to_m  # noqa: E402

from portpulse.geography.enc import cells, read_layer  # noqa: E402

GEOFENCE = ROOT / "geofences/versions/v0.4.0-enc.geojson"
OUT = ROOT / "reports/research/geofence_review"
REVIEW_COLUMNS = ["human_review_status", "reviewer_name", "reviewer_affiliation", "review_date", "boundary_judgement",
                  "reference_used", "reference_version_date", "missing_berths", "extra_area", "reviewer_notes"]


def representation(construction: str) -> tuple[str, str]:
    if construction.startswith("ENC BERTHS"):
        return ("berth_point_buffer_approximation",
                "charted berth points buffered 250 m: approximates the water alongside the named berths plus quay "
                "apron and some land; not a surveyed berth polygon")
    if "quay" in construction:
        return ("waterfront_line_buffer_approximation",
                "charted quay/wharf/pier lines inside the facility disc buffered 250 m: terminal waterfront, "
                "not individual berths")
    return ("disc_approximation", "circle around the USACE facility point: coarse approximation")


def main() -> None:
    geo = json.loads(GEOFENCE.read_text())
    sha = hashlib.sha256(GEOFENCE.read_bytes()).hexdigest()
    reg = yaml.safe_load((ROOT / "configs/data_sources.yml").read_text())
    enc_meta = next(s for s in reg["sources"] if "ENC" in s["name"])
    cell_info = {c["cell"]: f"{c['cell']} ed. {c['edition']} upd. {c['update']} ({c['issue_date']})"
                 for c in enc_meta["cells_used"]}
    usace_meta = json.loads((USACE.parent / (USACE.name + ".provenance.json")).read_text())
    usace = json.loads(USACE.read_text())
    used = {f["properties"]["NAV_UNIT_ID"] for f in container_records(usace)}
    enc = cells(ENC_DIR)
    berths = pd.concat([read_layer(c, "BERTHS") for c in enc], ignore_index=True)
    quays = pd.concat([read_layer(c, "SLCONS") for c in enc], ignore_index=True)
    quays = quays[pd.to_numeric(quays["CATSLC"], errors="coerce").isin({4, 6, 15, 16})]
    zones = [(f["properties"], shape(f["geometry"])) for f in geo["features"]]
    berth_zones = [(p, g) for p, g in zones if p["zone_type"] == "terminal_berth"]
    approach = {p["usace_nav_unit_id"]: g for p, g in zones if p["zone_type"] == "terminal_approach"}
    anchorages = [(p, g) for p, g in zones if p["zone_type"] == "anchorage"]
    union = shapely.union_all([g for _, g in berth_zones])
    rows = []
    for p, g in berth_zones:
        nid = p["usace_nav_unit_id"]
        cen = g.centroid
        minx, miny, maxx, maxy = g.bounds
        rep_class, rep_text = representation(p["construction"])
        contributing = sorted({c for c, geom in zip(berths["cell"], berths["geometry"], strict=True)
                               if geom is not None and geom.intersects(g)}
                              | {c for c, geom in zip(quays["cell"], quays["geometry"], strict=True)
                                 if geom is not None and geom.intersects(g)})
        others = sorted(q["name"] for q, h in berth_zones if q["name"] != p["name"] and h.intersects(g))
        inside_usace = [f["properties"] for f in usace["features"]
                        if f["properties"]["NAV_UNIT_ID"] not in used and g.contains(Point(f["geometry"]["coordinates"]))]
        matched = set(p["enc_berths_matched"])
        inside_enc = sorted({str(b.OBJNAM).strip() for b in berths.itertuples()
                             if b.geometry is not None and g.contains(b.geometry.centroid)
                             and str(b.OBJNAM).strip() not in matched})
        near_enc = sorted({str(b.OBJNAM).strip() for b in berths.itertuples()      # outside EVERY container zone
                           if b.geometry is not None and not union.contains(b.geometry.centroid)
                           and 0 < to_m(b.geometry).distance(to_m(g)) <= 500})
        appr = approach.get(nid)
        appr_anch = sorted(a["name"] for a, h in anchorages if appr is not None and h.intersects(appr))
        limits = ["boundaries are unreviewed approximations; arrival time is when a stopped vessel is first inside "
                  "the polygon, not first line ashore"]
        if inside_usace or inside_enc:
            limits.append(f"{len(inside_usace)} non-container USACE record(s) and {len(inside_enc)} unmatched charted "
                          "berth(s) lie inside: a stopped non-container ship there is assigned to this terminal "
                          "(vessel verification must exclude it)")
        if near_enc:
            limits.append(f"charted berths within 500 m but outside every container zone ({', '.join(near_enc[:12])}): "
                          "ships stopped there produce no terminal arrival")
        if others:
            limits.append("overlaps other container zones of the same terminal; berth-level assignment is not resolved")
        if appr_anch:
            limits.append(f"approach zone overlaps anchorage(s) {', '.join(appr_anch)}: approach/anchorage states may alternate")
        rows.append({
            "zone_name": p["name"], "terminal_id": p["terminal_id"], "terminal_name_usace": p["usace_name"],
            "usace_nav_unit_id": nid, "usace_purpose": p["usace_purpose"],
            "centroid_lon": round(cen.x, 5), "centroid_lat": round(cen.y, 5),
            "bbox_lon_min": round(minx, 5), "bbox_lat_min": round(miny, 5), "bbox_lon_max": round(maxx, 5),
            "bbox_lat_max": round(maxy, 5), "berth_zone_area_km2": round(to_m(g).area / 1e6, 3),
            "approach_zone_area_km2": round(to_m(appr).area / 1e6, 3) if appr is not None else "",
            "source_datasets": f"USACE NDC Docks, port 398, record {nid}; NOAA ENC S-57 BERTHS and SLCONS",
            "source_versions_dates": (f"USACE layer dataLastEditDate {pd.Timestamp(usace_meta['editingInfo']['dataLastEditDate'], unit='ms').date()}, "
                                      f"retrieved {usace_meta['retrieved_utc'][:10]}, sha256 {usace_meta['sha256'][:12]}…; "
                                      + "; ".join(cell_info.get(c, c) for c in contributing)),
            "construction_rule": p["construction"], "enc_berths_matched": ";".join(p["enc_berths_matched"]),
            "representation_class": rep_class, "representation": rep_text,
            "overlapping_container_zones": ";".join(others),
            "non_container_usace_records_inside": "; ".join(f"{q['NAV_UNIT_ID']} {q['NAV_UNIT_NAME']}" for q in inside_usace),
            "charted_berths_inside_not_named_by_record": ";".join(inside_enc),
            "approach_overlaps_anchorages": ";".join(appr_anch),
            "expected_detection_limitations": " | ".join(limits),
            "geofence_version": "v0.4.0-enc (frozen)", "geofence_sha256": sha,
            **dict.fromkeys(REVIEW_COLUMNS, ""), })
    out = pd.DataFrame(rows)
    out["human_review_status"] = "unreviewed"
    out.to_csv(OUT / "boundary_review_packet.csv", index=False)
    print(out[["zone_name", "representation_class", "berth_zone_area_km2"]].to_string(index=False))


if __name__ == "__main__":
    main()
