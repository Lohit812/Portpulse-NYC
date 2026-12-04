"""Structured human event review: one row per (visit, review item, reviewer).

The packet is filled ONLY by people. Two kinds of evidence are kept apart:

* ``manual_ais_track_review``  a person judged the detector's output on the same AIS track.
  This yields REVIEW AGREEMENT, never accuracy.
* ``independent_operational_record``  a record not derived from AIS (terminal berth log, port
  movement record, VTS report) gives the event. Such a row can CONFIRM an event only if
  (see :func:`independent_status`):
    1. the reviewer states the record and the detection are the same operational event
       (``same_event_confirmed = yes``) and gives the record's id, vessel IMO and retrieval date;
    2. the record's event type is COMPATIBLE with the detector's event definition
       (REFERENCE_EVENT_TYPES);
    3. the record names the same vessel (IMO) and, for terminal events, the same terminal;
    4. the record's timestamp lies inside the detector's plausible interval widened by
       INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES plus the record's own stated uncertainty.
  Failing 1-3 gives an ``independent_record_*`` status; failing 4 gives
  ``independent_record_disagreement``. These are UNRESOLVED and never confirm the event,
  whatever the reviewer's ``decision`` says. The reference timestamp is always retained.

Rows from different reviewers that disagree (decision, reference time or terminal) are a
``review_conflict``; nothing is averaged or overridden automatically.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from portpulse.vessels.verification import imo_valid, reviewer_ok

ITEMS = ("harbor_entry", "entry_is_seaward", "ais_coverage", "anchorage", "terminal_assignment", "terminal_arrival")
TIMED_ITEMS = ("harbor_entry", "terminal_arrival")
INDEPENDENT_ITEMS = ("harbor_entry", "terminal_arrival", "terminal_assignment")
DECISIONS = ("accepted", "rejected", "not_observable", "not_applicable")
EVIDENCE_TYPES = ("manual_ais_track_review", "independent_operational_record")
DISAGREEMENT_REASONS = ("wrong_time", "event_did_not_occur", "event_missed", "wrong_terminal", "wrong_berth_zone",
                        "not_seaward_entry", "ais_gap_hides_event", "anchorage_misclassified", "uncertainty_too_narrow",
                        "other")
# Operational events that correspond to each detector event definition.
#   harbor_entry     = first inbound crossing of the COLREGS demarcation line (33 CFR 80.165).
#                      Only a record of crossing THAT line is the same event. Pilot boarding happens
#                      seaward at the pilot station; sea-buoy passage is a different point; an ETA is a plan.
#   terminal_arrival = vessel first stationary inside a terminal berth zone (AIS). All-fast / first
#                      line ashore / berthed records mark the same operation (mooring completes
#                      minutes after the vessel stops alongside). Pilot disembarkation, anchorage
#                      arrival, schedules and gate events are different events.
#   terminal_assignment = which terminal the vessel berthed at; any compatible berthing record
#                      with a terminal identity.
REFERENCE_EVENT_TYPES = {
    "harbor_entry": ("entry_line_crossing_record",),
    "terminal_arrival": ("all_fast", "first_line_ashore", "berthed_record"),
    "terminal_assignment": ("all_fast", "first_line_ashore", "berthed_record", "berth_assignment_record"),
}
KNOWN_INCOMPATIBLE_EVENT_TYPES = ("pilot_boarding", "pilot_disembarkation", "sea_buoy_passage", "anchorage_arrival",
                                  "eta", "scheduled_arrival", "gate_in", "berth_departure", "notice_of_arrival")
# Agreement tolerance. 30 min is the detector's own acceptance limit for an event interval
# (events.primary_max_interval_minutes) and the AIS gap threshold (quality.gap_minutes): a
# disagreement larger than the uncertainty the study already accepts is material. The tolerance
# is added OUTSIDE the detector's plausible interval and widened by the record's own stated
# uncertainty, so a precise record is compared against everything the detector claims to know.
INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES = 30.0
AGREES = "independent_record_agrees"
DISAGREES = "independent_record_disagreement"
UNRESOLVED_INDEPENDENT = (DISAGREES, "independent_record_incompatible_definition", "independent_record_not_same_event",
                          "independent_record_vessel_mismatch", "independent_record_terminal_mismatch")

CONTEXT_COLUMNS = ["priority_rank", "visit_id", "vessel_identifier", "ais_declared_name", "vessel_status",
                   "vessel_prescreen", "item", "detected_value", "detected_terminal_id", "detected_estimated_utc",
                   "detected_earliest_utc", "detected_latest_utc", "detected_interval_minutes", "detected_detail",
                   "figure"]
REFERENCE_COLUMNS = ["reference_record_id", "reference_event_type", "reference_event_utc",
                     "reference_uncertainty_minutes", "reference_vessel_imo", "reference_terminal_id",
                     "same_event_confirmed", "reference_retrieved_date"]
HUMAN_COLUMNS = ["decision", "corrected_value", "corrected_estimated_utc", "corrected_earliest_utc",
                 "corrected_latest_utc", "uncertainty_minutes", "terminal_identity", "evidence_type",
                 "evidence_source", *REFERENCE_COLUMNS, "disagreement_reason", "reviewer_name",
                 "reviewer_affiliation", "review_date", "notes"]
COLUMNS = CONTEXT_COLUMNS + HUMAN_COLUMNS


def _t(v) -> str:
    return "" if v is None or pd.isna(v) else pd.Timestamp(v).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(v) -> str:
    return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v).strip()


def _ts(v):
    t = pd.to_datetime(_text(v) or None, utc=True, errors="coerce")
    return None if t is None or pd.isna(t) else t


def _num(v):
    try:
        return float(_text(v))
    except ValueError:
        return None


def with_all_columns(labels: pd.DataFrame) -> pd.DataFrame:
    """Older label files lack the reference columns; treat them as blank."""
    out = labels.copy()
    for c in COLUMNS:
        if c not in out.columns:
            out[c] = ""
    return out.fillna("")


def build_rows(visit: pd.Series, events: pd.DataFrame, trace: pd.DataFrame, gap_minutes: float,
               context: dict) -> list[dict]:
    """Context rows (human columns blank) for one visit from the frozen detector's outputs."""
    ev = events[events["visit_id"] == visit["visit_id"]]
    tr = trace[trace["visit_id"] == visit["visit_id"]].sort_values("timestamp_utc")

    def first(kind):
        e = ev[ev["event_type"] == kind]
        return e.iloc[0] if len(e) else None

    entry, arr = first("harbor_entry"), first("terminal_arrival")
    gaps = tr["gap_minutes_before"].fillna(0)
    anch = ev[ev["event_type"] == "anchorage_start"]
    terminal = _text(visit.get("terminal_id"))
    rows = []

    def add(item, value, e=None, detail=""):
        rows.append({**context, "item": item, "detected_value": value, "detected_terminal_id": terminal,
                     "detected_estimated_utc": _t(e["estimated_timestamp_utc"]) if e is not None else "",
                     "detected_earliest_utc": _t(e["earliest_plausible_timestamp_utc"]) if e is not None else "",
                     "detected_latest_utc": _t(e["latest_plausible_timestamp_utc"]) if e is not None else "",
                     "detected_interval_minutes": round(float(e["interval_minutes"]), 1) if e is not None else "",
                     "detected_detail": detail, **dict.fromkeys(HUMAN_COLUMNS, "")})

    add("harbor_entry", "detected" if entry is not None else "not_detected", entry,
        f"edge={_text(entry['boundary_edge'])}; confidence={_text(entry['confidence_category'])}" if entry is not None
        else "no inbound harbour-boundary crossing in the data window")
    add("entry_is_seaward", _text(entry["crossing_class"]) if entry is not None else "no_entry",
        None, "seaward = crossed the documented COLREGS line (33 CFR 80.165); closure = river/other edge")
    add("ais_coverage", f"{len(tr)} points; longest gap {gaps.max():.0f} min",
        None, f"gaps > {gap_minutes:.0f} min: {int((gaps > gap_minutes).sum())}; "
              f"span {_t(tr['timestamp_utc'].min())} .. {_t(tr['timestamp_utc'].max())}")
    add("anchorage", f"{len(anch)} episode(s); {float(visit.get('anchorage_hours_inferred') or 0):.1f} h",
        None, "; ".join(f"{_text(a.zone_name)} from {_t(a.estimated_timestamp_utc)}" for a in anch.itertuples())
        or "no anchorage episode detected")
    add("terminal_assignment", terminal or "none",
        None, f"zone={_text(arr['zone_name'])}" if arr is not None else "no terminal arrival detected")
    add("terminal_arrival", "detected" if arr is not None else "not_detected", arr,
        f"confidence={_text(arr['confidence_category'])}; quality={_text(arr['quality_status'])}"
        if arr is not None else "")
    return rows


def _filled(r) -> bool:
    return any(_text(r.get(c)) for c in HUMAN_COLUMNS)


def validate(labels: pd.DataFrame, today: pd.Timestamp | None = None) -> pd.DataFrame:
    """Problems in rows where a reviewer has entered anything. Blank rows are simply unreviewed.
    A row with any problem is not counted anywhere."""
    labels = with_all_columns(labels)
    today = today or pd.Timestamp.now(tz="UTC")
    out = []
    for i, r in labels.iterrows():
        if not _filled(r):
            continue

        def add(msg, _i=i, _r=r):
            out.append({"row": _i, "visit_id": _text(_r.get("visit_id")), "item": _text(_r.get("item")), "problem": msg})
        item = _text(r.get("item"))
        if not reviewer_ok(r.get("reviewer_name")):
            add("reviewer_name must be the named person who reviewed (automated reviewers are refused)")
        d = _ts(r.get("review_date"))
        if d is None or d > today:
            add("review_date missing, invalid or in the future")
        dec = _text(r.get("decision"))
        if dec not in DECISIONS:
            add(f"decision must be one of {DECISIONS}")
        ev = _text(r.get("evidence_type"))
        if ev not in EVIDENCE_TYPES:
            add(f"evidence_type must be one of {EVIDENCE_TYPES}")
        if not _text(r.get("evidence_source")):
            add("evidence_source required (figure/trace reviewed, or the operational record cited)")
        if ev == "independent_operational_record":
            if item not in INDEPENDENT_ITEMS:
                add(f"independent records apply only to {INDEPENDENT_ITEMS}")
            for c in ("reference_record_id", "reference_event_type", "reference_retrieved_date"):
                if not _text(r.get(c)):
                    add(f"incomplete reference evidence: {c} required")
            if _ts(r.get("reference_retrieved_date")) is None and _text(r.get("reference_retrieved_date")):
                add("reference_retrieved_date is not a date")
            ret = _ts(r.get("reference_retrieved_date"))
            if ret is not None and ret > today:
                add("reference_retrieved_date in the future")
            imo = _num(r.get("reference_vessel_imo"))
            if imo is None or not imo_valid(int(imo)):
                add("incomplete reference evidence: reference_vessel_imo must be the IMO named in the record")
            if _text(r.get("same_event_confirmed")) not in ("yes", "no"):
                add("same_event_confirmed must be 'yes' or 'no' (does the record describe this detected event?)")
            if item in TIMED_ITEMS and _ts(r.get("reference_event_utc")) is None:
                add("incomplete reference evidence: reference_event_utc (the record's timestamp, UTC) required")
            unc = _num(r.get("reference_uncertainty_minutes"))
            if unc is None or unc < 0:
                add("reference_uncertainty_minutes required (>= 0; the record's own time resolution)")
            if item in ("terminal_arrival", "terminal_assignment") and not _text(r.get("reference_terminal_id")):
                add("incomplete reference evidence: reference_terminal_id required for terminal events")
        elif any(_text(r.get(c)) for c in REFERENCE_COLUMNS):
            add("reference_* fields belong only to independent_operational_record rows")
        if dec == "rejected" and _text(r.get("disagreement_reason")) not in DISAGREEMENT_REASONS:
            add(f"a rejected item needs disagreement_reason in {DISAGREEMENT_REASONS}")
        est, lo, hi = (_ts(r.get(c)) for c in ("corrected_estimated_utc", "corrected_earliest_utc", "corrected_latest_utc"))
        if any(_text(r.get(c)) for c in ("corrected_estimated_utc", "corrected_earliest_utc", "corrected_latest_utc")):
            if item not in TIMED_ITEMS:
                add("corrected timestamps only apply to harbor_entry or terminal_arrival")
            elif est is None or lo is None or hi is None or not (lo <= est <= hi):
                add("corrected timestamp needs estimated, earliest and latest with earliest <= estimated <= latest")
        unc = _text(r.get("uncertainty_minutes"))
        if unc and (_num(unc) is None or _num(unc) < 0):
            add("uncertainty_minutes must be a number >= 0")
        if item == "terminal_assignment" and dec == "rejected" and not _text(r.get("terminal_identity")):
            add("a rejected terminal assignment needs terminal_identity (the terminal the reviewer saw, or 'none')")
    return pd.DataFrame(out, columns=["row", "visit_id", "item", "problem"])


def independent_status(r, visit_imo: int | None = None) -> tuple[str, float | None]:
    """Agreement of one VALID independent row with the detection: (status, reference - detected minutes)."""
    item = _text(r.get("item"))
    if _text(r.get("same_event_confirmed")) != "yes":
        return "independent_record_not_same_event", None
    if _text(r.get("reference_event_type")) not in REFERENCE_EVENT_TYPES.get(item, ()):
        return "independent_record_incompatible_definition", None
    if visit_imo is None or int(_num(r.get("reference_vessel_imo")) or 0) != visit_imo:
        return "independent_record_vessel_mismatch", None
    if item in ("terminal_arrival", "terminal_assignment") and \
            _text(r.get("reference_terminal_id")) != _text(r.get("detected_terminal_id")):
        return "independent_record_terminal_mismatch", None
    if item not in TIMED_ITEMS:
        return AGREES, None
    ref, est = _ts(r.get("reference_event_utc")), _ts(r.get("detected_estimated_utc"))
    lo, hi = _ts(r.get("detected_earliest_utc")), _ts(r.get("detected_latest_utc"))
    if est is None or lo is None or hi is None:                 # detector found no event to confirm
        return DISAGREES, None
    diff = (ref - est).total_seconds() / 60
    slack = pd.Timedelta(minutes=INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES + (_num(r.get("reference_uncertainty_minutes")) or 0))
    return (AGREES if lo - slack <= ref <= hi + slack else DISAGREES), diff


def _imo_of(vessel_identifier: str) -> int | None:
    v = _text(vessel_identifier)
    return int(v[3:]) if v.startswith("IMO") and v[3:].isdigit() else None


def item_conflicts(rows: pd.DataFrame) -> bool:
    """True if valid rows for one (visit, item) disagree: different decisions, duplicate rows from one
    reviewer, independent reference times further apart than the tolerance, or different terminals."""
    if len(rows) < 2:
        return False
    if rows["reviewer_name"].duplicated().any() or rows["decision"].nunique() > 1:
        return True
    ind = rows[rows["evidence_type"] == "independent_operational_record"]
    times = [t for t in ind["reference_event_utc"].map(_ts) if t is not None]
    if times and (max(times) - min(times)) > pd.Timedelta(minutes=INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES):
        return True
    if ind["reference_terminal_id"].map(_text).replace("", np.nan).dropna().nunique() > 1:
        return True
    terms = rows["terminal_identity"].map(_text).replace("", np.nan).dropna()
    return terms.nunique() > 1


def visit_review(labels: pd.DataFrame | None, visit_id: str, vessel_identifier: str,
                 detected: dict | None = None) -> dict:
    """Review outcome for one visit from VALID rows only.

    ``detected`` = {"harbor_entry": (est, earliest, latest), "terminal_arrival": (...), "terminal_id": str}
    from the detector's own outputs. When given it REPLACES the context copied into the label file,
    so an edited label file cannot move the detection to match a record.

    status: not_human_reviewed | review_conflict:<item> | review_rejected:<item> |
            independent_record_<problem>:<item> | review_incomplete | manual_ais_review_accepted |
            independent_record_confirmed
    """
    out = {"status": "not_human_reviewed", "reviewers": [], "reference": {}}
    if labels is None or labels.empty:
        return out
    labels = with_all_columns(labels)
    bad = set(validate(labels)["row"])
    g = labels[(labels["visit_id"] == visit_id) & ~labels.index.isin(bad)]
    g = g[g["decision"].map(_text) != ""].copy()
    if g.empty:
        return out
    if detected is not None:
        g["vessel_identifier"] = vessel_identifier
        g["detected_terminal_id"] = _text(detected.get("terminal_id"))
        for item in TIMED_ITEMS:
            est, lo, hi = (_t(x) for x in detected.get(item, (None, None, None)))
            m = g["item"] == item
            g.loc[m, "detected_estimated_utc"], g.loc[m, "detected_earliest_utc"], g.loc[m, "detected_latest_utc"] = est, lo, hi
    out["reviewers"] = sorted(set(g["reviewer_name"].map(_text)))
    for item, rows in g.groupby("item"):
        if item_conflicts(rows):
            out["status"] = f"review_conflict:{item}"
            return out
    rejected = g[g["decision"] == "rejected"]
    if len(rejected):
        out["status"] = f"review_rejected:{rejected['item'].iloc[0]}"
        return out
    imo = _imo_of(vessel_identifier)
    agreed = set()
    for _, r in g[g["evidence_type"] == "independent_operational_record"].iterrows():
        status, diff = independent_status(r, imo)
        out["reference"][r["item"]] = {"reference_event_utc": _text(r["reference_event_utc"]),
                                       "reference_event_type": _text(r["reference_event_type"]),
                                       "reference_record_id": _text(r["reference_record_id"]),
                                       "reference_minus_detected_minutes": diff, "agreement": status}
        if status != AGREES:
            out["status"] = f"{status}:{r['item']}"
            return out
        agreed.add(r["item"])
    accepted = set(g.loc[g["decision"] == "accepted", "item"])
    anchorage_ok = bool(set(g.loc[g["item"] == "anchorage", "decision"]) & {"accepted", "not_applicable"})
    required = {"harbor_entry", "entry_is_seaward", "ais_coverage", "terminal_assignment", "terminal_arrival"}
    if not (required <= accepted and anchorage_ok):
        out["status"] = "review_incomplete"
        return out
    out["status"] = "independent_record_confirmed" if set(TIMED_ITEMS) <= agreed else "manual_ais_review_accepted"
    out["independently_confirmed_items"] = sorted(agreed)
    return out


def summarise(labels: pd.DataFrame) -> dict:
    """Counts over valid reviewed rows; manual review and independent records are reported apart."""
    labels = with_all_columns(labels)
    problems = validate(labels)
    bad = set(problems["row"])
    filled = labels[[_filled(r) for _, r in labels.iterrows()]]
    valid = filled[~filled.index.isin(bad)]
    manual = valid[valid["evidence_type"] == "manual_ais_track_review"]
    indep = valid[valid["evidence_type"] == "independent_operational_record"]
    out = {"visits_in_packet": int(labels["visit_id"].nunique()), "rows_in_packet": int(len(labels)),
           "rows_filled": int(len(filled)), "rows_with_problems": len(bad), "valid_rows": int(len(valid)),
           "reviewers": sorted({_text(n) for n in valid["reviewer_name"]}),
           "visits_fully_reviewed": int(sum(set(ITEMS) <= set(g["item"]) for _, g in valid.groupby("visit_id"))),
           "manual_ais_track_review": {
               "note": "review agreement with the detector on the same AIS; NOT accuracy",
               "by_item": {item: g["decision"].value_counts().to_dict() for item, g in manual.groupby("item")}},
           "independent_operational_record": {"rows": int(len(indep)),
                                              "tolerance_minutes": INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES}}
    statuses, errs = {}, {}
    for _, r in indep.iterrows():
        st, diff = independent_status(r, _imo_of(r["vessel_identifier"]))
        statuses[st] = statuses.get(st, 0) + 1
        if diff is not None:
            errs.setdefault(r["item"], []).append(abs(diff))
    out["independent_operational_record"]["agreement_status_counts"] = statuses
    out["independent_operational_record"]["timestamp_errors"] = (
        {k: {"n": len(v), "median_abs_error_min": float(np.median(v)), "max_abs_error_min": float(max(v))}
         for k, v in errs.items()}
        or "not computed: no same-event, compatible independent records")
    return out
