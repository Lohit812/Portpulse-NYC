"""Shared fixtures. Integration tests run the real pipeline on a small SYNTHETIC config."""

from __future__ import annotations

import copy

import pandas as pd
import pytest

from portpulse.config import REPO_ROOT, Config, load_config
from portpulse.geography.geofences import GeofenceSet


@pytest.fixture(scope="session")
def demo_cfg_template() -> Config:
    return load_config("configs/demo.yaml")


@pytest.fixture(scope="session")
def geo(demo_cfg_template) -> GeofenceSet:
    return GeofenceSet.load(demo_cfg_template.path("geofences"))


def make_small_cfg(tmp_path, template: Config, n_days: int = 45, seed: int | None = None) -> Config:
    raw = copy.deepcopy(dict(template))
    raw["synthetic"]["n_days"] = n_days
    if seed is not None:
        raw["seed"] = seed
    raw["paths"]["geofences"] = str(REPO_ROOT / raw["paths"]["geofences"])
    raw["modeling"]["search_trials"] = 3
    raw["modeling"]["bootstrap_replicates"] = 100
    raw["simulation"]["replications"] = 5
    raw["simulation"]["disruption"]["start_hour"] = 200.0
    raw["validation"]["review_sample_size"] = 3
    cfg = Config(raw)
    cfg.root = tmp_path
    return cfg


def track(points: list[tuple[float, float, float, float]], vessel: str = "IMO9900011",
          status: str = "verified_container") -> pd.DataFrame:
    """Build a minimal quality-checked AIS frame from (minute, lon, lat, sog) tuples."""
    t0 = pd.Timestamp("2031-03-01T00:00:00Z")
    df = pd.DataFrame(points, columns=["minute", "longitude", "latitude", "speed_over_ground_knots"])
    df["timestamp_utc"] = t0 + pd.to_timedelta(df["minute"], unit="m")
    df["gap_minutes_before"] = df["minute"].diff()
    df["vessel_identifier"] = vessel
    df["classification_status"] = status
    df["excluded"] = False
    df["source_row_number"] = range(len(df))
    df["source_record_id"] = [f"t:{i}" for i in range(len(df))]
    return df


OUT1, OUT2 = (-73.90, 40.468), (-73.93, 40.485)
IN1, NARROWS, UPPER = (-73.99, 40.53), (-74.045, 40.606), (-74.05, 40.645)
ANCHOR = (-74.062, 40.623)
BAY_BERTH = (-74.078, 40.667)
NEWARK_APPROACH_NOT_BERTH = (-74.135, 40.663)


def stay(start_min: float, pos: tuple[float, float], minutes: float, step: float = 5.0, sog: float = 0.1):
    n = int(minutes / step) + 1
    return [(start_min + k * step, pos[0], pos[1], sog) for k in range(n)]
