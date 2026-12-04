"""Reviewable atlas of the FROZEN terminal geofences v0.4.0-enc.

Inputs are geography only: the frozen v0.4.0 GeoJSON, the USACE dock records and the NOAA ENC
cells used to build it. **No AIS is read**, so nothing here can tune a boundary to the reserved
validation trajectories. Nothing is written to geofences/.

Outputs (reports/research/geofence_review/):
  atlas_<view>.png            one map per terminal view, with provenance in the caption
  terminal_zone_review.csv    one row per berth zone; reviewer columns blank
  ambiguous_facilities.csv    USACE records and charted berths near a container zone that the
                              construction rule did NOT use (or used only partly)
  README.md                   provenance, limitations and how to review

    uv run python scripts/build_geofence_review_atlas.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402
from shapely.geometry import Point, shape  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_enc_terminal_geofences import (  # noqa: E402
    APPROACH_EXTRA_M,
    BUFFER_M,
    ENC_DIR,
    MATCH_RADIUS_M,
    USACE,
    container_records,
    to_m,
)

from portpulse.geography.enc import cells, read_layer  # noqa: E402

GEOFENCE = ROOT / "geofences/versions/v0.4.0-enc.geojson"
OUT = ROOT / "reports/research/geofence_review"
NEAR_M = 1000.0          # "near a container zone" for the ambiguity list
# One map per view; the extent is the bounding box of the view's berth zones plus a margin
# (geometry only, never AIS).
VIEWS = {
    "port_newark": lambda p: "PORT NEWARK" in p["usace_name"].upper(),
    "port_elizabeth": lambda p: p["terminal_id"] == "newark_elizabeth" and "PORT NEWARK" not in p["usace_name"].upper(),
    "bayonne": lambda p: p["terminal_id"] == "bayonne",
    "howland_hook": lambda p: p["terminal_id"] == "howland_hook",
    "red_hook": lambda p: p["terminal_id"] == "red_hook",
    "other_0QFR": lambda p: p["terminal_id"] == "other_0QFR",
}
MARGIN_DEG = 0.006
REVIEW_COLUMNS = ["reviewer_name", "reviewer_affiliation", "review_date", "boundary_judgement",
                  "missing_berths", "extra_area", "evidence_used", "reviewer_notes"]
BOUNDARY_JUDGEMENTS = ("accept", "adjust_needed", "reject", "unsure")


def _parts(g):
    return list(getattr(g, "geoms", [g]))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    geo = json.loads(GEOFENCE.read_text())
    sha = hashlib.sha256(GEOFENCE.read_bytes()).hexdigest()
    zones = [(f["properties"], shape(f["geometry"])) for f in geo["features"]]
    berth_zones = [(p, g) for p, g in zones if p["zone_type"] == "terminal_berth"]
    approach = {p["usace_nav_unit_id"]: g for p, g in zones if p["zone_type"] == "terminal_approach"}
    harbor = next(g for p, g in zones if p["zone_type"] == "harbor")
    usace = json.loads(USACE.read_text())
    used_ids = {f["properties"]["NAV_UNIT_ID"] for f in container_records(usace)}
    enc = cells(ENC_DIR)
    berths = pd.concat([read_layer(c, "BERTHS") for c in enc], ignore_index=True)
    quays = pd.concat([read_layer(c, "SLCONS") for c in enc], ignore_index=True)
    quays = quays[pd.to_numeric(quays["CATSLC"], errors="coerce").isin({4, 6, 15, 16})]

    # Zone review table.
    rows = []
    for p, g in berth_zones:
        rows.append({"zone_name": p["name"], "terminal_id": p["terminal_id"], "usace_nav_unit_id": p["usace_nav_unit_id"],
                     "usace_name": p["usace_name"], "usace_purpose": p["usace_purpose"],
                     "berth_ids_parsed": ";".join(p["berth_ids_parsed"]),
                     "enc_berths_matched": ";".join(p["enc_berths_matched"]), "construction": p["construction"],
                     "area_km2": round(to_m(g).area / 1e6, 3), "review_status": p["review_status"],
                     "limitations": p["limitations"],
                     "atlas_view": next((v for v, sel in VIEWS.items() if sel(p)), ""),
                     **dict.fromkeys(REVIEW_COLUMNS, "")})
    zone_table = pd.DataFrame(rows)
    zone_table.to_csv(OUT / "terminal_zone_review.csv", index=False)

    # Ambiguous facilities: USACE records not used by the rule, and charted berths not matched,
    # within NEAR_M of any container berth zone.
    union_m = shapely.union_all([to_m(g) for _, g in berth_zones])
    amb = []
    for f in usace["features"]:
        q = f["properties"]
        if q["NAV_UNIT_ID"] in used_ids:
            continue
        pt = Point(f["geometry"]["coordinates"])
        d = to_m(pt).distance(union_m)
        if d <= NEAR_M:
            amb.append({"kind": "usace_record_not_container", "id": q["NAV_UNIT_ID"], "name": q["NAV_UNIT_NAME"],
                        "purpose": q["PURPOSE"], "operators": q["OPERATORS"], "lon": pt.x, "lat": pt.y,
                        "distance_to_container_zone_m": round(d), "inside_container_zone": d == 0})
    matched = {b for p, _ in berth_zones for b in p["enc_berths_matched"]}
    for b in berths.itertuples():
        if b.geometry is None:
            continue
        d = to_m(b.geometry).distance(union_m)
        name = str(b.OBJNAM).strip()
        if d <= NEAR_M and name not in matched:
            c = b.geometry.centroid
            amb.append({"kind": "enc_berth_not_matched", "id": f"{b.cell}:{name}", "name": name, "purpose": "",
                        "operators": "", "lon": c.x, "lat": c.y, "distance_to_container_zone_m": round(d),
                        "inside_container_zone": d == 0})
    amb_df = pd.DataFrame(amb).drop_duplicates(subset=["kind", "name", "lon", "lat"]).sort_values(
        ["inside_container_zone", "distance_to_container_zone_m"], ascending=[False, True])
    amb_df["reviewer_decision"] = ""          # e.g. include / exclude / unsure, filled by a person
    amb_df["reviewer_notes"] = ""
    amb_df.to_csv(OUT / "ambiguous_facilities.csv", index=False)

    # Maps.
    for view, sel in VIEWS.items():
        mine = [g for p, g in berth_zones if sel(p)]
        minx, miny, maxx, maxy = shapely.union_all(mine).bounds
        w, e, s, n = minx - MARGIN_DEG, maxx + MARGIN_DEG, miny - MARGIN_DEG, maxy + MARGIN_DEG
        box = shapely.box(w, s, e, n)
        fig, ax = plt.subplots(figsize=(10, 8.5))
        for part in _parts(harbor.intersection(box)):
            if part.geom_type == "Polygon":
                ax.plot(*part.exterior.xy, color="#999999", lw=0.6, ls="--")
        for g in quays["geometry"]:
            if g is not None and g.intersects(box):
                for part in _parts(g.boundary if g.geom_type == "Polygon" else g):
                    if part.geom_type in ("LineString", "LinearRing"):
                        ax.plot(*part.xy, color="#444444", lw=0.7)
        for p, g in berth_zones:
            if not g.intersects(box):
                continue
            a = approach.get(p["usace_nav_unit_id"])
            for part in _parts(a) if a is not None else []:
                ax.plot(*part.exterior.xy, color="#e6ab02", lw=0.8, ls=":")
            for part in _parts(g):
                ax.fill(*part.exterior.xy, color="#d95f02", alpha=0.18)
                ax.plot(*part.exterior.xy, color="#d95f02", lw=1.2)
            c = g.representative_point()
            ax.annotate(f"{p['usace_nav_unit_id']}\n{', '.join(p['enc_berths_matched']) or 'quay-line fallback'}",
                        (c.x, c.y), fontsize=6.5, color="#a6410a", ha="center")
        for b in berths.itertuples():
            if b.geometry is not None and b.geometry.intersects(box):
                c = b.geometry.centroid
                hit = str(b.OBJNAM).strip() in matched
                ax.plot(c.x, c.y, marker="o", ms=3, color="#1b9e77" if hit else "#7570b3")
                ax.annotate(str(b.OBJNAM).strip(), (c.x, c.y), fontsize=5.5, xytext=(2, 2), textcoords="offset points",
                            color="#1b9e77" if hit else "#7570b3")
        for f in usace["features"]:
            x, y = f["geometry"]["coordinates"]
            if w <= x <= e and s <= y <= n:
                used = f["properties"]["NAV_UNIT_ID"] in used_ids
                ax.plot(x, y, marker="*" if used else "x", ms=9 if used else 5, color="black" if used else "#e7298a")
        ax.set_xlim(w, e)
        ax.set_ylim(s, n)
        ax.set_aspect(1 / 0.76)
        ax.set_title(f"Geofence v0.4.0-enc (FROZEN, unreviewed) — {view}", fontsize=10)
        ax.set_xlabel("longitude")
        ax.set_ylabel("latitude")
        caption = (f"Orange fill: berth zone = matched ENC BERTHS (green) buffered {BUFFER_M:.0f} m, or ENC quay lines "
                   f"(dark) inside the v0.3.0 disc buffered {BUFFER_M:.0f} m. Yellow dotted: approach = berth + "
                   f"{APPROACH_EXTRA_M:.0f} m. Black star: USACE record with 'containerized' purpose (used). Pink x: other "
                   f"USACE record (not used). Purple: charted berth not matched (match radius {MATCH_RADIUS_M:.0f} m). "
                   f"Sources: USACE NDC Docks (port 398, sha {hashlib.sha256(USACE.read_bytes()).hexdigest()[:12]}), "
                   f"NOAA ENC US5NYC cells. Geofence sha {sha[:12]}. No AIS used.")
        fig.text(0.01, 0.005, caption, fontsize=6, wrap=True, va="bottom")
        fig.tight_layout(rect=(0, 0.06, 1, 1))
        fig.savefig(OUT / f"atlas_{view}.png", dpi=150)
        plt.close(fig)
    print(f"{len(zone_table)} berth zones; {len(amb_df)} ambiguous facilities "
          f"({int(amb_df['inside_container_zone'].sum())} inside a zone); maps: {len(VIEWS)}")


if __name__ == "__main__":
    main()
