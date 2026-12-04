"""Real-data feasibility pilot: ingest -> quality -> registry -> events -> review pack.

Runs only with ``mode: real``. It stops before features, models and simulation: the
pilot's question is whether real tracks can be turned into credible, reviewable events,
not how well anything predicts. Every count in ``pilot_summary.json`` comes from the
files on disk; nothing is filled in when an input is missing.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from portpulse.config import Config
from portpulse.events.detector import detect_events
from portpulse.geography.geofences import GeofenceSet
from portpulse.ingestion.adapters import get_adapter
from portpulse.quality.checks import quality_summary, run_quality_checks
from portpulse.reporting.review import LABEL_COLUMNS, build_review_pack
from portpulse.vessels.registry import (
    cohort_flow,
)
from portpulse.vessels.verification import (
    build_worklist,
)

log = logging.getLogger(__name__)
PILOT_EXTENT = (-74.32, -73.70, 40.38, 40.78)
MIN_CANDIDATE_LENGTH_M = 150.0


def _pilot_dir(cfg: Config):
    d = cfg.path("reports") / cfg.get("pilot", {}).get("output_dir", "pilot")
    d.mkdir(parents=True, exist_ok=True)
    return d


def summarise_review_labels(path) -> dict:
    """Agreement counts from a filled review_labels.csv (yes/no/unsure per question)."""
    if not path.exists():
        return {"visits_reviewed": 0, "note": "no label file"}
    labels = pd.read_csv(path, dtype=str).fillna("")
    labels = labels[labels["visit_id"].str.strip() != ""]
    out = {"visits_reviewed": int(labels["visit_id"].nunique()), "label_rows": int(len(labels))}
    for q in ("entry_correct", "terminal_arrival_correct", "terminal_correct", "anchorage_episodes_correct"):
        vals = labels[q].str.strip().str.lower()
        out[q] = {k: int((vals == k).sum()) for k in ("yes", "no", "unsure", "not_applicable", "")}
    return out


FIRST_PASS_FILE = "review_labels_first_pass_ai.csv"


CROSSING_LABEL = {"seaward": "entry_line_33CFR80.165", "closure": "closure_edge", "ambiguous": "ambiguous",
                  "entry_line_undocumented": "entry_line_undocumented"}


def classify_crossings(events: pd.DataFrame) -> pd.DataFrame:
    """Harbour entries/exits with the boundary edge the detector found they crossed."""
    cross = events[events["event_type"].isin(["harbor_entry", "harbor_exit"])]
    out = cross[["visit_id", "vessel_identifier", "event_type", "estimated_timestamp_utc", "boundary_edge",
                 "crossing_class"]].copy()
    out["crossed"] = out["crossing_class"].map(CROSSING_LABEL).fillna("unknown")
    return out.reset_index(drop=True)


def run_pilot(cfg: Config) -> dict:
    if cfg.is_synthetic:
        raise RuntimeError("the real-data pilot must not run on the synthetic configuration")
    out = _pilot_dir(cfg)
    geo = GeofenceSet.load(cfg.path("geofences"))
    summary: dict = {"geofence_version": geo.version, "geofences_all_reviewed": geo.all_reviewed}

    adapter = get_adapter(cfg["ingestion"]["adapter"])
    ais = adapter.load(cfg.path("raw_ais"))
    schema = getattr(adapter, "last_schema_report", [])
    (out / "schema_report.json").write_text(json.dumps(schema, indent=2, default=str))
    rejected = getattr(adapter, "last_rejected", pd.DataFrame())
    rejected.to_csv(out / "rejected_rows.csv", index=False)
    static = getattr(adapter, "last_static", pd.DataFrame())
    prov = []
    for r in schema:
        sidecars = list(Path(cfg.path("raw_ais")).parent.glob(r["file"] + ".provenance.json"))
        if sidecars:
            prov.append(json.loads(sidecars[0].read_text()))
    (out / "clip_provenance.json").write_text(json.dumps(prov, indent=2))
    summary["ais"] = {"files": [r["file"] for r in schema], "layouts": sorted({r["layout"] for r in schema}),
                      "source_files": [p["source_file"] for p in prov],
                      "source_layouts": sorted({p["source_layout"] for p in prov}),
                      "source_md5_b64": [p["source_md5_b64"] for p in prov],
                      "national_rows_before_clip": int(sum(p["rows_in"] for p in prov)),
                      "source_rows": int(sum(r["rows"] for r in schema)), "rows_rejected_no_mmsi": int(len(rejected)),
                      "rows_ingested": int(len(ais)), "distinct_mmsi": int(ais["mmsi"].nunique()),
                      "first_timestamp_utc": str(ais["timestamp_utc"].min()),
                      "last_timestamp_utc": str(ais["timestamp_utc"].max())}

    checked = run_quality_checks(ais, cfg["quality"])
    q = quality_summary(checked)
    q.to_csv(out / "quality_summary.csv", index=False)
    from portpulse.quality.checks import out_of_order_applicable
    summary["quality"] = {"rows_excluded": int(checked["excluded"].sum()),
                          "out_of_order_check": "applied" if out_of_order_applicable(checked["source_dataset"]).all()
                          else "not applicable: archive source whose row order is not reception order",
                          "rows_with_gap_before": int(checked["qf_gap_before"].sum()),
                          "median_reporting_interval_minutes": float(np.nanmedian(checked["gap_minutes_before"]))}

    from portpulse.vessels.cohort import build_real_cohort
    cohort = build_real_cohort(cfg, checked)          # same fail-closed path as step_cohort
    resolved = cohort.resolved
    cohort.problems.to_csv(out / "registry_problems.csv", index=False)
    summary["registry"] = {"status": cohort.info["registry"], "rows": cohort.info["rows"],
                           "status_counts": cohort.info.get("status_counts", {})}
    if cohort.info["registry"] == "present":
        summary["registry"].update(evidence_rows=cohort.info["evidence_rows"],
                                   rows_failing_evidence_rule=cohort.info["rows_failing_evidence_rule"])
    verified = resolved.loc[resolved["classification_status"] == "verified_container", "vessel_identifier"]
    summary["registry"]["verified_container_vessels_in_sample"] = int(verified.nunique())
    cohort_flow(resolved, cfg["cohort"]["primary_statuses"], cfg["cohort"]["sensitivity_statuses"]).to_csv(
        out / "cohort_flow.csv", index=False)

    first = checked.groupby("mmsi")["timestamp_utc"].min()
    last = checked.groupby("mmsi")["timestamp_utc"].max()
    worklist = build_worklist(static, first, last) if len(static) else pd.DataFrame()
    worklist.to_csv(out / "vessel_verification_worklist.csv", index=False)
    summary["verification_worklist_rows"] = int(len(worklist))

    events, visits, trace = detect_events(resolved, geo, cfg["events"])
    resolved.to_parquet(cfg.out("interim", "ais_cohort.parquet"), index=False)
    events.to_parquet(cfg.out("processed", "events.parquet"), index=False)
    visits.to_parquet(cfg.out("processed", "visits.parquet"), index=False)
    trace.to_parquet(cfg.out("processed", "ais_states.parquet"), index=False)

    # Review population: verified container visits if any exist; otherwise, explicitly
    # UNVERIFIED candidates whose AIS self-declaration is cargo type and >= 150 m.
    if len(visits):
        declared = static.assign(vessel_identifier="MMSI" + static["mmsi"].astype(str)) if len(static) else static
        cand_ids = set()
        if len(declared):
            vt = pd.to_numeric(declared.get("vesseltype"), errors="coerce")
            ln = pd.to_numeric(declared.get("length"), errors="coerce")
            cand_ids = set(declared.loc[vt.between(70, 79) & (ln >= MIN_CANDIDATE_LENGTH_M), "vessel_identifier"])
        is_verified = visits["classification_status"] == "verified_container"
        population = visits[is_verified] if is_verified.any() else visits[visits["vessel_identifier"].isin(cand_ids)]
        basis = ("verified_container" if is_verified.any()
                 else "UNVERIFIED candidates (AIS-declared cargo type 70-79, length >= 150 m)")
    else:
        population, basis = visits, "none"
    entry = population["entry_utc"].notna() if len(population) else pd.Series(dtype=bool)
    arrival = population["terminal_arrival_utc"].notna() if len(population) else pd.Series(dtype=bool)
    sea = population["entry_crossing_class"].eq("seaward") if len(population) else pd.Series(dtype=bool)
    summary["visits"] = {
        "all_vessels": int(len(visits)), "review_population_basis": basis, "candidate_visits": int(len(population)),
        "entry_definition": cfg["events"].get("entry_definition", "any_boundary"),
        "with_seaward_entry": int(sea.sum()),
        "with_seaward_entry_and_arrival": int((sea & arrival).sum()) if len(population) else 0,
        "with_harbor_entry": int(entry.sum()), "with_terminal_arrival": int(arrival.sum()),
        "with_entry_and_arrival": int((entry & arrival).sum()),
        "terminal_arrival_by_terminal": population.loc[arrival, "terminal_id"].value_counts().to_dict()
        if len(population) else {}}
    label = ("REAL AIS (MarineCadastre, CC0) — " + ("verified container vessel" if basis == "verified_container"
             else "UNVERIFIED vessel type") + f" — geofences {geo.version} (terminal zones provisional)")
    fixed_ids, fixed_missing = None, []
    ids_file = cfg.get("pilot", {}).get("review_visit_ids_from")
    if ids_file:
        fixed_ids = pd.read_csv(cfg.root / ids_file)["visit_id"].tolist()
        fixed_missing = [v for v in fixed_ids if v not in set(visits["visit_id"])]
    sample = pd.DataFrame()
    if len(population) or fixed_ids:
        sample = build_review_pack(cfg, visits, out_dir=out / "review", population=population, label=label,
                                   extent=PILOT_EXTENT, sample_size=cfg["validation"]["review_sample_size"],
                                   fixed_visit_ids=fixed_ids)
    else:
        (out / "review").mkdir(exist_ok=True)
        if not (out / "review" / "review_labels.csv").exists():
            pd.DataFrame(columns=LABEL_COLUMNS).to_csv(out / "review" / "review_labels.csv", index=False)
    crossings = classify_crossings(events)
    crossings.to_csv(out / "boundary_crossings.csv", index=False)
    pop_cross = crossings[crossings["visit_id"].isin(set(population["visit_id"]))] if len(population) else crossings.iloc[:0]
    summary["boundary_crossings_review_population"] = {
        f"{t}:{c}": int(n) for (t, c), n in pop_cross.groupby(["event_type", "crossed"]).size().items()}
    summary["manual_review"] = summarise_review_labels(out / "review" / "review_labels.csv")
    # Human-review protocol (docs/human_review_protocol.md): file created once, never overwritten.
    from portpulse.reporting import human_review as hr
    hfile = out / "review" / "human_review_labels.csv"
    if not hfile.exists() and len(sample):
        names = {"MMSI" + str(m): n for m, n in zip(static.get("mmsi", []), static.get("vesselname", []), strict=False)}
        hr.build_template(sample, events, names, "figures").to_csv(hfile, index=False)
    if hfile.exists():
        labels = pd.read_csv(hfile, dtype=str)
        hr.validate_labels(labels).to_csv(out / "review" / "human_review_problems.csv", index=False)
        summary["human_review"] = {**hr.summarise(labels), "reference_accuracy": hr.reference_accuracy(labels)}
    summary["review_sample"] = {"visits": int(len(sample)), "fixed_ids_from": ids_file or "",
                                "fixed_ids_not_found": fixed_missing}
    first_pass = out / "review" / FIRST_PASS_FILE
    if first_pass.exists():
        summary["ai_first_pass_review"] = {
            **summarise_review_labels(first_pass),
            "status": "AI-assisted visual first pass; not a human review and not a reference label"}
    summary["event_accuracy"] = "not computed: no reference labels (see docs/validation_protocol.md)"
    (out / "pilot_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    log.info("pilot: %s", json.dumps(summary, default=str))
    return summary
