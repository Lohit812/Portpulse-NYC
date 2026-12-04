"""Frozen artifacts: geofence versions and the final-evaluation configuration."""

import hashlib
import json

import pandas as pd
import yaml

from portpulse.config import REPO_ROOT


def test_geofence_versions_match_the_frozen_manifest():
    lines = [ln for ln in (REPO_ROOT / "geofences/MANIFEST.sha256").read_text().splitlines()
             if ln and not ln.startswith("#")]
    assert len(lines) >= 5
    for ln in lines:
        sha, name = ln.split(maxsplit=1)
        assert hashlib.sha256((REPO_ROOT / "geofences" / name).read_bytes()).hexdigest() == sha, name


def test_final_evaluation_config_changes_only_paths_and_pilot_block():
    def core(name):
        c = yaml.safe_load((REPO_ROOT / "configs" / name).read_text())
        return {k: v for k, v in c.items() if k not in ("paths", "pilot")}, c
    eval_core, _ = core("research_eval.yaml")
    final_core, final = core("research_final.yaml")
    assert json.dumps(eval_core, sort_keys=True) == json.dumps(final_core, sort_keys=True)
    assert final["paths"]["geofences"] == "geofences/versions/v0.4.0-enc.geojson"
    assert final["events"]["entry_definition"] == "seaward_entry_line"
    start, end = final["pilot"]["evaluation_window_utc"]
    for used_start, used_end in [("2024-06-11", "2024-06-14"), ("2024-06-25", "2024-06-28")]:
        assert end[:10] <= used_start or start[:10] >= used_end          # disjoint from used windows


def test_2023_pilot_config_reuses_every_frozen_setting():
    """The 2023 pilot (protocol §8) may change only data paths and the pilot block."""
    def core(name):
        c = yaml.safe_load((REPO_ROOT / "configs" / name).read_text())
        return {k: v for k, v in c.items() if k not in ("paths", "pilot")}, c
    base, _ = core("research.yaml")
    pilot, full = core("research_2023.yaml")
    assert json.dumps(base, sort_keys=True) == json.dumps(pilot, sort_keys=True)
    assert full["paths"]["geofences"] == "geofences/versions/v0.4.0-enc.geojson"
    assert full["paths"]["raw_ais"].startswith("data/raw/ais/clipped_2023/")
    assert "2024-10" not in json.dumps(full)


def test_2023_expansion_block_configs_reuse_every_frozen_setting():
    """Protocol §10: each block config may change only data paths and the pilot block."""
    base = {k: v for k, v in yaml.safe_load((REPO_ROOT / "configs/research.yaml").read_text()).items()
            if k not in ("paths", "pilot")}
    roles = {}
    for b in ("B1", "B2", "B3", "B4", "B5"):
        c = yaml.safe_load((REPO_ROOT / f"configs/research_2023_blocks/{b}.yaml").read_text())
        assert json.dumps({k: v for k, v in c.items() if k not in ("paths", "pilot")}, sort_keys=True) == \
            json.dumps(base, sort_keys=True), b
        assert c["paths"]["geofences"] == "geofences/versions/v0.4.0-enc.geojson"
        assert c["paths"]["raw_ais"] == f"data/raw/ais/clipped_2023_blocks/{b}/*.csv"
        start, end = c["pilot"]["window_utc"]
        assert start.startswith("2023-") and "-10-" not in start + end and not ("2023-06-13" <= end and start <= "2023-06-15")
        roles[b] = c["pilot"]["role"]
    assert roles == {"B1": "fit", "B2": "fit", "B3": "fit", "B4": "calibration", "B5": "test"}


def test_2023_dwell_window_configs_reuse_every_frozen_setting_and_avoid_used_periods():
    """Protocol §11: evaluation windows change only paths and the pilot block, and avoid B5, the pilot and October."""
    base = {k: v for k, v in yaml.safe_load((REPO_ROOT / "configs/research.yaml").read_text()).items()
            if k not in ("paths", "pilot")}
    scored = []
    for w in ("E1", "E2", "E3"):
        c = yaml.safe_load((REPO_ROOT / f"configs/research_2023_dwell/{w}.yaml").read_text())
        assert json.dumps({k: v for k, v in c.items() if k not in ("paths", "pilot")}, sort_keys=True) == \
            json.dumps(base, sort_keys=True), w
        start, end = c["pilot"]["window_utc"]
        s0, s1 = c["pilot"]["scored_arrival_dates_utc"]
        assert start > "2023-11-20" and "-10-" not in start + end           # after B5 (14-20 Nov), no October
        assert s0 >= str((pd.Timestamp(start) + pd.Timedelta(days=2)).date())       # 48 h lookback
        assert str((pd.Timestamp(s1) + pd.Timedelta(days=5)).date()) <= end         # 120 h follow-up
        scored.append((s0, s1))
    assert all(a[1] < b[0] for a, b in zip(scored[:-1], scored[1:], strict=True))   # each arrival date scored once
