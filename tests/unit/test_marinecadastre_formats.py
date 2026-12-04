"""All three published MarineCadastre layouts, built as FIXTURES (fabricated rows, real column layouts)."""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import zstandard

from portpulse.ingestion.adapters import MarineCadastreAdapter, detect_layout
from portpulse.ingestion.clip import PILOT_BBOX, clip_file, inspect_file
from portpulse.ingestion.schema import validate_canonical

LEGACY = ("MMSI,BaseDateTime,LAT,LON,SOG,COG,Heading,VesselName,IMO,CallSign,VesselType,Status,Length,Width,Draft,Cargo,TransceiverClass\n"
          "999000001,2024-06-12T00:00:00,40.60,-74.04,10.1,330.0,329,FIXTURE BOX,IMO9074729,XXXX,71,0,300,40,12.0,71,A\n"
          "999000001,2024-06-12T00:01:00,40.61,-74.05,10.0,330.0,329,FIXTURE BOX,IMO9074729,XXXX,71,0,300,40,12.0,71,A\n"
          ",2024-06-12T00:02:00,40.62,-74.05,10.0,330.0,329,NO MMSI,,,,0,,,,,A\n"
          "999000002,2024-06-12T00:00:30,35.00,-75.00,0.0,0.0,511,FAR AWAY,,YYYY,30,7,20,6,,,B\n")
SNAKE = ("mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,call_sign,vessel_type,status,length,width,draft,cargo,transceiver\n"
         "999000001,2025-06-12 00:00:02,-74.04,40.60,10.1,330,329,FIXTURE BOX,IMO9074729,XXXX,71,0,300,40,12,71,A\n"
         "999000001,2025-06-12 00:01:05,-74.05,40.61,10.0,330,329,FIXTURE BOX,IMO9074729,XXXX,71,0,300,40,12,71,A\n"
         "999000002,2025-06-12 00:00:30,-75.00,35.00,0,0,,FAR AWAY,,YYYY,30,7,20,6,,,B\n")


def _geoparquet(path):
    pts = shapely.points([-74.04, -74.05, -75.0], [40.60, 40.61, 35.0])
    table = pa.table({"mmsi": ["999000001", "999000001", "999000002"],
                      "base_date_time": pd.to_datetime(["2024-06-12 00:00:00", "2024-06-12 00:01:00",
                                                        "2024-06-12 00:00:30"]),
                      "sog": [10.1, 10.0, 0.0], "cog": [330.0, 330.0, 0.0], "heading": [329.0, 329.0, None],
                      "vessel_name": ["FIXTURE BOX", "FIXTURE BOX", "FAR AWAY"], "imo": ["IMO9074729", "IMO9074729", None],
                      "vessel_type": [71, 71, 30], "status": [0, 0, 7], "length": [300, 300, 20],
                      "geometry": shapely.to_wkb(pts)})
    pq.write_table(table, path)


@pytest.fixture
def files(tmp_path):
    (tmp_path / "AIS_2024_06_12.csv").write_text(LEGACY)
    (tmp_path / "ais-2025-06-12.csv").write_text(SNAKE)
    (tmp_path / "ais-2025-06-12.csv.zst").write_bytes(zstandard.ZstdCompressor().compress(SNAKE.encode()))
    _geoparquet(tmp_path / "ais-2024-06-12.parquet")
    return tmp_path


@pytest.mark.parametrize("name,layout", [("AIS_2024_06_12.csv", "marinecadastre_legacy_camelcase"),
                                         ("ais-2025-06-12.csv", "marinecadastre_2025_snake_case"),
                                         ("ais-2025-06-12.csv.zst", "marinecadastre_2025_snake_case"),
                                         ("ais-2024-06-12.parquet", "marinecadastre_geoparquet_wkb")])
def test_each_layout_reaches_the_canonical_schema(files, name, layout):
    a = MarineCadastreAdapter()
    df = validate_canonical(a.load(files / name))
    assert a.last_schema_report[0]["layout"] == layout and a.last_schema_report[0]["missing_required"] == []
    first = df.sort_values("timestamp_utc").iloc[0]
    assert first["mmsi"] == 999000001 and first["latitude"] == pytest.approx(40.60)
    assert first["longitude"] == pytest.approx(-74.04) and first["imo"] == 9074729
    assert str(df["timestamp_utc"].dt.tz) == "UTC" and df["timestamp_utc"].notna().all()
    assert set(a.last_static["mmsi"]) == {"999000001", "999000002"}


def test_rows_without_mmsi_are_set_aside_with_a_reason_not_silently_dropped(files):
    a = MarineCadastreAdapter()
    df = a.load(files / "AIS_2024_06_12.csv")
    assert len(df) == 3 and len(a.last_rejected) == 1
    assert a.last_rejected["reason"].iloc[0] == "missing_or_invalid_mmsi"


def test_missing_required_columns_are_reported_by_name(tmp_path):
    (tmp_path / "bad.csv").write_text("mmsi,base_date_time,latitude\n1,2025-01-01 00:00:00,40\n")
    with pytest.raises(ValueError, match="longitude|LON"):
        MarineCadastreAdapter().load(tmp_path / "bad.csv")
    assert detect_layout(["foo", "bar"]) == "unknown"


@pytest.mark.parametrize("name", ["AIS_2024_06_12.csv", "ais-2025-06-12.csv.zst", "ais-2024-06-12.parquet"])
def test_inspect_and_clip_keep_the_source_format(files, tmp_path, name):
    rep = inspect_file(files / name)
    assert rep["rows"] in (3, 4) and rep["missing_required"] == []
    out = clip_file(files / name, tmp_path / "clipped" / f"{name}.csv", PILOT_BBOX)
    assert out["rows_kept"] == 2 or (name.startswith("AIS_") and out["rows_kept"] == 3)
    clipped = MarineCadastreAdapter().load(tmp_path / "clipped" / f"{name}.csv")
    assert clipped["latitude"].between(PILOT_BBOX["min_lat"], PILOT_BBOX["max_lat"]).all()


def test_csv_with_unescaped_quote_is_clipped_and_malformed_rows_are_counted(tmp_path, monkeypatch):
    """2023 MarineCadastre file AIS_2023_06_13 failed DuckDB's strict parser on a name written as
    "LANDON" LOBSTAH (line 2,399,648). The small fixture parses strictly, so the strict failure is
    simulated; the tolerant path is real."""
    import json

    import duckdb

    from portpulse.ingestion import clip
    def fail(con, source):
        raise duckdb.InvalidInputException("Value with unterminated quote found")
    monkeypatch.setattr(clip, "_strict_count", fail)
    src = tmp_path / "AIS_2023_06_13.csv"
    src.write_text(
        "MMSI,BaseDateTime,LAT,LON,SOG,COG,Heading,VesselName,IMO,CallSign,VesselType,Status,Length,Width,Draft,Cargo,TransceiverClass\n"
        "366999001,2023-06-13T00:00:00,40.60,-74.05,10.0,300,300,FIXTURE BOX,IMO9074729,X,70,0,300,40,12,70,A\n"
        '316034571,2023-06-13T07:37:17,40.61,-74.04,8.1,285.1,511.0,"LANDON" LOBSTAH,IMO0000000,,30,,17,9,,,B\n'
        "366999002,2023-06-13T00:01:00,45.00,-66.00,10.0,300,300,FAR AWAY,,Y,70,0,300,40,12,70,A\n"
        "366999003,2023-06-13T00:02:00,40.62,-74.03,10.0,300,300,TOO,MANY,EXTRA,FIELDS,70,0,300,40,12,70,A\n")
    out = tmp_path / "clipped.csv"
    res = clip.clip_file(src, out)
    assert res["csv_parse_mode"] == "quote_disabled_after_strict_failure"
    assert res["rows_rejected_malformed"] == 1 and res["rows_in"] == 3 and res["rows_kept"] == 2
    assert json.loads((tmp_path / "clipped.csv.provenance.json").read_text())["rows_rejected_malformed"] == 1
