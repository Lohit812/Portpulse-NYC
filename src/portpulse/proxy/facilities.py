"""Facility geography for labelling stop clusters (no AIS): frozen v0.4.0 zones, CFR anchorages,
USACE dock records and NOAA ENC charted berths."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from shapely.geometry import Point, shape

from portpulse.config import REPO_ROOT
from portpulse.events.stops import Geography, to_m
from portpulse.geography.enc import cells, read_layer

GEOFENCE = REPO_ROOT / "geofences/versions/v0.4.0-enc.geojson"
USACE = REPO_ROOT / "data/raw/geography/usace/docks_port398.geojson"
ENC_DIR = REPO_ROOT / "data/raw/geography/enc"


def load_geography(geofence: Path = GEOFENCE) -> Geography:
    geo = json.loads(Path(geofence).read_text())
    zones = [(f["properties"], shape(f["geometry"])) for f in geo["features"]]
    berth = [(p["terminal_id"], to_m(g)) for p, g in zones if p["zone_type"] == "terminal_berth"]
    anch = [(p["name"], to_m(g)) for p, g in zones if p["zone_type"] == "anchorage"]
    matched = {b for p, _ in zones if p["zone_type"] == "terminal_berth" for b in p.get("enc_berths_matched", [])}
    cont, other = [], []
    if USACE.exists():
        for f in json.loads(USACE.read_text())["features"]:
            pt = to_m(Point(f["geometry"]["coordinates"]))
            if "containerized" in (f["properties"]["PURPOSE"] or "").lower():
                cont.append(pt)
            else:
                other.append(pt)
    if ENC_DIR.exists():
        berths = pd.concat([read_layer(c, "BERTHS") for c in cells(ENC_DIR)], ignore_index=True)
        for b in berths.itertuples():
            if b.geometry is not None:
                target = cont if str(b.OBJNAM).strip() in matched else other
                target.append(to_m(b.geometry.centroid))
    return Geography(berth_zones_m=berth, anchorages_m=anch, container_points_m=cont, other_points_m=other)
