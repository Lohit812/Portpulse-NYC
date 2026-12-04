"""Compare terminal geofence versions on the same AIS. DIAGNOSTIC ONLY: no labels exist, so
nothing here is accuracy, and no geofence parameter may be changed in response to it.

Metrics (fixed before running):
  * terminal arrivals detected, by terminal, for candidate vessels;
  * sustained stops (>= 120 min stationary, SOG < 0.5 kn, >= 5 observations) by candidate vessels,
    each classified per version as
      in_berth_zone                  inside a terminal berth zone of that version
      near_container_dock_uncovered  outside every berth zone but within 1.5 km of a USACE
                                     container dock point (candidate miss)
      elsewhere                      neither (anchorage, other facility, ...)

Usage:
  uv run python scripts/compare_terminal_geofences.py <ais_cohort.parquet> <worklist.csv> <out_dir> <label>
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from portpulse.config import load_config
from portpulse.events.detector import detect_events
from portpulse.geography.geodesy import distance_m
from portpulse.geography.geofences import GeofenceSet

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ["v0.2.0-cfr", "v0.3.0-usace", "v0.4.0-enc"]
MIN_STOP_MIN, STOP_SOG, MIN_POINTS, NEAR_DOCK_M = 120.0, 0.5, 5, 1500.0


def sustained_stops(ais: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for vid, g in ais[~ais["excluded"]].sort_values("timestamp_utc").groupby("vessel_identifier"):
        slow = (g["speed_over_ground_knots"].fillna(99) < STOP_SOG).to_numpy()
        t = g["timestamp_utc"].to_numpy()
        i = 0
        while i < len(g):
            if not slow[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(g) and slow[j + 1]:
                j += 1
            minutes = (t[j] - t[i]) / np.timedelta64(1, "m")
            if minutes >= MIN_STOP_MIN and j - i + 1 >= MIN_POINTS:
                seg = g.iloc[i:j + 1]
                rows.append({"vessel_identifier": vid, "start_utc": seg["timestamp_utc"].iloc[0],
                             "end_utc": seg["timestamp_utc"].iloc[-1], "minutes": round(minutes),
                             "lon": seg["longitude"].median(), "lat": seg["latitude"].median()})
            i = j + 1
    return pd.DataFrame(rows)


def main(cohort: str, worklist: str, out_dir: str, label: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    w = pd.read_csv(worklist)
    cand = set("MMSI" + w.loc[w["declared_cargo_type"] & (w["length"] >= 150), "mmsi"].astype(str))
    ais = pd.read_parquet(cohort)
    ais = ais[ais["vessel_identifier"].isin(cand)]
    cfg = load_config("configs/research.yaml")
    p = copy.deepcopy(cfg["events"])
    docks = json.loads((ROOT / "data/raw/geography/usace/docks_port398.geojson").read_text())["features"]
    dock_pts = np.array([f["geometry"]["coordinates"] for f in docks
                         if "containerized" in (f["properties"]["PURPOSE"] or "").lower()])
    stops = sustained_stops(ais)
    near = [float(np.min(distance_m(np.full(len(dock_pts), x), np.full(len(dock_pts), y), dock_pts[:, 0], dock_pts[:, 1])))
            for x, y in zip(stops["lon"], stops["lat"], strict=True)]
    stops["nearest_container_dock_m"] = np.round(near)
    summary = {"window": label, "candidate_vessels": len(cand), "sustained_stops": int(len(stops)), "versions": {}}
    for v in VERSIONS:
        geo = GeofenceSet.load(ROOT / f"geofences/versions/{v}.geojson")
        _, visits, _ = detect_events(ais, geo, p)
        arr = visits[visits["terminal_arrival_utc"].notna()]
        berth = geo.label(stops["lon"].to_numpy(), stops["lat"].to_numpy(), "terminal_berth", "terminal_id")
        cls = np.where(berth != "", "in_berth_zone",
                       np.where(stops["nearest_container_dock_m"] <= NEAR_DOCK_M, "near_container_dock_uncovered", "elsewhere"))
        stops[f"{v}_class"] = cls
        stops[f"{v}_terminal"] = berth
        summary["versions"][v] = {"terminal_arrivals": int(len(arr)),
                                  "arrivals_by_terminal": arr["terminal_id"].value_counts().to_dict(),
                                  "stops": pd.Series(cls).value_counts().to_dict()}
    names = dict(zip("MMSI" + w["mmsi"].astype(str), w["vesselname"], strict=True))
    stops.insert(1, "ais_declared_name", stops["vessel_identifier"].map(names))
    stops.to_csv(out / f"geofence_stop_diagnostic_{label}.csv", index=False)
    (out / f"geofence_version_comparison_{label}.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:5])
