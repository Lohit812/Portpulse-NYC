"""Build the self-contained interactive HTML explorer of PortPulse NYC v1.0.

    uv run python scripts/build_html_view.py

Reads only saved outputs (geofence v0.4.0-enc, NOAA ENC land, processed 2023 windows, saved
reports) and writes reports/html_view/portpulse_nyc_explorer.html: app/html_view/template.html
with the data embedded as JSON. Vessel names, MMSIs and IMOs are not embedded.
"""

from __future__ import annotations

import base64
import glob
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyogrio
import shapely

from portpulse.config import REPO_ROOT, load_config

OUT = REPO_ROOT / "reports/html_view"
TEMPLATE = REPO_ROOT / "app/html_view/template.html"
BBOX = (-74.35, 40.30, -73.55, 40.80)
R = REPO_ROOT / "reports/research"


def rings(geom, tol, nd=5):
    geom = shapely.simplify(geom, tol, preserve_topology=True)
    out = []
    for g in getattr(geom, "geoms", [geom]):
        if g.is_empty:
            continue
        if g.geom_type == "Polygon":
            for r in [g.exterior, *g.interiors]:            # holes kept: drawn with the even-odd rule
                out.append([[round(x, nd), round(y, nd)] for x, y in r.coords])
        elif g.geom_type == "LineString":
            out.append([[round(x, nd), round(y, nd)] for x, y in g.coords])
    return out


def land() -> list:
    polys = []
    for f in sorted(glob.glob(str(REPO_ROOT / "data/raw/geography/enc/**/*.000"), recursive=True)):
        df = pyogrio.raw.read(f, layer="LNDARE")
        polys += [g for g in shapely.from_wkb(df[2]) if g is not None and g.geom_type in ("Polygon", "MultiPolygon")]
    u = shapely.union_all(polys).buffer(0)
    return rings(u, 0.00025)


def zones() -> dict:
    g = json.loads((REPO_ROOT / "geofences/versions/v0.4.0-enc.geojson").read_text())
    out = {"harbor": [], "anchorage": [], "terminal_berth": [], "terminal_approach": []}
    names = {"newark_elizabeth": "Port Newark–Elizabeth", "bayonne": "Bayonne (GCT)", "howland_hook": "Howland Hook (GCT Staten Is.)",
             "red_hook": "Red Hook (Brooklyn)", "other_0QFR": "Ship-repair facility"}
    for f in g["features"]:
        p, t = f["properties"], f["properties"]["zone_type"]
        if t not in out:
            continue
        geom = shapely.geometry.shape(f["geometry"])
        out[t].append({"name": p.get("name"), "terminal": p.get("terminal_id"),
                       "label": names.get(p.get("terminal_id") or "", p.get("name")),
                       "rings": rings(geom, 0.0002 if t != "harbor" else 0.0006)})
    return out


def density() -> dict:
    """One week (§10 test block B5, 14-20 Nov 2023) of all AIS positions, binned and log-scaled."""
    files = sorted(glob.glob(str(REPO_ROOT / "data/raw/ais/clipped_2023_blocks/B5/*.csv")))
    W, H = 640, 400
    x0, y0, x1, y1 = BBOX
    q = f"""SELECT CAST(FLOOR((TRY_CAST(LON AS DOUBLE)-({x0}))/{(x1-x0)/W}) AS INT) AS i,
                   CAST(FLOOR((({y1})-TRY_CAST(LAT AS DOUBLE))/{(y1-y0)/H}) AS INT) AS j, count(*) n
            FROM read_csv([{', '.join(repr(f) for f in files)}], all_varchar=true, header=true)
            GROUP BY 1,2"""
    d = duckdb.sql(q).df().dropna()
    d = d[(d.i >= 0) & (d.i < W) & (d.j >= 0) & (d.j < H)]
    grid = np.zeros((H, W), dtype=float)
    grid[d.j.astype(int), d.i.astype(int)] = d.n
    v = np.log1p(grid)
    v = np.clip(v / np.quantile(v[v > 0], 0.995), 0, 1)
    u8 = (v * 255).astype(np.uint8)
    return {"w": W, "h": H, "b64": base64.b64encode(u8.tobytes()).decode(), "rows": int(grid.sum()),
            "days": [Path(f).stem.replace("ais-", "") for f in files]}


JOURNEYS = [
    ("B1", "V1c957202c9dc", "direct", "A typical direct call",
     "Crosses the entry line, follows the channels under the Verrazzano Bridge and through Kill Van Kull, and berths at Port Newark–Elizabeth about 2.3 hours later."),
    ("B2", "V51698eadec5f", "offshore", "Waited offshore, then a normal transit",
     "Sat almost motionless for about 21 hours outside the entry line, then made an ordinary 2.3-hour transit. The waiting happened before the measured clock started."),
    ("B2", "Vea4f68d814fc", "anchorage", "Stopped at a harbour anchorage",
     "One of only 4 container visits in 257 that anchored inside the harbour. The anchorage stop stretches its elapsed time to about 5.7 hours."),
    ("B2", "Vd1f3a8adcd35", "redhook", "A short run to Brooklyn",
     "Red Hook is the closest container terminal to the entrance, so the transit is shorter (about 1.6 hours); the stay at the berth lasted about 50 hours."),
]


def journeys() -> list:
    out = []
    for block, vid, key, title, blurb in JOURNEYS:
        cfg = load_config(f"configs/research_2023_blocks/{block}.yaml")
        v = pd.read_parquet(cfg.out("processed", "visits.parquet")).set_index("visit_id").loc[vid]
        ev = pd.read_parquet(cfg.out("processed", "events.parquet"))
        ev = ev[ev["visit_id"] == vid].sort_values("estimated_timestamp_utc")
        tr = pd.read_parquet(cfg.out("processed", "ais_states.parquet"),
                             columns=["vessel_identifier", "timestamp_utc", "longitude", "latitude", "speed_knots", "state"])
        t0 = v["entry_utc"] - pd.Timedelta(hours=26)
        t1 = (v["exit_utc"] if pd.notna(v["exit_utc"]) else v["berth_departure_utc"]) + pd.Timedelta(hours=1)
        s = tr[(tr["vessel_identifier"] == v["vessel_identifier"]) & tr["timestamp_utc"].between(t0, t1)].sort_values("timestamp_utc")
        keep = (s["timestamp_utc"].diff().dt.total_seconds().fillna(1e9).cumsum() // 120).diff().fillna(1).ne(0) \
            | s["state"].ne(s["state"].shift())
        s = s[keep]
        base = s["timestamp_utc"].iloc[0]
        st_codes = {k: i for i, k in enumerate(["OUTSIDE_HARBOR", "HARBOR_TRANSIT", "ANCHORAGE_CANDIDATE", "ANCHORAGE_CONFIRMED",
                                                "TERMINAL_APPROACH", "BERTH_CANDIDATE", "BERTH_CONFIRMED", "DEPARTED"])}
        pts = [[round((t - base).total_seconds() / 60, 1), round(x, 5), round(y, 5), round(float(sp), 1) if pd.notna(sp) else None,
                st_codes.get(stt, 0)] for t, x, y, sp, stt in s[["timestamp_utc", "longitude", "latitude", "speed_knots", "state"]].itertuples(index=False)]
        events = [{"type": e.event_type, "t": round((e.estimated_timestamp_utc - base).total_seconds() / 60, 1),
                   "lo": round((e.earliest_plausible_timestamp_utc - base).total_seconds() / 60, 1),
                   "hi": round((e.latest_plausible_timestamp_utc - base).total_seconds() / 60, 1),
                   "avail": round((e.available_time_utc - base).total_seconds() / 60, 1),
                   "zone": e.zone_name or "", "utc": e.estimated_timestamp_utc.strftime("%Y-%m-%d %H:%M UTC")}
                  for e in ev.itertuples()]
        out.append({"key": key, "title": title, "blurb": blurb, "block": block, "start_utc": base.isoformat(),
                    "terminal": v["terminal_id"], "elapsed_h": round(float(v["pre_terminal_elapsed_hours"]), 2),
                    "dwell_h": round(float(v["berth_occupancy_hours_inferred"]), 1),
                    "anchorage_h": round(float(v["anchorage_hours_inferred"] or 0), 2),
                    "points": pts, "events": events, "states": list(st_codes)})
    return out


def stats() -> dict:
    tf = json.loads((R / "target_feasibility/target_feasibility_summary.json").read_text())
    gv = pd.read_csv(R / "target_feasibility/government_container_visits.csv")
    el = gv[gv["proxy_exclusion_reason"].isna()]
    ex = json.loads((R / "expansion_2023/model/expansion_model_summary.json").read_text())
    dw = json.loads((R / "dwell_2023/dwell_summary.json").read_text())
    evs = pd.read_parquet(R / "dwell_2023/evaluation_stays.parquet")
    occ = pd.read_csv(R / "dwell_2023/hourly_occupancy.csv", parse_dates=[0], index_col=0)
    keep = ["anchorage__government_container", "anchorage__other_cargo_150m", "anchorage__tanker",
            "anchorage__other_or_unknown", "berth__government_container"]
    occ_out = {}
    for w, g in occ.groupby("window"):
        occ_out[w] = {"start": g.index.min().isoformat(), "series": {k: g[k].astype(int).tolist() for k in keep if k in g}}
    off = pd.read_csv(R / "dwell_2023/pre_entry_offshore_waiting_exploratory.csv")
    off["w6"] = off["pre_entry_stationary_outside_hours_24h"] >= 6
    lk = json.loads((R / "expansion_2023/leakage_audit/leakage_audit_summary.json").read_text())
    boot = pd.read_csv(R / "expansion_2023/model/primary/bootstrap.csv")
    return {
        "transit": {"values": el["pre_terminal_elapsed_hours"].round(3).tolist(),
                    "terminal": el["terminal_id"].fillna("").tolist(),
                    "summary": tf["target_hours"], "by_terminal": tf["transit"]["elapsed_median_by_terminal_h"],
                    "visits_by_terminal": tf["transit"]["visits_by_terminal"], "track_nm": tf["transit"]["track_nm"]["median"],
                    "speed_kn": tf["transit"]["mean_speed_kn"]["median"], "eligible": tf["eligible_visits"],
                    "gov_visits": tf["government_visits"], "flow": tf["eligibility_flow"],
                    "anchored": tf["anchorage"]["government_visits_with_anchorage"],
                    "uncert_min": tf["event_uncertainty_minutes"]["elapsed_bounds_width"]["median"]},
        "models": {"metrics": ex["primary"]["test_metrics"], "decision": ex["primary"]["decision_vs_median_baseline"],
                   "gate": ex["primary"]["gate"]["counts"],
                   "mae_ci": boot[boot["quantity"].str.match(r"^MAE\[[^\]]+\]$")][["quantity", "ci_low", "ci_high"]].round(4).values.tolist()},
        "leakage": {"compared": lk["values_compared"], "differ": lk["values_differing"]},
        "dwell": {"values": evs["dwell_capped_h"].round(2).tolist(), "terminal": evs["terminal_id"].tolist(),
                  "arr_h": ((evs["terminal_arrival_utc"] - pd.Timestamp("2023-11-29T00:00Z")).dt.total_seconds() / 3600)
                  .round(2).tolist(),
                  "km": dw["kaplan_meier"], "gate": dw["gate"]},
        "occupancy": occ_out,
        "offshore": [{"window": w, "entries": int(len(g)), "waited": int(g["w6"].sum())} for w, g in off.groupby("window")],
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = {"bbox": BBOX, "land": land(), "zones": zones(), "density": density(), "journeys": journeys(), "stats": stats(),
            "entry_line": [[-73.754778, 40.582389], [-74.001919, 40.461716]]}
    js = json.dumps(data, separators=(",", ":"), default=str)
    (OUT / "portpulse_data.json").write_text(js)
    html = TEMPLATE.read_text().replace("/*__DATA__*/null", js)
    (OUT / "portpulse_nyc_explorer.html").write_text(html)
    print(f"wrote {OUT / 'portpulse_nyc_explorer.html'} ({len(html) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
