"""Manual vessel verification against independent registries.

No independent registry may be bulk-downloaded or scraped under its terms (see
configs/data_sources.yml), so verification is a recorded MANUAL process:

1. :func:`build_worklist` lists the MMSIs seen in the clipped AIS sample with the identity
   they *declare* in AIS (IMO, name, call sign, declared type). Declared values only decide
   the order of look-ups; they are never evidence of vessel type.
2. A person looks each vessel up, by hand, in the sources below and fills one row per
   MMSI-IMO link in ``data/raw/vessel_registry.csv`` (columns as REGISTRY_TEMPLATE).
3. Every look-up is recorded as one row of an EVIDENCE LEDGER (``data/raw/vessel_evidence.csv``,
   columns EVIDENCE_COLUMNS) with a saved capture of the source page (PDF or screenshot) whose
   SHA-256 is recorded. Registry rows cite ledger rows by ``type_evidence_id`` and
   ``link_evidence_id``.
4. :func:`check_manual_registry` checks every claim of a high-confidence container
   classification against the ledger; :func:`apply_evidence_rule` demotes rows that fail.

A row reaches ``verified_container`` only if ALL of these hold (otherwise it is demoted):
  identifiers  IMO has a valid check digit; MMSI is 9 digits with an ITU ship-station MID (201-775)
  reviewer     a named person (blank, "test", or automated reviewers such as AI/script/bot are refused)
  dates        verification_date is a real date not in the future; registry valid_from < valid_to
               and the period covers every AIS observation of the MMSI
  type         ledger row of kind vessel_type from IMO GISIS or Equasis, for the same IMO, whose
               observed value is a container-ship type, whose source_record is a URL on that
               source's own domain, retrieved on a real past date by a named reviewer
  link         ledger row of kind identifier_link from a DIFFERENT source (ITU MARS, Equasis or
               IMO GISIS), whose observed value names exactly this MMSI and IMO, with a stated
               validity period covering every AIS observation
  provenance   each cited ledger row has a capture file that exists and matches its SHA-256
  no conflict  no other ledger row gives this IMO a non-container type; a ledger link pairing
               this IMO with another MMSI (or this MMSI with another IMO) is accepted only as a
               SUCCESSIVE assignment: both periods stated, not overlapping, valid identifiers, and the
               other link itself fully evidenced. Otherwise the row is conflicting (fail closed).
A source name, a free-text note or any other non-empty string is never accepted as evidence
on its own. Software cannot detect a carefully forged capture: the ledger makes every claim
checkable and attributable; it does not make it true.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd

from portpulse.quality.checks import imo_checksum_ok

LOOKUP_SOURCES = {
    "IMO GISIS Ship and Company Particulars": "https://gisis.imo.org/Public/SHIPS/Default.aspx",
    "Equasis": "https://www.equasis.org",
    "ITU MARS ship station search": "https://www.itu.int/mmsapp/ShipStation/list",
}
REGISTRY_TEMPLATE = ["imo", "mmsi", "vessel_name", "vessel_category", "length_overall_m", "beam_m", "capacity_teu",
                     "draft_m", "classification_source", "matching_method", "verification_date",
                     "source_confidence", "valid_from_utc", "valid_to_utc", "type_evidence_id",
                     "link_evidence_id", "reviewer", "notes"]
EVIDENCE_COLUMNS = ["evidence_id", "evidence_kind", "source_name", "source_record", "retrieved_date", "imo", "mmsi",
                    "observed_value", "valid_from_utc", "valid_to_utc", "reviewer", "capture_file",
                    "capture_sha256", "notes"]
# Controlled vocabulary: exact source names and the domains their records must come from.
TYPE_SOURCES = {"IMO GISIS": ("gisis.imo.org",), "Equasis": ("equasis.org",)}
LINK_SOURCES = {"ITU MARS": ("itu.int",), "Equasis": ("equasis.org",), "IMO GISIS": ("gisis.imo.org",)}
CONTAINER_TYPES = {"container ship", "container ship (fully cellular)",
                   "container ship (fully cellular/ro-ro facility)", "containership"}
AUTOMATED_REVIEWER = re.compile(r"\b(ai|claude|gpt|llm|bot|script|automated?|auto|generated|pipeline|test)\b", re.I)
CARGO_DECLARED = set(range(70, 80))   # AIS ship-and-cargo type "cargo"; container ships usually declare 70-79


def build_worklist(static: pd.DataFrame, first_seen: pd.Series, last_seen: pd.Series) -> pd.DataFrame:
    """One row per MMSI to look up, most likely container candidates first."""
    w = static.copy()
    # The adapter keeps static fields as text; AIS timestamps are keyed by integer MMSI.
    key = pd.to_numeric(w["mmsi"], errors="coerce").astype("Int64")
    first_seen = pd.Series(first_seen.to_numpy(), index=first_seen.index.astype("int64"))
    last_seen = pd.Series(last_seen.to_numpy(), index=last_seen.index.astype("int64"))
    w["first_seen_utc"] = key.map(first_seen)
    w["last_seen_utc"] = key.map(last_seen)
    vt = pd.to_numeric(w.get("vesseltype"), errors="coerce")
    length = pd.to_numeric(w.get("length"), errors="coerce")
    imo = pd.to_numeric(w.get("imo", pd.Series(dtype=str)).astype(str).str.upper()
                        .str.replace("IMO", "", regex=False), errors="coerce").astype("Int64")
    w["declared_imo"] = imo
    w["declared_imo_checksum_ok"] = imo_checksum_ok(imo) & imo.notna()
    w["declared_cargo_type"] = vt.isin(CARGO_DECLARED)
    # Priority (look-up order only): declared cargo type, long hull, valid declared IMO.
    w["lookup_priority"] = (w["declared_cargo_type"].astype(int) * 4 + (length >= 150).fillna(False).astype(int) * 2
                            + w["declared_imo_checksum_ok"].astype(int))
    w["status"] = "not_looked_up"
    for col in ("gisis_or_equasis_ship_type", "mars_or_equasis_mmsi_link", "lookup_date", "reviewer"):
        w[col] = ""
    return w.sort_values(["lookup_priority", "n_records"], ascending=False).reset_index(drop=True)


def _text(value) -> str:
    """Cell as stripped text; missing values (NaN/None/NA) become ''."""
    return "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value).strip()


def _date(value) -> pd.Timestamp | None:
    t = _text(value)
    if not t:
        return None
    try:
        ts = pd.Timestamp(t)
    except (ValueError, TypeError):
        return None
    if pd.isna(ts):
        return None
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _int(value) -> int | None:
    t = _text(value).upper().replace("IMO", "").strip()
    if not t:
        return None
    try:
        f = float(t)
    except ValueError:
        return None
    return int(f) if f.is_integer() else None


def imo_valid(imo: int | None) -> bool:
    return imo is not None and bool(imo_checksum_ok(pd.Series([imo], dtype="Int64")).iloc[0]) and 1_000_000 <= imo <= 9_999_999


def mmsi_valid(mmsi: int | None) -> bool:
    """Nine-digit ship-station MMSI whose leading three digits are an ITU MID (201-775)."""
    return mmsi is not None and 100_000_000 <= mmsi <= 999_999_999 and 201 <= mmsi // 1_000_000 <= 775


def reviewer_ok(name) -> bool:
    t = _text(name)
    return len(t) >= 2 and not AUTOMATED_REVIEWER.search(t)


def _url_on(record, domains) -> bool:
    m = re.match(r"^https://([^/?#]+)", _text(record))
    return bool(m) and any(m.group(1).lower() == d or m.group(1).lower().endswith("." + d) for d in domains)


def parse_link_value(value) -> tuple[int | None, int | None]:
    """'MMSI=636092898;IMO=9718935' -> (636092898, 9718935)."""
    fields = dict(part.split("=", 1) for part in _text(value).replace(" ", "").upper().split(";") if "=" in part)
    return _int(fields.get("MMSI")), _int(fields.get("IMO"))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _covers(start, end, span) -> bool:
    return start is not None and end is not None and span is not None and start <= span[0] and span[1] <= end


def _evidence_problems(ev: pd.Series, kind: str, imo: int, mmsi: int, evidence_dir: Path | None,
                       today: pd.Timestamp, span) -> list[str]:
    p = []
    sources = TYPE_SOURCES if kind == "vessel_type" else LINK_SOURCES
    eid = _text(ev.get("evidence_id"))
    if _text(ev.get("evidence_kind")) != kind:
        p.append(f"{eid}: evidence_kind is {_text(ev.get('evidence_kind'))!r}, expected {kind!r}")
    src = _text(ev.get("source_name"))
    if src not in sources:
        p.append(f"{eid}: source {src!r} is not an accepted {kind} source {sorted(sources)}")
    elif not _url_on(ev.get("source_record"), sources[src]):
        p.append(f"{eid}: source_record is not an https URL on {sources[src]}")
    retrieved = _date(ev.get("retrieved_date"))
    if retrieved is None or retrieved > today:
        p.append(f"{eid}: retrieved_date missing, invalid or in the future")
    if not reviewer_ok(ev.get("reviewer")):
        p.append(f"{eid}: reviewer must be a named person")
    capture, sha = _text(ev.get("capture_file")), _text(ev.get("capture_sha256")).lower()
    if not capture or not re.fullmatch(r"[0-9a-f]{64}", sha):
        p.append(f"{eid}: capture file and SHA-256 required")
    elif evidence_dir is None or not (evidence_dir / capture).is_file():
        p.append(f"{eid}: capture file {capture!r} not found")
    elif _sha256(evidence_dir / capture) != sha:
        p.append(f"{eid}: capture file does not match its recorded SHA-256 (altered or fabricated)")
    if kind == "vessel_type":
        if _int(ev.get("imo")) != imo:
            p.append(f"{eid}: type evidence is for IMO {_text(ev.get('imo'))}, not {imo}")
        if _text(ev.get("observed_value")).lower() not in CONTAINER_TYPES:
            p.append(f"{eid}: observed type {_text(ev.get('observed_value'))!r} is not a container-ship type")
    else:
        m, i = parse_link_value(ev.get("observed_value"))
        if (m, i) != (mmsi, imo):
            p.append(f"{eid}: link evidence shows MMSI={m} IMO={i}, registry row has MMSI={mmsi} IMO={imo}")
        vf, vt = _date(ev.get("valid_from_utc")), _date(ev.get("valid_to_utc"))
        if vf is None or vt is None or vf >= vt:
            p.append(f"{eid}: link validity period missing or invalid")
        elif span is not None and not _covers(vf, vt, span):
            p.append(f"{eid}: link validity does not cover the AIS observations")
    return p


def _overlap(a_from, a_to, b_from, b_to) -> bool:
    """Half-open intervals [from, to) overlap."""
    return a_from < b_to and b_from < a_to


def _conflicts(evidence: pd.DataFrame, imo: int, mmsi: int, period: tuple | None = None,
               evidence_dir: Path | None = None, today: pd.Timestamp | None = None) -> list[str]:
    """Evidence that contradicts 'IMO ``imo`` used MMSI ``mmsi`` during ``period``'.

    Ship type: any ledger row giving this IMO a non-container type is a conflict.
    Identity: another ledger link pairing this IMO with a different MMSI, or this MMSI with a
    different IMO, is a *competing assignment*. MMSIs legitimately change (flag change,
    re-registration), so a competing assignment is accepted only when ALL hold:
      * both validity periods are stated and valid, and they do NOT overlap;
      * the competing link names valid identifiers (IMO check digit, ship-station MMSI);
      * the competing link itself passes the evidence checks (accepted source on its own
        domain, named reviewer, capture matching its SHA-256).
    Overlapping periods are a contradiction; anything that cannot be checked (missing dates,
    invalid identifiers, unsupported competing record) is reported as an unresolved conflict.
    Every message starts with 'conflict', so apply_evidence_rule marks the row conflicting.
    """
    p = []
    today = today or pd.Timestamp.now(tz="UTC")
    types = evidence[(evidence["evidence_kind"] == "vessel_type") & (evidence["imo"].map(_int) == imo)]
    other = types[~types["observed_value"].map(lambda v: _text(v).lower() in CONTAINER_TYPES)]
    for e in other.itertuples():
        p.append(f"conflict: {e.evidence_id} gives IMO {imo} type {_text(e.observed_value)!r}")
    vf, vt = period if period is not None else (None, None)
    links = evidence[evidence["evidence_kind"] == "identifier_link"]
    for _, e in links.iterrows():
        m, i = parse_link_value(e["observed_value"])
        if not ((m == mmsi and i != imo) or (i == imo and m != mmsi)):
            continue
        eid = _text(e["evidence_id"])
        what = f"{eid} links MMSI={m} to IMO={i}"
        if not (imo_valid(i) and mmsi_valid(m)):
            p.append(f"conflict (unresolved): {what}, an invalid identifier; cannot be ruled out")
            continue
        ef, et = _date(e["valid_from_utc"]), _date(e["valid_to_utc"])
        if None in (vf, vt, ef, et) or vf >= vt or ef >= et:
            p.append(f"conflict (unresolved): {what}; validity dates missing or invalid, overlap cannot be ruled out")
            continue
        if _overlap(vf, vt, ef, et):
            p.append(f"conflict: {what} during an overlapping period ({ef.date()}..{et.date()})")
            continue
        support = _evidence_problems(e, "identifier_link", i, m, evidence_dir, today, None)
        if support:
            p.append(f"conflict (unresolved): successive assignment {what} is not supported by valid evidence "
                     f"({support[0]})")
    return p


def check_manual_registry(reg: pd.DataFrame, evidence: pd.DataFrame | None = None,
                          observed: dict | None = None, evidence_dir: str | Path | None = None,
                          today: pd.Timestamp | None = None) -> pd.DataFrame:
    """Problems with every registry row that claims a high-confidence container classification.

    ``observed`` maps MMSI -> (first, last) AIS timestamp; when given, validity periods must
    cover it. Returns one row per problem (empty frame = every claim is supported).
    """
    today = today or pd.Timestamp.now(tz="UTC")
    evidence = (evidence if evidence is not None else pd.DataFrame(columns=EVIDENCE_COLUMNS)).copy()
    for c in EVIDENCE_COLUMNS:
        if c not in evidence.columns:
            evidence[c] = ""
    evidence["evidence_id"] = evidence["evidence_id"].map(_text)
    dup = evidence["evidence_id"][evidence["evidence_id"].duplicated() & (evidence["evidence_id"] != "")]
    edir = Path(evidence_dir) if evidence_dir else None
    rows = []
    for i, r in reg.iterrows():
        def add(problem, _i=i, _r=r):
            rows.append({"row": _i, "imo": _text(_r.get("imo")), "mmsi": _text(_r.get("mmsi")), "problem": problem})
        if not _text(r.get("verification_date")):
            add("verification_date missing")
        claims = _text(r.get("vessel_category")).lower() == "container" and _text(r.get("source_confidence")) == "high"
        if not claims:
            continue
        imo, mmsi = _int(r.get("imo")), _int(r.get("mmsi"))
        if not imo_valid(imo):
            add(f"IMO {_text(r.get('imo'))} fails its check digit or is not 7 digits")
        if not mmsi_valid(mmsi):
            add(f"MMSI {_text(r.get('mmsi'))} is not a 9-digit ship-station MMSI")
        if _text(r.get("matching_method")) != "imo_exact":
            add("high confidence requires matching_method = imo_exact")
        if not reviewer_ok(r.get("reviewer")):
            add("registry row needs a named human reviewer")
        vdate = _date(r.get("verification_date"))
        if _text(r.get("verification_date")) and (vdate is None or vdate > today):
            add("verification_date invalid or in the future")
        vf, vt = _date(r.get("valid_from_utc")), _date(r.get("valid_to_utc"))
        span = (observed or {}).get(mmsi)
        if vf is None or vt is None or vf >= vt:
            add("registry validity period missing or invalid")
        elif span is not None and not _covers(vf, vt, span):
            add("registry validity does not cover the AIS observations of this MMSI")
        found = {}
        for kind, col in (("vessel_type", "type_evidence_id"), ("identifier_link", "link_evidence_id")):
            eid = _text(r.get(col))
            match = evidence[evidence["evidence_id"] == eid] if eid else evidence.iloc[:0]
            if not eid:
                add(f"{col} missing")
            elif len(match) != 1 or eid in set(dup):
                add(f"{col} {eid!r} not found exactly once in the evidence ledger")
            else:
                found[kind] = match.iloc[0]
                for prob in _evidence_problems(match.iloc[0], kind, imo, mmsi, edir, today, span):
                    add(prob)
        if len(found) == 2 and _text(found["vessel_type"]["source_name"]) == _text(found["identifier_link"]["source_name"]):
            add("type and link evidence come from the same source; independent sources are required")
        if imo is not None and mmsi is not None:
            for prob in _conflicts(evidence, imo, mmsi, (vf, vt), edir, today):
                add(prob)
    return pd.DataFrame(rows, columns=["row", "imo", "mmsi", "problem"])


def apply_evidence_rule(reg: pd.DataFrame, problems: pd.DataFrame) -> pd.DataFrame:
    """Demote rows with problems: conflicts -> category 'conflicting_evidence' (ambiguous);
    anything else -> source_confidence 'insufficient_evidence' (at best probable_container)."""
    out = reg.copy()
    out["evidence_check"] = "passed"
    for i, g in problems.groupby("row"):
        if g["problem"].str.startswith("conflict").any():
            out.loc[i, "vessel_category"] = "conflicting_evidence"
            out.loc[i, "evidence_check"] = "conflict"
        else:
            out.loc[i, "source_confidence"] = "insufficient_evidence"
            out.loc[i, "evidence_check"] = "insufficient"
    return out
