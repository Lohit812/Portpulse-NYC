import pandas as pd
import pytest

from portpulse.ingestion.adapters import MarineCadastreAdapter, SyntheticAdapter, get_adapter
from portpulse.ingestion.schema import CANONICAL_AIS, SchemaError, validate_canonical

SYN = "mmsi,imo,ts,lat,lon,sog,cog,hdg,nav_status,msg_id\n" \
      "999000001,9900011,2031-01-06T00:01:12Z,40.5,-73.9,12.1,300.0,299,0,1\n" \
      "999000001,0,not-a-date,91.0,181.0,102.3,10.0,511,0,2\n"
MC = "MMSI,BaseDateTime,LAT,LON,SOG,COG,Heading,VesselName,IMO,CallSign,VesselType,Status,Length,Width,Draft,Cargo,TransceiverClass\n" \
     "999000001,2031-01-06T00:01:12,40.5,-73.9,12.1,300.0,299,SYN BOX,IMO9900011,XXXX,71,0,300,40,12.0,71,A\n" \
     "999000002,2031-01-06T00:02:00,40.6,-74.0,0.0,0.0,511,SYN BOX 2,,XXXY,70,5,200,30,,70,A\n"


def test_synthetic_adapter_produces_canonical_schema(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text(SYN)
    df = SyntheticAdapter().load(f)
    assert list(df.columns) == list(CANONICAL_AIS)
    assert str(df["timestamp_utc"].dt.tz) == "UTC"
    assert pd.isna(df["timestamp_utc"].iloc[1])          # malformed timestamp kept as null, row not dropped
    assert pd.isna(df["imo"].iloc[1])                    # IMO 0 means "not available"
    assert df["source_record_id"].tolist() == ["msg:1", "msg:2"]


def test_marinecadastre_adapter_maps_fixture(tmp_path):
    f = tmp_path / "AIS_2031_01_06.csv"
    f.write_text(MC)
    df = MarineCadastreAdapter().load(f)
    validate_canonical(df)
    assert df["imo"].iloc[0] == 9900011 and pd.isna(df["imo"].iloc[1])
    assert df["source_record_id"].iloc[1] == "AIS_2031_01_06.csv:1"
    assert df["speed_over_ground_knots"].iloc[0] == pytest.approx(12.1)


def test_schema_rejects_missing_and_mistyped_columns(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text(SYN)
    df = SyntheticAdapter().load(f)
    with pytest.raises(SchemaError, match="missing"):
        validate_canonical(df.drop(columns=["latitude"]))
    with pytest.raises(SchemaError, match="wrong column types"):
        validate_canonical(df.assign(timestamp_utc=df["timestamp_utc"].dt.tz_localize(None)))


def test_unknown_adapter_and_missing_files_fail_loudly(tmp_path):
    with pytest.raises(ValueError):
        get_adapter("nope")
    with pytest.raises(FileNotFoundError):
        SyntheticAdapter().load(tmp_path / "none*.csv")
