"""USACE Foreign Traffic Vessel Entrances & Clearances (E&C) adapter and IMO matching.

Schema confirmed on the 2023 release (Entrances_Clearances_2023.xlsx, sha256 1605e49d…, downloaded
2026-11-12 from the USACE NDC library, and its "Definition" sheet / data dictionary):
sheets "2023 Inbound" (TYPEDOC 0 = imports / entrances) and "2023 Outbound" (TYPEDOC 1 = exports /
clearances); ECDATE is a calendar DAY written mmydd with a single-digit year (e.g. 06313 =
2023-06-13), so the decade is supplied by the caller and checked; PORT 398 is "Port Authority of
New York and New Jersey, NY & NJ"; ICST and IMO are numeric codes; there is no time of day.
:func:`load` refuses a file whose required columns cannot be mapped unambiguously.

Matching rule (BTS PPFS uses the same identifiers: USACE inventory by IMO, ICST codes):
  * the AIS visit must carry exactly one AIS-declared IMO with a valid check digit (otherwise
    `no_reliable_identifier`, rejected);
  * E&C rows with that IMO at a New York/New Jersey Customs port with an entrance within ±3 days
    of the AIS terminal arrival, or a clearance within ±3 days of the AIS departure;
  * every matched row must carry the same ICST code (otherwise `ambiguous_icst`, rejected):
    310 -> government_supported_container, 338 -> government_supported_roro_container,
    other -> government_supported_non_container;
  * an IMO present in E&C without a call in the window gives `inventory_type_only`, which is NOT
    promoted to a government-supported tier.
Name-only matches are never used. Nothing here can produce `verified_container`: the MMSI-to-IMO
link still comes from the vessel's own AIS broadcast.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from portpulse.vessels.verification import imo_valid

ALIASES = {
    "date": ["ECDATE", "E_DATE", "C_DATE", "DATE", "ENTRANCE_DATE", "CLEARANCE_DATE", "ENTR_DATE", "CLEAR_DATE",
             "ENT_DATE", "CLR_DATE"],
    "port_code": ["PORT", "PORT_CODE", "PORTCODE", "CUSTOMS_PORT", "CUSTPORT"],
    "port_name": ["PORT_NAME", "PORTNAME", "PORT_DESC", "PORTDESC", "PORT_DESCRIPTION"],
    "vessel_name": ["VESSNAME", "VESSEL_NAME", "VESS_NAME", "NAME"],
    "rig": ["RIG", "VESSEL_TYPE", "TYPE"],
    "icst": ["ICST", "ICST_CODE", "ICSTCODE"],
    "imo": ["IMO", "IMO_NUM", "IMO_NUMBER", "IMONUM", "IMO_UPD"],
    "flag": ["FLAG", "FLAG_CTRY", "FLAG_COUNTRY"],
    "container": ["CONTAINER", "CONTAINER_IND", "CONTAINER_INDICATOR", "CONTAINER_FLAG"],
}
REQUIRED = ("date", "port_code", "icst", "imo")
NYNJ_PORT_CODES = {"398"}   # confirmed in the 2023 release: PORT_NAME "Port Authority of New York and New Jersey, NY & NJ"
NYNJ_PORT_NAME_TOKENS = ("NEW YORK", "NEWARK", "ELIZABETH", "BAYONNE", "PERTH AMBOY", "PORT NEWARK")
ICST_TIER = {310: "government_supported_container", 338: "government_supported_roro_container"}
WINDOW = pd.Timedelta(days=3)


class SchemaError(ValueError):
    """The file's columns cannot be mapped to the required fields unambiguously."""


def inspect(df: pd.DataFrame) -> dict:
    cols = {c.upper().strip(): c for c in df.columns}
    mapping, ambiguous = {}, {}
    for field, names in ALIASES.items():
        hits = [cols[n] for n in names if n in cols]
        if len(hits) == 1:
            mapping[field] = hits[0]
        elif len(hits) > 1:
            ambiguous[field] = hits
    return {"columns": list(df.columns), "mapping": mapping, "ambiguous": ambiguous,
            "missing_required": [f for f in REQUIRED if f not in mapping]}


TYPEDOC_KIND = {"0": "entrance", "1": "clearance"}


def parse_ecdate(values: pd.Series, year: int | None) -> pd.Series:
    """ECDATE -> UTC midnight of the calendar day. The 2023 format is mmydd (single-digit year):
    the year must be given and its last digit must equal y in every row. Other formats are parsed
    as ordinary dates."""
    v = values.astype(str).str.strip()
    five = v.str.fullmatch(r"\d{5}")
    if five.all():
        if year is None:
            raise SchemaError("ECDATE is mmydd (single-digit year): pass year= explicitly")
        if not (v.str[2].astype(int) == year % 10).all():
            raise SchemaError(f"ECDATE year digit disagrees with year={year}")
        d = pd.to_datetime(str(year) + v.str[:2] + v.str[3:], format="%Y%m%d", errors="coerce")
    elif five.any():
        raise SchemaError("ECDATE mixes mmydd and other formats")
    else:
        d = pd.to_datetime(v, errors="coerce")
    return d.dt.tz_localize("UTC")


def _read_tables(path: Path, kind: str) -> list[tuple[str, pd.DataFrame, str]]:
    if path.suffix.lower() not in (".xlsx", ".xls"):
        return [("", pd.read_csv(path, dtype=str, sep=None, engine="python"), kind)]
    out = []
    for sheet, df in pd.read_excel(path, sheet_name=None, dtype=str).items():
        cols = {c.upper().strip() for c in df.columns}
        if not {"ECDATE", "IMO"} <= cols and not ({"IMO"} <= cols and kind != "auto"):
            continue   # e.g. the "Definition" sheet
        k = kind
        if kind == "auto":
            td = df[[c for c in df.columns if c.upper().strip() == "TYPEDOC"][0]].dropna().astype(str).str.strip() \
                if "TYPEDOC" in cols else pd.Series(dtype=str)
            kinds = set(td.map(TYPEDOC_KIND))
            if len(kinds) != 1 or None in kinds or not len(td):
                raise SchemaError(f"sheet {sheet!r}: TYPEDOC does not give a single entrance/clearance kind")
            k = kinds.pop()
        out.append((sheet, df, k))
    if not out:
        raise SchemaError("no data sheet with ECDATE and IMO columns")
    return out


def load(path: str | Path, kind: str = "auto", year: int | None = None) -> tuple[pd.DataFrame, dict]:
    """Canonical E&C rows plus provenance. kind = 'entrance' | 'clearance' for a single table, or
    'auto' to take every data sheet and its kind from TYPEDOC (0 entrance, 1 clearance)."""
    if kind not in ("entrance", "clearance", "auto"):
        raise ValueError("kind must be 'entrance', 'clearance' or 'auto'")
    path = Path(path)
    frames, schemas = [], {}
    for sheet, raw, k in _read_tables(path, kind):
        part, rep = _canonical(raw, k, year)
        part["source_file"] = f"{path.name}[{sheet}]" if sheet else path.name
        frames.append(part)
        schemas[sheet or path.name] = {"kind": k, "rows": int(len(part)), **rep}
    out = pd.concat(frames, ignore_index=True)
    prov = {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "kind": kind,
            "year": year, "rows": int(len(out)), "tables": schemas,
            "rows_unparsed_date": int(out["date"].isna().sum()), "rows_missing_imo": int(out["imo"].isna().sum())}
    return out, prov


def _canonical(raw: pd.DataFrame, kind: str, year: int | None) -> tuple[pd.DataFrame, dict]:
    rep = inspect(raw)
    if rep["missing_required"] or any(f in rep["ambiguous"] for f in REQUIRED):
        raise SchemaError(f"cannot map required E&C fields: missing={rep['missing_required']}, "
                          f"ambiguous={ {k: v for k, v in rep['ambiguous'].items() if k in REQUIRED} }")
    out = pd.DataFrame({f: raw[c] for f, c in rep["mapping"].items()})
    out["kind"] = kind
    out["date"] = parse_ecdate(out["date"], year)
    out["imo"] = pd.to_numeric(out["imo"].str.replace("IMO", "", regex=False), errors="coerce").astype("Int64")
    out["icst"] = pd.to_numeric(out["icst"], errors="coerce").astype("Int64")
    out["source_row"] = range(len(out))   # 0-based data row within its sheet (header excluded)
    return out, rep


def nynj(ec: pd.DataFrame, port_codes: set[str] | None = None) -> pd.Series:
    """Rows at NY/NJ Customs ports: by explicit codes (preferred, confirm with the data dictionary)
    or by port-name tokens when no codes are given."""
    if port_codes is None:
        port_codes = NYNJ_PORT_CODES
    if port_codes:
        return ec["port_code"].astype(str).str.strip().isin(port_codes)
    if "port_name" not in ec:
        raise SchemaError("no port_name column: pass the NY/NJ Customs port codes explicitly")
    name = ec["port_name"].fillna("").str.upper()
    return name.apply(lambda s: any(t in s for t in NYNJ_PORT_NAME_TOKENS))


def ais_imo_for_visit(static_rows: pd.DataFrame) -> tuple[int | None, str]:
    """The single valid AIS-declared IMO during a visit, else (None, reason)."""
    imos = pd.to_numeric(static_rows["imo"].astype(str).str.upper().str.replace("IMO", "", regex=False),
                         errors="coerce").dropna().astype(int).unique()
    valid = [i for i in imos if imo_valid(int(i))]
    if len(valid) == 1 and len(imos) == 1:
        return int(valid[0]), "single_valid_ais_imo"
    if not len(imos):
        return None, "no_ais_imo"
    return None, "invalid_or_multiple_ais_imo"


def match_visit(imo: int | None, arrival_utc, departure_utc, ec: pd.DataFrame, nynj_mask: pd.Series) -> dict:
    if imo is None:
        return {"status": "no_reliable_identifier", "tier": "", "matched_rows": "", "icst": None}
    rows = ec[ec["imo"] == imo]
    if rows.empty:
        return {"status": "imo_not_in_inventory", "tier": "", "matched_rows": "", "icst": None}
    port = rows[nynj_mask.loc[rows.index]]
    ent = port[(port["kind"] == "entrance") & pd.notna(arrival_utc)
               & ((port["date"] - arrival_utc).abs() <= WINDOW)] if pd.notna(arrival_utc) else port.iloc[:0]
    clr = port[(port["kind"] == "clearance") & ((port["date"] - departure_utc).abs() <= WINDOW)] \
        if pd.notna(departure_utc) else port.iloc[:0]
    hit = pd.concat([ent, clr])
    codes = sorted(set(rows["icst"].dropna().astype(int)))
    if hit.empty:
        return {"status": "inventory_type_only", "tier": "", "matched_rows": "",
                "icst": codes[0] if len(codes) == 1 else None}
    hit_codes = sorted(set(hit["icst"].dropna().astype(int)))
    if len(hit_codes) != 1:
        return {"status": "ambiguous_icst", "tier": "", "icst": None,
                "matched_rows": ";".join(f"{r.source_file}#{r.source_row}" for r in hit.itertuples())}
    code = hit_codes[0]
    return {"status": "matched_imo_port_date", "tier": ICST_TIER.get(code, "government_supported_non_container"),
            "icst": code, "matched_rows": ";".join(f"{r.source_file}#{r.source_row}" for r in hit.itertuples()),
            "matched_dates": ";".join(f"{r.kind}:{r.date.date()}" for r in hit.itertuples())}
