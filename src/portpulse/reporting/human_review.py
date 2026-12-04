"""Human review of real vessel visits: template, validation, and what may be computed from it.

Nothing here writes a judgement. The template carries the detector's output as read-only
context and leaves every judgement column blank for a named person to fill. See
docs/human_review_protocol.md.

Two different things can come out of a review, and they are kept apart:
  * review agreement: how often a human reviewer, looking at the track, agrees with the
    detector. Useful, but the reviewer sees the same AIS as the detector, so it is NOT accuracy.
  * reference accuracy: timestamp error against an INDEPENDENT operational record (terminal,
    pilot, port-authority or operator record). Computed only for rows that cite such a record;
    with none, the result says so and no number is produced.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from portpulse.vessels.verification import AUTOMATED_REVIEWER

CONTEXT_COLUMNS = [
    "visit_id", "vessel_identifier", "ais_declared_name", "figure_file",
    "detected_entry_utc", "detected_entry_earliest_utc", "detected_entry_latest_utc", "detected_entry_crossing_class",
    "detected_terminal_arrival_utc", "detected_terminal_arrival_earliest_utc", "detected_terminal_arrival_latest_utc",
    "detected_terminal_id", "detected_exclusion_reason",
]
JUDGEMENT_COLUMNS = [
    "reviewer_name", "reviewer_affiliation", "review_date", "review_minutes",
    "entry_judgement", "entry_corrected_utc", "entry_corrected_earliest_utc", "entry_corrected_latest_utc",
    "arrival_judgement", "arrival_corrected_utc", "arrival_corrected_earliest_utc", "arrival_corrected_latest_utc",
    "terminal_judgement", "terminal_observed_name", "berth_identifier", "terminal_evidence_type",
    "terminal_evidence_reference",
    "reference_type", "reference_entry_utc", "reference_arrival_utc", "reference_source", "reference_retrieved_date",
    "overall_confidence", "uncertainty_notes", "notes",
]
HUMAN_REVIEW_COLUMNS = CONTEXT_COLUMNS + JUDGEMENT_COLUMNS
EVENT_JUDGEMENTS = {"correct", "incorrect", "not_observable", "not_applicable"}
TERMINAL_JUDGEMENTS = {"correct", "incorrect", "undeterminable", "not_applicable"}
TERMINAL_EVIDENCE_TYPES = {"noaa_enc_berth", "usace_dock_record", "terminal_published_berth_list",
                           "operator_schedule", "port_authority_record", "other_documented"}
REFERENCE_TYPES = {"none", "visual_track_only", "terminal_record", "pilot_record", "port_authority_record",
                   "operator_schedule", "vessel_log"}
INDEPENDENT_REFERENCE_TYPES = REFERENCE_TYPES - {"none", "visual_track_only"}
CONFIDENCE = {"high", "medium", "low"}


def _t(v) -> str:
    return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v).strip()


def _ts(v):
    t = _t(v)
    if not t:
        return None
    try:
        x = pd.Timestamp(t)
    except (ValueError, TypeError):
        return "invalid"
    if pd.isna(x):
        return "invalid"
    return x.tz_localize("UTC") if x.tzinfo is None else x.tz_convert("UTC")


def build_template(sample: pd.DataFrame, events: pd.DataFrame, names: dict, figure_dir: str) -> pd.DataFrame:
    """Context columns filled from the detector; every judgement column left empty."""
    rows = []
    for v in sample.itertuples():
        ev = events[events["visit_id"] == v.visit_id]
        def first(kind, col, _ev=ev):
            e = _ev[_ev["event_type"] == kind]
            return "" if e.empty else str(e.iloc[0][col])
        rows.append({
            "visit_id": v.visit_id, "vessel_identifier": v.vessel_identifier,
            "ais_declared_name": names.get(v.vessel_identifier, ""), "figure_file": f"{figure_dir}/{v.visit_id}.png",
            "detected_entry_utc": first("harbor_entry", "estimated_timestamp_utc"),
            "detected_entry_earliest_utc": first("harbor_entry", "earliest_plausible_timestamp_utc"),
            "detected_entry_latest_utc": first("harbor_entry", "latest_plausible_timestamp_utc"),
            "detected_entry_crossing_class": first("harbor_entry", "crossing_class"),
            "detected_terminal_arrival_utc": first("terminal_arrival", "estimated_timestamp_utc"),
            "detected_terminal_arrival_earliest_utc": first("terminal_arrival", "earliest_plausible_timestamp_utc"),
            "detected_terminal_arrival_latest_utc": first("terminal_arrival", "latest_plausible_timestamp_utc"),
            "detected_terminal_id": _t(getattr(v, "terminal_id", "")),
            "detected_exclusion_reason": _t(getattr(v, "exclusion_reason", "")),
            **dict.fromkeys(JUDGEMENT_COLUMNS, ""),
        })
    return pd.DataFrame(rows, columns=HUMAN_REVIEW_COLUMNS)


def validate_labels(labels: pd.DataFrame) -> pd.DataFrame:
    """Problems in filled rows (rows with no reviewer_name are treated as not yet reviewed)."""
    problems = []
    missing = [c for c in HUMAN_REVIEW_COLUMNS if c not in labels.columns]
    if missing:
        return pd.DataFrame([{"visit_id": "", "problem": f"missing columns: {missing}"}])
    for r in labels.itertuples():
        def add(msg, _v=r.visit_id):
            problems.append({"visit_id": _v, "problem": msg})
        reviewer = _t(r.reviewer_name)
        if not reviewer:
            if any(_t(getattr(r, c)) for c in JUDGEMENT_COLUMNS):
                add("judgements present but reviewer_name is empty")
            continue
        if len(reviewer) < 2 or AUTOMATED_REVIEWER.search(reviewer):
            add(f"reviewer {reviewer!r} is not a named human reviewer")
        if not isinstance(_ts(r.review_date), pd.Timestamp):
            add("review_date missing or invalid")
        for kind in ("entry", "arrival"):
            j = _t(getattr(r, f"{kind}_judgement"))
            if j not in EVENT_JUDGEMENTS:
                add(f"{kind}_judgement must be one of {sorted(EVENT_JUDGEMENTS)}")
            est, lo, hi = (_ts(getattr(r, f"{kind}_corrected{s}_utc")) for s in ("", "_earliest", "_latest"))
            if "invalid" in (est, lo, hi):
                add(f"{kind} corrected timestamps must be ISO 8601")
            elif j == "incorrect" and est is not None and (lo is None or hi is None):
                add(f"{kind}: a corrected time needs an earliest and latest bound (its uncertainty)")
            elif lo is not None and hi is not None and est is not None and not (lo <= est <= hi):
                add(f"{kind}: corrected time is outside its own earliest/latest bounds")
        tj = _t(r.terminal_judgement)
        if tj not in TERMINAL_JUDGEMENTS:
            add(f"terminal_judgement must be one of {sorted(TERMINAL_JUDGEMENTS)}")
        if tj in ("correct", "incorrect"):
            if _t(r.terminal_evidence_type) not in TERMINAL_EVIDENCE_TYPES:
                add("a terminal judgement needs terminal_evidence_type from the controlled list")
            if not re.match(r"^(https?://|doi:|file:|doc:)\S+", _t(r.terminal_evidence_reference)):
                add("terminal_evidence_reference must be a URL, DOI or document identifier")
        rt = _t(r.reference_type) or "none"
        if rt not in REFERENCE_TYPES:
            add(f"reference_type must be one of {sorted(REFERENCE_TYPES)}")
        if rt in INDEPENDENT_REFERENCE_TYPES:
            if not (_t(r.reference_source) and isinstance(_ts(r.reference_retrieved_date), pd.Timestamp)):
                add("an independent reference needs reference_source and reference_retrieved_date")
            for c in ("reference_entry_utc", "reference_arrival_utc"):
                if _ts(getattr(r, c)) == "invalid":
                    add(f"{c} must be ISO 8601")
        if _t(r.overall_confidence) not in CONFIDENCE:
            add(f"overall_confidence must be one of {sorted(CONFIDENCE)}")
    return pd.DataFrame(problems, columns=["visit_id", "problem"])


def summarise(labels: pd.DataFrame) -> dict:
    """Review-agreement counts for valid, human-reviewed rows. Not accuracy."""
    done = labels[labels["reviewer_name"].map(_t) != ""]
    bad = set(validate_labels(labels)["visit_id"])
    ok = done[~done["visit_id"].isin(bad)]
    out = {"visits_in_protocol": int(labels["visit_id"].nunique()), "rows_with_reviewer": int(len(done)),
           "valid_reviewed_rows": int(len(ok)), "rows_with_problems": int(len(done) - len(ok)),
           "distinct_reviewers": int(ok["reviewer_name"].map(_t).nunique()),
           "double_reviewed_visits": int((ok.groupby("visit_id").size() > 1).sum()) if len(ok) else 0}
    for c in ("entry_judgement", "arrival_judgement", "terminal_judgement"):
        out[c] = ok[c].map(_t).value_counts().to_dict()
    out["note"] = "review agreement only: reviewers see the same AIS as the detector; this is not accuracy"
    return out


def reference_accuracy(labels: pd.DataFrame) -> dict:
    """Timestamp error of detected events against INDEPENDENT references only."""
    if labels.empty:
        return {"status": "not_computed", "reason": "no human review rows"}
    bad = set(validate_labels(labels)["visit_id"])
    ref = labels[labels["reference_type"].map(_t).isin(INDEPENDENT_REFERENCE_TYPES) & ~labels["visit_id"].isin(bad)]
    out: dict = {"independent_reference_rows": int(len(ref))}
    if ref.empty:
        return {**out, "status": "not_computed",
                "reason": "no independent reference labels (operational records); visual review alone is not a reference"}
    for kind, det, refcol in (("entry", "detected_entry_utc", "reference_entry_utc"),
                              ("arrival", "detected_terminal_arrival_utc", "reference_arrival_utc")):
        pairs = [(_ts(a), _ts(b)) for a, b in zip(ref[det], ref[refcol], strict=True)]
        err = [abs((a - b).total_seconds()) / 60 for a, b in pairs if isinstance(a, pd.Timestamp) and isinstance(b, pd.Timestamp)]
        out[kind] = ({"n": len(err), "median_abs_error_min": float(np.median(err)), "max_abs_error_min": float(np.max(err))}
                     if err else {"n": 0})
    out["status"] = "computed_on_independent_references"
    return out
