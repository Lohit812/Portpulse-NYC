"""Source adapters: read a source-specific AIS layout and emit the canonical schema.

Adapters only rename, parse and type. Unparseable values become null and are flagged
later by :mod:`portpulse.quality.checks`. The one exception is a row with no usable MMSI,
which cannot be attached to any track: such rows are set aside with a recorded reason.
"""

from __future__ import annotations

import glob
from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd

from portpulse.ingestion.schema import CANONICAL_AIS, validate_canonical


class AISAdapter(ABC):
    """Base class for AIS source adapters."""

    source_dataset: str

    @abstractmethod
    def read_raw(self, path: str | Path) -> pd.DataFrame:
        """Read source files exactly as delivered (all columns as strings)."""

    @abstractmethod
    def to_canonical(self, raw: pd.DataFrame) -> pd.DataFrame:
        """Map the raw frame to canonical columns."""

    def load(self, path: str | Path) -> pd.DataFrame:
        df = self.to_canonical(self.read_raw(path)).reset_index(drop=True)
        df["quality_flags"] = ""
        df["vessel_identifier"] = "MMSI" + df["mmsi"].astype(str)
        return validate_canonical(df[list(CANONICAL_AIS)])

    @staticmethod
    def _read_csvs(pattern: str | Path) -> pd.DataFrame:
        files = sorted(glob.glob(str(pattern)))
        if not files:
            raise FileNotFoundError(f"no AIS files match {pattern}")
        parts = []
        for f in files:
            part = pd.read_csv(f, dtype=str, keep_default_na=False)
            part["__file"] = Path(f).name
            part["__row"] = range(len(part))
            parts.append(part)
        out = pd.concat(parts, ignore_index=True)
        out["__order"] = range(len(out))
        return out


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").astype("float64")


def _int(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").round().astype("Int64")


class SyntheticAdapter(AISAdapter):
    """Layout written by :mod:`portpulse.synthetic.generator` (fictional data)."""

    source_dataset = "SYNTHETIC_DEMO"

    def read_raw(self, path: str | Path) -> pd.DataFrame:
        return self._read_csvs(path)

    def to_canonical(self, raw: pd.DataFrame) -> pd.DataFrame:
        imo = _int(raw["imo"])
        return pd.DataFrame({
            "mmsi": _int(raw["mmsi"]).astype("int64"),
            "imo": imo.mask(imo <= 0),
            "timestamp_utc": pd.to_datetime(raw["ts"], errors="coerce", utc=True, format="%Y-%m-%dT%H:%M:%SZ"),
            "latitude": _num(raw["lat"]),
            "longitude": _num(raw["lon"]),
            "speed_over_ground_knots": _num(raw["sog"]),
            "course_over_ground_degrees": _num(raw["cog"]),
            "heading_degrees": _num(raw["hdg"]),
            "navigational_status": _int(raw["nav_status"]),
            "source_dataset": self.source_dataset,
            "source_record_id": "msg:" + raw["msg_id"],
            "source_row_number": raw["__order"].astype("int64"),
        })


# Canonical source-column name -> every spelling seen in MarineCadastre documentation.
# Legacy daily CSV (2015-2023): CamelCase.  2025 daily CSV (.csv.zst): lowercase snake_case
# (field renames announced in the "Nationwide AIS 2025" metadata).  2024 GeoParquet: names not
# published at field level; snake_case is assumed and position may only be in a WKB geometry.
MC_ALIASES: dict[str, tuple[str, ...]] = {
    "MMSI": ("MMSI", "mmsi"),
    "BaseDateTime": ("BaseDateTime", "base_date_time", "basedatetime", "timestamp"),
    "LAT": ("LAT", "latitude", "lat"),
    "LON": ("LON", "longitude", "lon"),
    "SOG": ("SOG", "sog"),
    "COG": ("COG", "cog"),
    "Heading": ("Heading", "heading"),
    "VesselName": ("VesselName", "vessel_name"),
    "IMO": ("IMO", "imo"),
    "CallSign": ("CallSign", "call_sign"),
    "VesselType": ("VesselType", "vessel_type"),
    "Status": ("Status", "status"),
    "Length": ("Length", "length"),
    "Width": ("Width", "width"),
    "Draft": ("Draft", "draft"),
    "Cargo": ("Cargo", "cargo"),
    "TransceiverClass": ("TransceiverClass", "transceiver_class", "transceiver"),
}
MC_REQUIRED = ("MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG", "Heading", "IMO", "Status")
GEOMETRY_COLUMNS = ("geometry", "geom", "wkb_geometry")
STATIC_FIELDS = ("IMO", "VesselName", "CallSign", "VesselType", "Length", "Width", "Draft", "TransceiverClass")


def detect_layout(columns) -> str:
    cols = set(columns)
    if {"BaseDateTime", "LAT", "LON"} <= cols:
        return "marinecadastre_legacy_camelcase"
    if {"base_date_time", "latitude", "longitude"} <= cols:
        return "marinecadastre_2025_snake_case"
    if cols & set(GEOMETRY_COLUMNS):
        return "marinecadastre_geoparquet_wkb"
    return "unknown"


def harmonise_columns(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Rename source columns to the CamelCase canonical source names.

    Returns the renamed frame and a schema report: layout, mapping used, required
    columns still missing, and source columns the adapter does not use.
    """
    lower = {c.lower(): c for c in raw.columns if not c.startswith("__")}
    mapping = {}
    for canon, spellings in MC_ALIASES.items():
        for sp in spellings:
            if sp in raw.columns:
                mapping[sp] = canon
                break
            if sp.lower() in lower:
                mapping[lower[sp.lower()]] = canon
                break
    out = raw.rename(columns=mapping)
    used = set(mapping) | set(GEOMETRY_COLUMNS)
    report = {
        "layout": detect_layout(raw.columns),
        "column_mapping": mapping,
        "missing_required": [c for c in MC_REQUIRED if c not in out.columns and not
                             (c in ("LAT", "LON") and set(out.columns) & set(GEOMETRY_COLUMNS))],
        "unused_source_columns": sorted(c for c in raw.columns if c not in used and not c.startswith("__")),
    }
    return out, report


def _read_any(path: Path) -> pd.DataFrame:
    """Read one MarineCadastre file as strings. CSV (.csv, .zip, .csv.zst) or (Geo)Parquet."""
    name = path.name.lower()
    if name.endswith((".parquet", ".geoparquet")):
        import pyarrow.parquet as pq
        import shapely

        table = pq.read_table(path)
        df = table.to_pandas()
        layout = detect_layout(df.columns)
        geom = next((c for c in GEOMETRY_COLUMNS if c in df.columns), None)
        if geom is not None and not ({"LAT", "latitude", "lat"} & set(df.columns)):
            pts = shapely.from_wkb(df[geom].to_numpy())
            df["longitude"] = shapely.get_x(pts)
            df["latitude"] = shapely.get_y(pts)
        if geom is not None:
            df = df.drop(columns=[geom])
        for c in df.columns:
            df[c] = df[c].astype("string").fillna("").astype(str)
        df.attrs["layout"] = layout
        return df
    compression = "zstd" if name.endswith(".zst") else "infer"
    return pd.read_csv(path, dtype=str, keep_default_na=False, compression=compression)


class MarineCadastreAdapter(AISAdapter):
    """NOAA Office for Coastal Management / BOEM MarineCadastre AIS broadcast points.

    Accepts the three published layouts (detected per file, see :func:`detect_layout`):
    legacy CamelCase daily CSV, 2025 snake_case daily CSV (optionally ``.csv.zst``) and
    2024 GeoParquet with WKB point geometry. ``last_schema_report`` records, per file,
    the layout, the column mapping, missing required columns and unused columns.

    Rows without a usable MMSI cannot belong to any vessel track; they are not passed on
    but are written to ``last_rejected`` with a reason (never silently dropped).

    Verification status: exercised on hand-written fixtures of each layout. The 2024
    GeoParquet field names are an assumption until a downloaded file is inspected with
    ``portpulse inspect``.
    """

    source_dataset = "MARINECADASTRE_AIS"

    def __init__(self) -> None:
        self.last_schema_report: list[dict] = []
        self.last_rejected = pd.DataFrame()
        self.last_static = pd.DataFrame()

    def read_raw(self, path: str | Path) -> pd.DataFrame:
        files = sorted(glob.glob(str(path)))
        if not files:
            raise FileNotFoundError(f"no AIS files match {path}")
        parts, self.last_schema_report = [], []
        for f in files:
            raw = _read_any(Path(f))
            part, report = harmonise_columns(raw)
            report.update(file=Path(f).name, rows=int(len(part)))
            if raw.attrs.get("layout"):
                report["layout"] = raw.attrs["layout"]
            self.last_schema_report.append(report)
            if report["missing_required"]:
                raise ValueError(f"{Path(f).name}: MarineCadastre file lacks expected columns "
                                 f"{report['missing_required']} (layout {report['layout']})")
            part["__file"] = Path(f).name
            part["__row"] = range(len(part))
            parts.append(part)
        out = pd.concat(parts, ignore_index=True)
        out["__order"] = range(len(out))
        return out

    def to_canonical(self, raw: pd.DataFrame) -> pd.DataFrame:
        missing = [c for c in MC_REQUIRED if c not in raw.columns]
        if missing:
            raise ValueError(f"MarineCadastre file lacks expected columns: {missing}")
        mmsi = _int(raw["MMSI"])
        bad = mmsi.isna() | (mmsi <= 0) | (mmsi > 999_999_999)
        self.last_rejected = raw.loc[bad, ["__file", "__row", "MMSI"]].assign(reason="missing_or_invalid_mmsi")
        raw = raw.loc[~bad]
        imo = _int(raw["IMO"].str.upper().str.replace("IMO", "", regex=False).str.strip())
        self.last_static = self._static(raw)
        return pd.DataFrame({
            "mmsi": mmsi[~bad].astype("int64"),
            "imo": imo.mask(imo <= 0),
            "timestamp_utc": pd.to_datetime(raw["BaseDateTime"], errors="coerce", utc=True, format="ISO8601"),
            "latitude": _num(raw["LAT"]),
            "longitude": _num(raw["LON"]),
            "speed_over_ground_knots": _num(raw["SOG"]),
            "course_over_ground_degrees": _num(raw["COG"]),
            "heading_degrees": _num(raw["Heading"]),
            "navigational_status": _int(raw["Status"]),
            "source_dataset": self.source_dataset,
            "source_record_id": raw["__file"] + ":" + raw["__row"].astype(str),
            "source_row_number": raw["__order"].astype("int64"),
        }).reset_index(drop=True)

    @staticmethod
    def _static(raw: pd.DataFrame) -> pd.DataFrame:
        """Per-MMSI summary of SELF-DECLARED static fields. For building a look-up worklist
        only: AIS static data are crew-entered and are never used as vessel verification."""
        cols = [c for c in STATIC_FIELDS if c in raw.columns]
        df = raw[["MMSI", *cols]].replace("", pd.NA)
        def mode(s: pd.Series):
            m = s.dropna().mode()
            return m.iloc[0] if len(m) else pd.NA
        out = df.groupby("MMSI").agg({c: mode for c in cols})
        out["n_records"] = df.groupby("MMSI").size()
        out["n_distinct_imo"] = df.groupby("MMSI")["IMO"].nunique() if "IMO" in cols else 0
        return out.reset_index().rename(columns=str.lower)


ADAPTERS: dict[str, type[AISAdapter]] = {
    "synthetic": SyntheticAdapter,
    "marinecadastre": MarineCadastreAdapter,
}


def get_adapter(name: str) -> AISAdapter:
    try:
        return ADAPTERS[name]()
    except KeyError as exc:
        raise ValueError(f"unknown AIS adapter {name!r}; available: {sorted(ADAPTERS)}") from exc
