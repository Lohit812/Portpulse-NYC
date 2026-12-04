"""Canonical AIS schema shared by every source adapter."""

from __future__ import annotations

import pandas as pd

# column -> (kind, description). kind is checked with pandas.api.types.
CANONICAL_AIS: dict[str, tuple[str, str]] = {
    "vessel_identifier": ("string", "Stable vessel key: 'IMO<n>' once resolved through the registry, else 'MMSI<n>'"),
    "mmsi": ("integer", "Maritime Mobile Service Identity as broadcast"),
    "imo": ("integer", "IMO number as broadcast (nullable; 0/invalid -> null)"),
    "timestamp_utc": ("datetime_utc", "Position timestamp, UTC (null if unparseable)"),
    "latitude": ("float", "WGS84 latitude, degrees"),
    "longitude": ("float", "WGS84 longitude, degrees"),
    "speed_over_ground_knots": ("float", "SOG, knots (null when 'not available')"),
    "course_over_ground_degrees": ("float", "COG, degrees [0, 360)"),
    "heading_degrees": ("float", "True heading, degrees (null when 'not available')"),
    "navigational_status": ("integer", "AIS navigational status code as broadcast (crew-entered, unreliable)"),
    "source_dataset": ("string", "Name of the source dataset"),
    "source_record_id": ("string", "Reference to the raw record (file/row or message id)"),
    "source_row_number": ("integer", "Position of the record in source delivery order"),
    "quality_flags": ("string", "Pipe-separated quality flags ('' if none)"),
}

_CHECKS = {
    "string": lambda s: pd.api.types.is_string_dtype(s) or pd.api.types.is_object_dtype(s),
    "integer": pd.api.types.is_integer_dtype,
    "float": pd.api.types.is_float_dtype,
    "datetime_utc": lambda s: isinstance(s.dtype, pd.DatetimeTZDtype) and str(s.dt.tz) == "UTC",
}


class SchemaError(ValueError):
    """Raised when a frame does not satisfy the canonical schema."""


def validate_canonical(df: pd.DataFrame) -> pd.DataFrame:
    """Raise :class:`SchemaError` unless ``df`` has every canonical column with the right kind."""
    missing = [c for c in CANONICAL_AIS if c not in df.columns]
    if missing:
        raise SchemaError(f"missing canonical columns: {missing}")
    wrong = [f"{c} (expected {kind}, got {df[c].dtype})"
             for c, (kind, _) in CANONICAL_AIS.items() if not _CHECKS[kind](df[c])]
    if wrong:
        raise SchemaError(f"wrong column types: {wrong}")
    if df["source_record_id"].isna().any():
        raise SchemaError("every row needs a source_record_id for traceability")
    return df
