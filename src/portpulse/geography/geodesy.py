"""Geodesic helpers on the WGS84 ellipsoid (no planar lat/lon arithmetic)."""

from __future__ import annotations

import numpy as np
from pyproj import Geod

GEOD = Geod(ellps="WGS84")
METERS_PER_NM = 1852.0


def distance_m(lon1, lat1, lon2, lat2) -> np.ndarray:
    """Geodesic distance in metres between paired points (vectorised)."""
    lon1, lat1, lon2, lat2 = (np.asarray(a, dtype=float) for a in (lon1, lat1, lon2, lat2))
    _, _, dist = GEOD.inv(lon1, lat1, lon2, lat2)
    return np.asarray(dist)


def bearing_deg(lon1, lat1, lon2, lat2) -> np.ndarray:
    """Initial geodesic bearing in degrees [0, 360)."""
    az, _, _ = GEOD.inv(np.asarray(lon1, float), np.asarray(lat1, float),
                        np.asarray(lon2, float), np.asarray(lat2, float))
    return np.mod(az, 360.0)


def implied_speed_knots(dist_m: np.ndarray, dt_seconds: np.ndarray) -> np.ndarray:
    """Speed implied by a displacement; NaN where the time difference is not positive."""
    dt = np.asarray(dt_seconds, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        kn = np.asarray(dist_m, float) / METERS_PER_NM / (dt / 3600.0)
    return np.where(dt > 0, kn, np.nan)
