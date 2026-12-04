"""Fabricated real-data-mode fixture in the 2025 MarineCadastre layout (MID 999 MMSIs).

Shared by the pilot and main-pipeline evidence tests. It exercises machinery only and says
nothing about real tracks; the 'captures' are fixture bytes, not saved source pages.
"""

import copy
import hashlib

import numpy as np
import pandas as pd

from portpulse.config import REPO_ROOT, Config, load_config

HEADER = "mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,call_sign,vessel_type,status,length,width,draft,cargo,transceiver"
T0 = pd.Timestamp("2025-06-12 00:00:00")


def _leg(points, start_min, speed):
    rows, t = [], start_min
    for (lon0, lat0), (lon1, lat1) in zip(points[:-1], points[1:], strict=True):
        n = max(int(np.hypot(lon1 - lon0, lat1 - lat0) / 0.004), 2)
        for k in range(n):
            f = k / n
            rows.append((t, lon0 + f * (lon1 - lon0), lat0 + f * (lat1 - lat0), speed))
            t += 1
    return rows, t


def _fixture_csv(path):
    route = [(-73.90, 40.44), (-73.95, 40.47), (-73.99, 40.53), (-74.045, 40.606), (-74.05, 40.645), (-74.078, 40.667)]
    rows, t = _leg(route, 0, 11.0)
    rows += [(t + k, -74.078, 40.667, 0.1) for k in range(0, 240, 2)]          # 4 h stationary at Bayonne berth zone
    lines = [HEADER]
    for m, lon, lat, sog in rows:
        ts = (T0 + pd.Timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"366999001,{ts},{lon:.5f},{lat:.5f},{sog},310,310,FIXTURE BOX,IMO9074729,XXXX,71,0,300,40,12,71,A")
    for m in range(0, 120, 3):                                                  # a tug that never berths
        ts = (T0 + pd.Timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"366999002,{ts},{-74.05 + m * 1e-4:.5f},40.640,6.0,90,90,FIXTURE TUG,,YYYY,52,0,30,10,4,,A")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def make_pilot_cfg(tmp_path):
    raw = copy.deepcopy(dict(load_config("configs/research.yaml")))
    raw["paths"].update(raw_ais=str(tmp_path / "raw/ais/clipped/*.csv"), registry=str(tmp_path / "raw/vessel_registry.csv"),
                        vessel_evidence=str(tmp_path / "raw/vessel_evidence.csv"),
                        vessel_evidence_dir=str(tmp_path / "raw/vessel_evidence"),
                        event_review_labels=str(tmp_path / "review/event_review_labels*.csv"),
                        geofences=str(REPO_ROOT / "geofences/versions/v0.2.0-cfr.geojson"),
                        interim=str(tmp_path / "interim"), processed=str(tmp_path / "processed"),
                        reports=str(tmp_path / "reports"))
    raw["pilot"] = {"output_dir": "pilot"}          # no reserved ids for the fixture world
    cfg = Config(raw)
    cfg.root = tmp_path
    _fixture_csv(tmp_path / "raw/ais/clipped/ais-2025-06-12.csv")
    return cfg


def _write_registry(cfg, link_record="https://www.itu.int/mmsapp/ShipStation/list", **kw):
    d = cfg.path("vessel_evidence_dir")
    d.mkdir(parents=True, exist_ok=True)
    (d / "t.pdf").write_bytes(b"fixture type capture")
    (d / "l.pdf").write_bytes(b"fixture link capture")
    sha = {n: hashlib.sha256((d / n).read_bytes()).hexdigest() for n in ("t.pdf", "l.pdf")}
    pd.DataFrame([
        {"evidence_id": "E1", "evidence_kind": "vessel_type", "source_name": "IMO GISIS",
         "source_record": "https://gisis.imo.org/Public/SHIPS/x", "retrieved_date": "2026-11-01", "imo": "9074729",
         "mmsi": "", "observed_value": "Container Ship", "valid_from_utc": "", "valid_to_utc": "",
         "reviewer": "A. Researcher", "capture_file": "t.pdf", "capture_sha256": sha["t.pdf"], "notes": "fixture"},
        {"evidence_id": "E2", "evidence_kind": "identifier_link", "source_name": "ITU MARS", "source_record": link_record,
         "retrieved_date": "2026-11-01", "imo": "9074729", "mmsi": "366999001",
         "observed_value": "MMSI=366999001;IMO=9074729", "valid_from_utc": "2020-01-01", "valid_to_utc": "2026-11-01",
         "reviewer": "A. Researcher", "capture_file": "l.pdf", "capture_sha256": sha["l.pdf"], "notes": "fixture"},
    ]).to_csv(cfg.path("vessel_evidence"), index=False)
    row = {"imo": 9074729, "mmsi": 366999001, "vessel_name": "FIXTURE BOX", "vessel_category": "container",
           "length_overall_m": 300, "beam_m": 40, "capacity_teu": "", "draft_m": "",
           "classification_source": "IMO GISIS|ITU MARS", "matching_method": "imo_exact",
           "verification_date": "2026-11-02", "source_confidence": "high", "valid_from_utc": "2020-01-01T00:00:00Z",
           "valid_to_utc": "2026-11-01T00:00:00Z", "type_evidence_id": "E1", "link_evidence_id": "E2",
           "reviewer": "A. Researcher", "notes": "fixture"}
    row.update(kw)
    pd.DataFrame([row]).to_csv(cfg.path("registry"), index=False)
