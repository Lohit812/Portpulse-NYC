"""Support for the MANUAL vessel look-up: a packet of what to look up, and a recorder for what was found.

Nothing here contacts IMO GISIS, Equasis or ITU MARS. Those sources require an account or an
interactive form and forbid scraping (configs/data_sources.yml). A person performs every
look-up; this module only

* lists which vessels to look up, in what order, and for which observation period the
  MMSI-IMO link must be shown valid (``build_lookup_packet``), and
* records a capture that a person saved, with its SHA-256, as one ledger row, and immediately
  checks that row against the evidence rule (``register_evidence``).

Declared AIS fields in the packet (name, IMO, type, length) are what the vessel *transmits*.
They decide look-up order only and are never evidence.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapely

from portpulse.vessels.verification import (
    EVIDENCE_COLUMNS,
    LINK_SOURCES,
    LOOKUP_SOURCES,
    TYPE_SOURCES,
    _evidence_problems,
    _int,
    _sha256,
    imo_valid,
    mmsi_valid,
    reviewer_ok,
)

STATIONARY_SOG_KN = 1.0
PACKET_HUMAN_FIELDS = [
    "type_source", "type_source_record_url", "observed_ship_type", "type_capture_file",
    "link_source", "link_source_record_url", "observed_mmsi", "observed_imo", "link_valid_from_utc",
    "link_valid_to_utc", "link_capture_file", "lookup_date", "reviewer", "lookup_outcome", "reviewer_notes",
]
LOOKUP_OUTCOMES = ("container_confirmed", "not_container", "identity_mismatch", "record_not_found",
                   "source_unavailable", "inconclusive")


_OBS_FIELDS = {"mmsi": "MMSI", "base_date_time": "BaseDateTime", "longitude": "LON", "latitude": "LAT", "sog": "SOG",
               "vessel_name": "VesselName", "imo": "IMO", "call_sign": "CallSign", "vessel_type": "VesselType",
               "length": "Length"}


def _observation_columns(path: Path) -> dict[str, str]:
    """Source column per field for one clipped file: legacy CamelCase (2015-2023) or snake_case."""
    from portpulse.ingestion.adapters import MC_ALIASES
    header = duckdb.sql(f"SELECT * FROM read_csv('{path}', all_varchar=true, header=true) LIMIT 0").columns
    lower = {c.lower(): c for c in header}
    out = {}
    for field, canon in _OBS_FIELDS.items():
        hit = [lower[s.lower()] for s in MC_ALIASES[canon] if s.lower() in lower]
        if not hit:
            raise ValueError(f"{path.name}: no column for {canon}")
        out[field] = hit[0]
    return out


def _observations(paths: list[Path]) -> pd.DataFrame:
    layouts = {p: _observation_columns(p) for p in paths}
    if len({tuple(sorted(c.items())) for c in layouts.values()}) > 1:
        raise ValueError("clipped files mix column layouts; summarise them separately")
    c = next(iter(layouts.values()))
    files = ", ".join(f"'{p}'" for p in paths)
    return duckdb.sql(f"""
        SELECT "{c['mmsi']}"::BIGINT AS mmsi, "{c['base_date_time']}"::TIMESTAMP AS t,
               "{c['longitude']}"::DOUBLE AS lon, "{c['latitude']}"::DOUBLE AS lat, "{c['sog']}"::DOUBLE AS sog,
               "{c['vessel_name']}" AS vessel_name, "{c['imo']}" AS imo, "{c['call_sign']}" AS call_sign,
               TRY_CAST("{c['vessel_type']}" AS INT) AS vessel_type, TRY_CAST("{c['length']}" AS DOUBLE) AS length
        FROM read_csv([{files}], all_varchar=true, header=true)
        WHERE TRY_CAST("{c['mmsi']}" AS BIGINT) IS NOT NULL""").df()


def _mode(s: pd.Series):
    s = s.dropna()
    return s.mode().iloc[0] if len(s) else None


def window_summary(paths: list[Path], window: str, geo) -> pd.DataFrame:
    """Per MMSI: observation span, declared identity, and stationary records inside terminal zones."""
    obs = _observations(paths)
    agg = obs.groupby("mmsi").agg(first_seen_utc=("t", "min"), last_seen_utc=("t", "max"), n_records=("t", "size"),
                                  declared_name=("vessel_name", _mode), declared_imo_text=("imo", _mode),
                                  declared_call_sign=("call_sign", _mode), declared_type=("vessel_type", _mode),
                                  declared_length_m=("length", "max"))
    still = obs[obs["sog"] < STATIONARY_SOG_KN]
    terms = np.full(len(still), "", dtype=object)
    for z in geo.of_type("terminal_berth"):
        inside = shapely.contains_xy(z.geometry, still["lon"].to_numpy(), still["lat"].to_numpy())
        terms[inside & (terms == "")] = z.terminal_id
    still = still.assign(terminal=terms)
    at_term = still[still["terminal"] != ""]
    agg["stationary_records_in_terminal_zones"] = at_term.groupby("mmsi").size().reindex(agg.index).fillna(0).astype(int)
    agg["terminals_seen_stationary"] = at_term.groupby("mmsi")["terminal"].agg(lambda s: ";".join(sorted(set(s))))
    agg["window"] = window
    return agg.reset_index()


def build_lookup_packet(windows: dict[str, list[Path]], geo, min_length_m: float = 150.0) -> pd.DataFrame:
    """Vessels worth a manual look-up across all windows, one row per MMSI.

    Included: declared length >= ``min_length_m`` AND (declared AIS cargo type 70-79 OR
    stationary inside a terminal berth zone). Order: stationary at a terminal first, then
    declared cargo, then valid declared IMO. The required link-validity period is the union
    of all windows in which the MMSI was observed.
    """
    per = pd.concat([window_summary(p, w, geo) for w, p in windows.items()], ignore_index=True)
    g = per.groupby("mmsi")
    p = g.agg(first_seen_utc=("first_seen_utc", "min"), last_seen_utc=("last_seen_utc", "max"),
              n_records=("n_records", "sum"), declared_name=("declared_name", _mode),
              declared_imo_text=("declared_imo_text", _mode), declared_call_sign=("declared_call_sign", _mode),
              declared_type=("declared_type", _mode), declared_length_m=("declared_length_m", "max"),
              stationary_records_in_terminal_zones=("stationary_records_in_terminal_zones", "sum"),
              terminals_seen_stationary=("terminals_seen_stationary",
                                         lambda s: ";".join(sorted({t for v in s.dropna() for t in v.split(";") if t}))),
              windows_observed=("window", lambda s: ";".join(sorted(set(s))))).reset_index()
    p["declared_imo"] = p["declared_imo_text"].map(_int).astype("Int64")
    p["declared_imo_checksum_ok"] = p["declared_imo"].map(lambda i: imo_valid(None if pd.isna(i) else int(i)))
    p["mmsi_is_ship_station"] = p["mmsi"].map(lambda m: mmsi_valid(int(m)))
    p["declared_cargo_type"] = p["declared_type"].between(70, 79)
    long_hull = p["declared_length_m"] >= min_length_m
    p = p[long_hull & (p["declared_cargo_type"] | (p["stationary_records_in_terminal_zones"] > 0))].copy()
    p["tier"] = np.select([(p["stationary_records_in_terminal_zones"] > 0) & p["declared_cargo_type"],
                           p["stationary_records_in_terminal_zones"] > 0], ["A", "B"], "C")
    p["link_must_cover_utc"] = (p["first_seen_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ") + " .. "
                                + p["last_seen_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    p["where_to_look"] = " | ".join(f"{k}: {v}" for k, v in LOOKUP_SOURCES.items())
    for c in PACKET_HUMAN_FIELDS:
        p[c] = ""
    p = p.drop(columns=["declared_imo_text"]).sort_values(
        ["tier", "stationary_records_in_terminal_zones", "declared_imo_checksum_ok", "n_records"],
        ascending=[True, False, False, False]).reset_index(drop=True)
    p.insert(0, "packet_rank", np.arange(1, len(p) + 1))
    return p


def _next_id(ledger: pd.DataFrame) -> str:
    nums = ledger["evidence_id"].astype(str).str.extract(r"^EV(\d+)$")[0].dropna().astype(int)
    return f"EV{(nums.max() + 1 if len(nums) else 1):04d}"


def register_evidence(ledger_path: Path, evidence_dir: Path, capture: Path, *, kind: str, source_name: str,
                      source_record: str, retrieved_date: str, imo: str, mmsi: str = "", observed_value: str,
                      reviewer: str, valid_from_utc: str = "", valid_to_utc: str = "", notes: str = "",
                      span: tuple[pd.Timestamp, pd.Timestamp] | None = None,
                      today: pd.Timestamp | None = None) -> tuple[str, list[str]]:
    """Copy a human-saved capture into the evidence folder and append one ledger row.

    Refuses (raises ValueError, writes nothing) when the reviewer is not a named person, the
    capture does not exist, or the kind/source is outside the controlled vocabulary. Otherwise
    the row is written and the evidence-rule problems for it are returned; a row with problems
    is kept (the ledger is a record of what was looked up) but will not support verification.
    """
    if not reviewer_ok(reviewer):
        raise ValueError("reviewer must be the named person who performed the look-up")
    capture = Path(capture)
    if not capture.is_file():
        raise ValueError(f"capture file {capture} does not exist: save the source page first")
    sources = {"vessel_type": TYPE_SOURCES, "identifier_link": LINK_SOURCES}.get(kind)
    if sources is None or source_name not in sources:
        raise ValueError(f"kind must be vessel_type or identifier_link with a source in {sources or ''}")
    ledger = pd.read_csv(ledger_path, dtype=str) if ledger_path.exists() else pd.DataFrame(columns=EVIDENCE_COLUMNS)
    eid = _next_id(ledger)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    dest = evidence_dir / f"{eid}_{capture.name}"
    shutil.copy2(capture, dest)
    row = {"evidence_id": eid, "evidence_kind": kind, "source_name": source_name, "source_record": source_record,
           "retrieved_date": retrieved_date, "imo": imo, "mmsi": mmsi, "observed_value": observed_value,
           "valid_from_utc": valid_from_utc, "valid_to_utc": valid_to_utc, "reviewer": reviewer,
           "capture_file": dest.name, "capture_sha256": _sha256(dest), "notes": notes}
    pd.concat([ledger, pd.DataFrame([row])], ignore_index=True)[EVIDENCE_COLUMNS].to_csv(ledger_path, index=False)
    problems = _evidence_problems(pd.Series(row), kind, _int(imo), _int(mmsi), evidence_dir,
                                  today or pd.Timestamp.now(tz="UTC"), span)
    return eid, problems


def add_registry_row(registry_path: Path, ledger_path: Path, *, imo: str, mmsi: str, vessel_name: str,
                     vessel_category: str, type_evidence_id: str, link_evidence_id: str, valid_from_utc: str,
                     valid_to_utc: str, reviewer: str, verification_date: str, length_overall_m: str = "",
                     beam_m: str = "", capacity_teu: str = "", draft_m: str = "", notes: str = "") -> dict:
    """Append one registry row that CITES ledger rows a person recorded with register_evidence.

    Refuses (ValueError, nothing written) an unnamed/automated reviewer, evidence ids that are not in
    the ledger, or evidence recorded for a different IMO/MMSI. It does not judge the evidence: the
    cohort pipeline (build_real_cohort) applies the full rule and demotes anything that fails.
    ``source_confidence`` is 'high' only because the row cites type AND link evidence; whether that
    holds is decided by the rule, not here.
    """
    from portpulse.vessels.verification import REGISTRY_TEMPLATE
    if not reviewer_ok(reviewer):
        raise ValueError("reviewer must be the named person who did the look-ups")
    if not ledger_path.exists():
        raise ValueError("evidence ledger not found: record captures with register-evidence first")
    ledger = pd.read_csv(ledger_path, dtype=str).fillna("").set_index("evidence_id")
    for eid, kind in ((type_evidence_id, "vessel_type"), (link_evidence_id, "identifier_link")):
        if eid not in ledger.index:
            raise ValueError(f"{eid} is not in the evidence ledger")
        if ledger.loc[eid, "evidence_kind"] != kind:
            raise ValueError(f"{eid} is a {ledger.loc[eid, 'evidence_kind']} record, expected {kind}")
        if _int(ledger.loc[eid, "imo"]) != _int(imo):
            raise ValueError(f"{eid} was recorded for IMO {ledger.loc[eid, 'imo']}, not {imo}")
    if _int(ledger.loc[link_evidence_id, "mmsi"]) != _int(mmsi):
        raise ValueError(f"{link_evidence_id} was recorded for MMSI {ledger.loc[link_evidence_id, 'mmsi']}, not {mmsi}")
    row = dict.fromkeys(REGISTRY_TEMPLATE, "")
    row.update(imo=imo, mmsi=mmsi, vessel_name=vessel_name, vessel_category=vessel_category.strip().lower(),
               length_overall_m=length_overall_m, beam_m=beam_m, capacity_teu=capacity_teu, draft_m=draft_m,
               classification_source=f"{ledger.loc[type_evidence_id, 'source_name']}|{ledger.loc[link_evidence_id, 'source_name']}",
               matching_method="imo_exact", verification_date=verification_date, source_confidence="high",
               valid_from_utc=valid_from_utc, valid_to_utc=valid_to_utc, type_evidence_id=type_evidence_id,
               link_evidence_id=link_evidence_id, reviewer=reviewer, notes=notes)
    reg = pd.read_csv(registry_path, dtype=str) if registry_path.exists() else pd.DataFrame(columns=REGISTRY_TEMPLATE)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([reg, pd.DataFrame([row])], ignore_index=True)[REGISTRY_TEMPLATE].to_csv(registry_path, index=False)
    return row
