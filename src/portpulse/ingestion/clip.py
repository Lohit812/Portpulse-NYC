"""Inspect and spatially clip raw MarineCadastre files before ingestion.

A daily national file is several hundred MB; the pilot needs only the harbour and its
seaward approach. Clipping keeps every source column unchanged (plus decoded lat/lon for
GeoParquet), so the clipped file is still in the real source format.
"""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

import duckdb
import pandas as pd

from portpulse.ingestion.adapters import (
    GEOMETRY_COLUMNS,
    MC_ALIASES,
    detect_layout,
    harmonise_columns,
)

# Harbour plus a seaward margin wide enough to contain the inbound leg before the
# COLREGS demarcation line (needed to observe the entry crossing).
PILOT_BBOX = {"min_lon": -74.35, "max_lon": -73.55, "min_lat": 40.30, "max_lat": 40.80}


def _unzip(path: Path, workdir: Path) -> Path:
    with zipfile.ZipFile(path) as z:
        members = [m for m in z.namelist() if m.lower().endswith(".csv")]
        if len(members) != 1:
            raise ValueError(f"{path.name}: expected one CSV inside the zip, found {members}")
        return Path(z.extract(members[0], workdir))


def _latlon_names(columns) -> tuple[str | None, str | None]:
    cols = list(columns)
    lat = next((c for c in cols if c in MC_ALIASES["LAT"]), None)
    lon = next((c for c in cols if c in MC_ALIASES["LON"]), None)
    return lat, lon


def inspect_file(path: str | Path, n_sample: int = 3) -> dict:
    """Schema and content summary of one raw file, compared with the adapter's expectations."""
    path = Path(path)
    name = path.name.lower()
    with tempfile.TemporaryDirectory() as tmp:
        src = _unzip(path, Path(tmp)) if name.endswith(".zip") else path
        con = duckdb.connect()
        if src.name.lower().endswith((".parquet", ".geoparquet")):
            source = f"read_parquet('{src}')"
        else:
            comp = ", compression='zstd'" if src.name.lower().endswith(".zst") else ""
            source, _ = _csv_source(con, src, comp)
        rel = con.sql(f"SELECT * FROM {source}")
        columns, types = list(rel.columns), [str(t) for t in rel.types]
        n_rows = con.sql(f"SELECT count(*) FROM {source}").fetchall()[0][0]
        sample = con.sql(f"SELECT * FROM {source} LIMIT {int(n_sample)}").df()
        lat, lon = _latlon_names(columns)
        extent = None
        if lat and lon:
            extent = con.sql(f'SELECT min(TRY_CAST("{lon}" AS DOUBLE)), max(TRY_CAST("{lon}" AS DOUBLE)), '
                             f'min(TRY_CAST("{lat}" AS DOUBLE)), max(TRY_CAST("{lat}" AS DOUBLE)) FROM {source}'
                             ).fetchall()[0]
    _, report = harmonise_columns(pd.DataFrame(columns=columns))
    for g in GEOMETRY_COLUMNS:
        if g in sample.columns:
            sample[g] = "<WKB bytes>"
    return {"file": path.name, "bytes": path.stat().st_size, "rows": int(n_rows), "columns": columns,
            "column_types": dict(zip(columns, types, strict=True)), "layout": detect_layout(columns),
            "column_mapping": report["column_mapping"], "missing_required": report["missing_required"],
            "unused_source_columns": report["unused_source_columns"],
            "lon_lat_extent": extent, "sample_rows": json.loads(sample.astype(str).to_json(orient="records"))}


def _md5_b64(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return base64.b64encode(h.digest()).decode()


def _strict_count(con, source: str) -> int:
    return con.sql(f"SELECT count(*) FROM {source}").fetchall()[0][0]


def _csv_source(con, src: Path, comp: str) -> tuple[str, dict]:
    """DuckDB CSV source. Strict parsing first; if the file breaks the CSV standard (seen in the
    2023 MarineCadastre files: vessel names starting with an unescaped quote), re-read with quoting
    disabled and malformed rows rejected and COUNTED. Never silently drops rows."""
    strict = f"read_csv('{src}', all_varchar=true, header=true{comp})"
    try:
        _strict_count(con, strict)
        return strict, {"csv_parse_mode": "strict", "rows_rejected_malformed": 0}
    except duckdb.InvalidInputException:
        tolerant = (f"read_csv('{src}', all_varchar=true, header=true{comp}, quote='', escape='', "
                    f"ignore_errors=true, store_rejects=true)")
        con.sql(f"SELECT count(*) FROM {tolerant}").fetchall()
        n_bad = con.sql("SELECT count(*) FROM reject_errors").fetchall()[0][0]
        return tolerant, {"csv_parse_mode": "quote_disabled_after_strict_failure", "rows_rejected_malformed": int(n_bad)}


def provenance_path(clipped: Path) -> Path:
    return clipped.with_name(clipped.name + ".provenance.json")


def clip_file(path: str | Path, out: str | Path, bbox: dict = PILOT_BBOX) -> dict:
    """Write the rows inside ``bbox`` to ``out`` (CSV, all source columns kept as text).

    A sidecar ``<out>.provenance.json`` records the source file, its MD5 (base64, the form
    Azure reports as Content-MD5), its original layout and the row counts, because the
    clipped CSV no longer shows the source layout (GeoParquet geometry becomes lat/lon).
    """
    path, out = Path(path), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    w, e, s, n = bbox["min_lon"], bbox["max_lon"], bbox["min_lat"], bbox["max_lat"]
    parse_info = {"csv_parse_mode": "not_csv", "rows_rejected_malformed": 0}
    with tempfile.TemporaryDirectory() as tmp:
        src = _unzip(path, Path(tmp)) if path.name.lower().endswith(".zip") else path
        con = duckdb.connect()
        if src.name.lower().endswith((".parquet", ".geoparquet")):
            import pyarrow.parquet as pq
            import shapely
            pf = pq.ParquetFile(src)
            geom = next((c for c in GEOMETRY_COLUMNS if c in pf.schema_arrow.names), None)
            lat, lon = _latlon_names(pf.schema_arrow.names)
            kept, total = [], 0
            for batch in pf.iter_batches(batch_size=500_000):
                df = batch.to_pandas()
                total += len(df)
                if lat and lon:
                    x, y = pd.to_numeric(df[lon], errors="coerce"), pd.to_numeric(df[lat], errors="coerce")
                else:
                    pts = shapely.from_wkb(df[geom].to_numpy())
                    x, y = pd.Series(shapely.get_x(pts)), pd.Series(shapely.get_y(pts))
                    df["longitude"], df["latitude"] = x.to_numpy(), y.to_numpy()
                m = ((x >= w) & (x <= e) & (y >= s) & (y <= n)).to_numpy()
                part = df.loc[m]
                if geom:
                    part = part.drop(columns=[geom])
                kept.append(part)
            res = pd.concat(kept, ignore_index=True) if kept else pd.DataFrame()
            res.to_csv(out, index=False)
            n_out = len(res)
        else:
            comp = ", compression='zstd'" if src.name.lower().endswith(".zst") else ""
            source, parse_info = _csv_source(con, src, comp)
            columns = list(con.sql(f"SELECT * FROM {source} LIMIT 0").columns)
            lat, lon = _latlon_names(columns)
            if not (lat and lon):
                raise ValueError(f"{path.name}: no latitude/longitude columns found in {columns}")
            total = con.sql(f"SELECT count(*) FROM {source}").fetchall()[0][0]
            con.sql(f'COPY (SELECT * FROM {source} WHERE TRY_CAST("{lon}" AS DOUBLE) BETWEEN {w} AND {e} '
                    f'AND TRY_CAST("{lat}" AS DOUBLE) BETWEEN {s} AND {n}) TO \'{out}\' (HEADER, DELIMITER \',\')')
            n_out = con.sql(f"SELECT count(*) FROM read_csv('{out}', all_varchar=true, header=true)").fetchall()[0][0]
    if path.name.lower().endswith((".parquet", ".geoparquet")):
        import pyarrow.parquet as pq
        layout = detect_layout(pq.ParquetFile(path).schema_arrow.names)
    else:
        layout = inspect_file(path, n_sample=0)["layout"]
    result = {"source_file": path.name, "source_bytes": path.stat().st_size, "source_md5_b64": _md5_b64(path),
              "source_layout": layout, "rows_in": int(total), "rows_kept": int(n_out), "bbox": bbox,
              "output": str(out), **parse_info}
    provenance_path(out).write_text(json.dumps(result, indent=2))
    return result
