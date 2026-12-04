"""The validated real-visit dataset: only visits that pass EVERY gate.

Gates, in order (the first failing gate is the exclusion reason):
  1. vessel      classification_status == verified_container (evidence rule, build_real_cohort)
  2. detector    primary-eligible under the frozen detector (seaward entry, arrival, intervals)
  3. review      every review item has a valid human row (event_review.validate) with decision
                 'accepted' (anchorage may be 'not_applicable'); reviewers must not conflict;
                 any 'rejected' item, or any independent record that does not agree with the
                 detection (independent_record_disagreement, incompatible definition, not the
                 same event, vessel or terminal mismatch), excludes the visit as UNRESOLVED.
Included visits are labelled ``manual_ais_review_accepted`` unless independent operational
records agree with BOTH timed events (``independent_record_confirmed``). Reference timestamps
and their difference from the detection are kept in the dataset. The pre-terminal elapsed
time is AIS-inferred and is NOT a measure of congestion delay.
"""

from __future__ import annotations

import pandas as pd

from portpulse.reporting import event_review as erv

DATASET_COLUMNS = [
    "vessel_identifier", "verified_imo", "historical_mmsi", "vessel_type", "verification_provenance", "visit_id",
    "harbor_entry_utc", "harbor_entry_earliest_utc", "harbor_entry_latest_utc", "harbor_entry_uncertainty_minutes",
    "assigned_terminal", "terminal_arrival_utc", "terminal_arrival_earliest_utc", "terminal_arrival_latest_utc",
    "terminal_arrival_uncertainty_minutes", "pre_terminal_elapsed_hours", "elapsed_lower_hours", "elapsed_upper_hours",
    "ais_data_quality_category", "ais_points_in_visit", "ais_longest_gap_minutes", "event_review_status", "reviewers",
    "reference_entry_utc", "reference_entry_type", "reference_entry_minus_detected_min", "reference_arrival_utc",
    "reference_arrival_type", "reference_arrival_minus_detected_min", "reference_record_ids",
    "inclusion", "exclusion_reason"]
REQUIRED_ACCEPT = ("harbor_entry", "entry_is_seaward", "ais_coverage", "terminal_assignment", "terminal_arrival")


def _minutes(a, b) -> float:
    return (pd.Timestamp(b) - pd.Timestamp(a)).total_seconds() / 60 if pd.notna(a) and pd.notna(b) else float("nan")


INCLUDED_STATUSES = ("manual_ais_review_accepted", "independent_record_confirmed")


def review_status(labels: pd.DataFrame, visit_id: str, vessel_identifier: str = "") -> tuple[str, list[str]]:
    """Visit-level review status (see event_review.visit_review); kept for callers of the old API."""
    r = erv.visit_review(labels, visit_id, vessel_identifier)
    return r["status"], r["reviewers"]


def build(visits: pd.DataFrame, trace: pd.DataFrame, registry: pd.DataFrame, evidence: pd.DataFrame,
          labels: pd.DataFrame | None, ais: pd.DataFrame) -> pd.DataFrame:
    """One row per visit in ``visits`` with inclusion/exclusion; filter ``inclusion == 'included'``
    for the validated dataset."""
    ev_by_id = evidence.set_index("evidence_id") if len(evidence) else pd.DataFrame()
    rows = []
    for v in visits.itertuples():
        tr = trace[trace["visit_id"] == v.visit_id]
        mmsis = sorted(set(ais.loc[(ais["vessel_identifier"] == v.vessel_identifier)
                                   & ais["timestamp_utc"].between(v.first_inside_utc, v.last_inside_utc), "mmsi"]))
        imo = int(v.vessel_identifier[3:]) if str(v.vessel_identifier).startswith("IMO") else None
        reg = registry[registry["imo"] == imo] if imo is not None else registry.iloc[:0]
        prov, vtype = "", ""
        if len(reg):
            r = reg.sort_values("verification_date").iloc[-1]
            te, le = str(r.get("type_evidence_id", "")), str(r.get("link_evidence_id", ""))
            vtype = str(ev_by_id.loc[te, "observed_value"]) if te in ev_by_id.index else str(r["vessel_category"])
            parts = [f"type {te} ({ev_by_id.loc[te, 'source_name']}, {ev_by_id.loc[te, 'retrieved_date']})"
                     if te in ev_by_id.index else "", f"link {le} ({ev_by_id.loc[le, 'source_name']}, "
                     f"{ev_by_id.loc[le, 'retrieved_date']})" if le in ev_by_id.index else "",
                     f"reviewer {r['reviewer']}", f"verified {r['verification_date']}"]
            prov = "; ".join(p for p in parts if p)
        ref = {}
        if v.classification_status != "verified_container":
            status, reviewers, reason = "not_applicable", [], "vessel_not_verified"
        elif v.exclusion_reason:
            status, reviewers, reason = "not_applicable", [], f"detector:{v.exclusion_reason}"
        else:
            rv = erv.visit_review(labels, v.visit_id, v.vessel_identifier, detected={
                "harbor_entry": (v.entry_utc, v.entry_earliest_utc, v.entry_latest_utc),
                "terminal_arrival": (v.terminal_arrival_utc, v.terminal_arrival_earliest_utc, v.terminal_arrival_latest_utc),
                "terminal_id": v.terminal_id})
            status, reviewers, ref = rv["status"], rv["reviewers"], rv["reference"]
            reason = "" if status in INCLUDED_STATUSES else status
        re_, ra = ref.get("harbor_entry", {}), ref.get("terminal_arrival", {})
        rows.append({
            "vessel_identifier": v.vessel_identifier, "verified_imo": imo if reason == "" else None,
            "historical_mmsi": ";".join(str(m) for m in mmsis), "vessel_type": vtype,
            "verification_provenance": prov, "visit_id": v.visit_id,
            "harbor_entry_utc": v.entry_utc, "harbor_entry_earliest_utc": v.entry_earliest_utc,
            "harbor_entry_latest_utc": v.entry_latest_utc,
            "harbor_entry_uncertainty_minutes": _minutes(v.entry_earliest_utc, v.entry_latest_utc),
            "assigned_terminal": v.terminal_id, "terminal_arrival_utc": v.terminal_arrival_utc,
            "terminal_arrival_earliest_utc": v.terminal_arrival_earliest_utc,
            "terminal_arrival_latest_utc": v.terminal_arrival_latest_utc,
            "terminal_arrival_uncertainty_minutes": _minutes(v.terminal_arrival_earliest_utc, v.terminal_arrival_latest_utc),
            "pre_terminal_elapsed_hours": v.pre_terminal_elapsed_hours, "elapsed_lower_hours": v.elapsed_lower_hours,
            "elapsed_upper_hours": v.elapsed_upper_hours, "ais_data_quality_category": v.data_quality_category,
            "ais_points_in_visit": int(len(tr)),
            "ais_longest_gap_minutes": float(tr["gap_minutes_before"].max()) if len(tr) else float("nan"),
            "event_review_status": status, "reviewers": ";".join(reviewers),
            "reference_entry_utc": re_.get("reference_event_utc", ""), "reference_entry_type": re_.get("reference_event_type", ""),
            "reference_entry_minus_detected_min": re_.get("reference_minus_detected_minutes"),
            "reference_arrival_utc": ra.get("reference_event_utc", ""),
            "reference_arrival_type": ra.get("reference_event_type", ""),
            "reference_arrival_minus_detected_min": ra.get("reference_minus_detected_minutes"),
            "reference_record_ids": ";".join(x.get("reference_record_id", "") for x in ref.values()),
            "inclusion": "included" if reason == "" else "excluded", "exclusion_reason": reason})
    return pd.DataFrame(rows, columns=DATASET_COLUMNS)


def summary(table: pd.DataFrame, n_verified_vessels: int) -> dict:
    inc = table[table["inclusion"] == "included"]
    reviewed = ~table["event_review_status"].isin(["not_human_reviewed", "not_applicable"])
    out = {"vessels_independently_verified": int(n_verified_vessels), "candidate_visits": int(len(table)),
           "human_reviewed_visits": int(reviewed.sum()), "eligible_validated_visits": int(len(inc)),
           "excluded_visits": int((table["inclusion"] == "excluded").sum()),
           "exclusion_reasons": table.loc[table["inclusion"] == "excluded", "exclusion_reason"].value_counts().to_dict()}
    if len(inc):
        e = inc["pre_terminal_elapsed_hours"].astype(float)
        out["elapsed_hours_distribution"] = {"n": int(len(e)), "min": float(e.min()), "q25": float(e.quantile(.25)),
                                             "median": float(e.median()), "q75": float(e.quantile(.75)),
                                             "max": float(e.max()),
                                             "note": "AIS-inferred elapsed time; not proven congestion delay"}
        out["event_uncertainty_minutes"] = {
            "entry_median": float(inc["harbor_entry_uncertainty_minutes"].median()),
            "arrival_median": float(inc["terminal_arrival_uncertainty_minutes"].median()),
            "elapsed_interval_hours_median": float((inc["elapsed_upper_hours"] - inc["elapsed_lower_hours"]).median())}
    else:
        out["elapsed_hours_distribution"] = "not reported: 0 eligible validated visits"
        out["event_uncertainty_minutes"] = "not reported: 0 eligible validated visits"
    unresolved = table["exclusion_reason"].str.startswith(("review_", "independent_record_"))
    out["unresolved_cases"] = table.loc[unresolved, ["visit_id", "exclusion_reason"]].to_dict("records")
    out["independent_record_confirmed_visits"] = int((inc["event_review_status"] == "independent_record_confirmed").sum())
    out["distinct_verified_vessels_in_dataset"] = int(inc["verified_imo"].nunique())
    out["predictive_modelling"] = ("not justified: too few eligible validated visits for a chronological evaluation"
                                   if len(inc) < 100 else "sample size permits a chronological evaluation")
    return out


def load_labels(paths) -> pd.DataFrame | None:
    frames = [pd.read_csv(p, dtype=str).fillna("") for p in paths]
    return pd.concat(frames, ignore_index=True) if frames else None


def build_for_config(cfg, labels: pd.DataFrame | None, candidate_mmsis: set[int] | None = None) -> tuple[pd.DataFrame, dict]:
    """Use the outputs of ingest -> quality -> cohort -> events for ``cfg`` (real mode).

    ``candidate_mmsis`` limits the table to visits of those MMSIs plus every verified vessel."""
    import json

    from portpulse.vessels.verification import EVIDENCE_COLUMNS
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    trace = pd.read_parquet(cfg.out("processed", "ais_states.parquet"))
    ais = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"), columns=["mmsi", "timestamp_utc", "vessel_identifier"])
    reg_path = cfg.path("registry")
    ev_path = cfg.root / cfg["paths"].get("vessel_evidence", "data/raw/vessel_evidence.csv")
    from portpulse.vessels.registry import load_registry
    registry = load_registry(reg_path) if reg_path.exists() else pd.DataFrame(
        columns=["imo", "vessel_category", "verification_date", "reviewer", "type_evidence_id", "link_evidence_id"])
    evidence = pd.read_csv(ev_path, dtype=str) if ev_path.exists() else pd.DataFrame(columns=EVIDENCE_COLUMNS)
    if candidate_mmsis is not None:
        ids = {f"MMSI{m}" for m in candidate_mmsis}
        visits = visits[visits["vessel_identifier"].isin(ids) | (visits["classification_status"] == "verified_container")]
    table = build(visits, trace, registry, evidence, labels, ais)
    status = json.loads(cfg.out("processed", "cohort_evidence_status.json").read_text())
    return table, summary(table, status.get("verified_container_vessels", 0))
