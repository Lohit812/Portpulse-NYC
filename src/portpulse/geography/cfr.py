"""Parse coordinates written in U.S. regulatory style (e.g. 40°37′49.8″ N., 74°03′50.1″ W.)."""

from __future__ import annotations

import re

_DMS = re.compile(
    r"(?P<deg>\d{1,3})\s*°\s*(?P<min>\d{1,2})\s*[′']\s*(?P<sec>\d{1,2}(?:\.\d+)?)\s*(?:[″\"]|'')?\s*"
    r"(?P<hem>[NSEW])\.?")


def dms_to_decimal(deg: float, minutes: float, seconds: float, hemisphere: str) -> float:
    if not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError(f"minutes/seconds out of range: {minutes}′{seconds}″")
    value = deg + minutes / 60 + seconds / 3600
    return -value if hemisphere in "SW" else value


def parse_coordinates(text: str) -> list[tuple[float, float]]:
    """Return (lon, lat) pairs in the order they appear. Latitude must precede longitude."""
    values = [(dms_to_decimal(float(m["deg"]), float(m["min"]), float(m["sec"]), m["hem"]), m["hem"])
              for m in _DMS.finditer(text)]
    if len(values) % 2:
        raise ValueError(f"odd number of coordinate components in: {text[:80]}...")
    pairs = []
    for (lat, h1), (lon, h2) in zip(values[::2], values[1::2], strict=True):
        if h1 not in "NS" or h2 not in "EW":
            raise ValueError("expected latitude then longitude")
        pairs.append((lon, lat))
    return pairs
