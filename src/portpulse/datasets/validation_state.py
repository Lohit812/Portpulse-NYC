"""Validation state of a real-data run, recomputed from evidence every time it is asked for.

The real-data modelling gate (``pipeline.real_modeling_gate``) uses ONLY :func:`compute`:

* vessel status is recomputed with ``build_real_cohort`` from the current registry and evidence
  ledger; if the run's stored outputs disagree (e.g. a vessel was verified when ``events`` ran but
  its evidence has since been removed or changed), the outputs are STALE and the gate stays closed;
* the validated-visit table is rebuilt from the current visits and the current label files
  (detector outputs override any context copied into label files);
* no stored artifact (a CSV of visits, ``event_validation_status.json``, a manifest) is trusted
  for counts. A manifest written by ``validate-events`` records the input fingerprint; a mismatch
  is reported as stale, and every change between runs is appended to ``validation_history.jsonl``
  so promotion or demotion is never silent.
"""

from __future__ import annotations

import glob
import hashlib
import json
import math
from pathlib import Path

import pandas as pd

from portpulse.datasets import lineage
from portpulse.datasets import validated_visits as vv

GATE_DEFAULTS = {
    "min_verified_container_vessels": 30,      # distinct verified vessels WITH at least one validated visit
    "min_validated_visits": 100,               # visits passing vessel, detector and review gates
    "min_reviewers_per_visit": 1,              # distinct valid reviewers with accepted records per visit
    "min_double_reviewed_fraction": 0.2,       # share of validated visits reviewed by >= 2 people
    "min_independent_confirmed_visits": 20,    # visits confirmed by agreeing independent records ...
    "min_independent_confirmed_fraction": 0.2,  # ... and at least this share of validated visits
    "max_independent_disagreement_fraction": 0.1,  # unresolved independent records / visits with records
}
DETECTOR_SOURCE = Path(__file__).resolve().parents[1] / "events" / "detector.py"


def label_files(cfg) -> list[Path]:
    pattern = cfg["paths"].get("event_review_labels", "reports/research/event_review/event_review_labels*.csv")
    root = Path(pattern) if Path(pattern).is_absolute() else cfg.root / pattern
    return sorted(Path(p) for p in glob.glob(str(root)))


def _sha(path: Path) -> str:
    return lineage.sha(path)


VALIDATION_SOURCES = ("datasets/validation_state.py", "datasets/validated_visits.py", "reporting/event_review.py")


def fingerprint(cfg) -> dict:
    """Hashes of every input that can change the validation state: raw AIS, every intermediate
    and output artifact of ingest -> quality -> cohort -> events (canonical AIS, quality-checked AIS,
    AIS cohort, vessel table, events, visits, state traces), registry, evidence ledger, geofences,
    the configuration sections that drive those steps, the source modules that implement them,
    the stored lineage records, and the review label files."""
    p = cfg["paths"]
    files = {
        "registry": cfg.path("registry"),
        "evidence_ledger": cfg.root / p.get("vessel_evidence", "data/raw/vessel_evidence.csv"),
        "geofences": cfg.path("geofences"),
        "detector_source": DETECTOR_SOURCE,
        "ais_canonical": cfg.out("interim", "ais_canonical.parquet"),
        "ais_quality": cfg.out("interim", "ais_quality.parquet"),
        "ais_cohort": cfg.out("interim", "ais_cohort.parquet"),
        "vessels": cfg.out("processed", "vessels.parquet"),
        "events": cfg.out("processed", "events.parquet"),
        "visits": cfg.out("processed", "visits.parquet"),
        "ais_states": cfg.out("processed", "ais_states.parquet"),
    }
    fp = {k: _sha(Path(v)) for k, v in files.items()}
    fp["raw_ais"] = {f.name: lineage.sha(f) for f in lineage.raw_ais_files(cfg)}
    fp["config"] = {s: lineage.config_hash(cfg, s) for s in ("ingestion", "quality", "cohort", "events", "validation")
                    if s in cfg}
    fp["sources"] = {s: lineage.sha(lineage.SRC / s) for s in
                     sorted({x for v in lineage.SOURCES.values() for x in v} | set(VALIDATION_SOURCES))}
    fp["lineage"] = {st: _sha(lineage.path(cfg, st)) for st in lineage.STEPS}
    fp["labels"] = {str(f.name): _sha(f) for f in label_files(cfg)}
    fp["combined"] = hashlib.sha256(json.dumps(fp, sort_keys=True).encode()).hexdigest()
    return fp


def compute(cfg) -> dict:
    """Recompute cohort + validated table; report staleness against stored outputs."""
    from portpulse.vessels.cohort import build_real_cohort
    needed = [cfg.out("interim", "ais_quality.parquet"), cfg.out("processed", "visits.parquet"),
              cfg.out("processed", "ais_states.parquet"), cfg.out("interim", "ais_cohort.parquet")]
    missing = [str(n.name) for n in needed if not n.exists()]
    if missing:
        return {"available": False, "reasons": [f"pipeline outputs missing: {missing}"]}
    # Every upstream artifact must still be the one its step wrote, from the inputs it recorded.
    reasons = lineage.check(cfg)
    ais = pd.read_parquet(cfg.out("interim", "ais_quality.parquet"))
    cohort = build_real_cohort(cfg, ais)
    verified_now = set(cohort.vessels.loc[cohort.vessels["classification_status"] == "verified_container", "imo"]
                       .astype(int)) if len(cohort.vessels) else set()
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    stored = {int(v[3:]) for v in visits.loc[visits["classification_status"] == "verified_container",
                                             "vessel_identifier"]}
    if stored - verified_now:
        reasons.append(f"stale pipeline outputs: visits list verified vessel(s) {sorted(stored - verified_now)} that "
                       "the current registry/evidence no longer verifies (rerun cohort and events)")
    if verified_now - stored and len(visits):
        reasons.append(f"stale pipeline outputs: vessel(s) {sorted(verified_now - stored)} verified now but not in the "
                       "stored visits (rerun cohort and events)")
    files = label_files(cfg)
    labels = vv.load_labels(files)
    table, summ = vv.build_for_config(cfg, labels, candidate_mmsis=set())     # verified vessels' visits only
    # Only vessels verified NOW count, even if stored visits say otherwise.
    table.loc[(table["inclusion"] == "included") & ~table["verified_imo"].isin(verified_now), ["inclusion",
              "exclusion_reason"]] = ["excluded", "vessel_not_verified_now"]
    inc = table[table["inclusion"] == "included"]
    reviewers = inc["reviewers"].map(lambda s: len([x for x in str(s).split(";") if x]))
    indep_any = table["event_review_status"].str.startswith("independent_record_")
    disagree = indep_any & (table["event_review_status"] != "independent_record_confirmed")
    manifest_path = cfg.out("processed", "validation_manifest.json")
    fp = fingerprint(cfg)
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text())
        if old.get("fingerprint", {}).get("combined") != fp["combined"]:
            reasons.append("stale validation manifest: inputs changed since validate-events last ran "
                           f"({_changed(old.get('fingerprint', {}), fp)})")
    return {
        "available": True, "reasons": reasons, "table": table, "summary": summ, "fingerprint": fp,
        "label_files": [str(f) for f in files],
        "counts": {"verified_vessels_in_cohort": len(verified_now),
                   "distinct_verified_vessels_with_validated_visits": int(inc["verified_imo"].nunique()),
                   "validated_visits": int(len(inc)),
                   "min_reviewers_on_a_validated_visit": int(reviewers.min()) if len(inc) else 0,
                   "double_reviewed_visits": int((reviewers >= 2).sum()),
                   "independent_confirmed_visits": int((inc["event_review_status"] == "independent_record_confirmed").sum()),
                   "visits_with_independent_records": int(indep_any.sum()),
                   "unresolved_independent_visits": int(disagree.sum())}}


def _changed(old: dict, new: dict) -> str:
    keys = [k for k in new if k != "combined" and old.get(k) != new.get(k)]
    return ", ".join(keys) or "unknown"


def gate(cfg) -> dict:
    g = {**GATE_DEFAULTS, **cfg["modeling"].get("real_data_gate", {})}
    state = compute(cfg)
    if not state["available"]:
        return {"open": False, "thresholds": g, "reasons": state["reasons"], "counts": {}}
    c, reasons = state["counts"], list(state["reasons"])
    n = c["validated_visits"]
    if c["distinct_verified_vessels_with_validated_visits"] < g["min_verified_container_vessels"]:
        reasons.append(f"{c['distinct_verified_vessels_with_validated_visits']} distinct verified vessels with validated "
                       f"visits < {g['min_verified_container_vessels']}")
    if n < g["min_validated_visits"]:
        reasons.append(f"{n} validated visits < {g['min_validated_visits']}")
    if n and c["min_reviewers_on_a_validated_visit"] < g["min_reviewers_per_visit"]:
        reasons.append(f"a validated visit has fewer than {g['min_reviewers_per_visit']} accepting reviewer(s)")
    need_double = math.ceil(g["min_double_reviewed_fraction"] * n)
    if c["double_reviewed_visits"] < need_double or (n == 0 and g["min_double_reviewed_fraction"] > 0):
        reasons.append(f"{c['double_reviewed_visits']} double-reviewed visits < {max(need_double, 1)}")
    need_ind = max(g["min_independent_confirmed_visits"], math.ceil(g["min_independent_confirmed_fraction"] * n))
    if c["independent_confirmed_visits"] < need_ind:
        reasons.append(f"{c['independent_confirmed_visits']} visits confirmed by independent records < {need_ind}")
    if c["visits_with_independent_records"]:
        frac = c["unresolved_independent_visits"] / c["visits_with_independent_records"]
        if frac > g["max_independent_disagreement_fraction"]:
            reasons.append(f"independent records disagree or are unresolved for {frac:.0%} of visits with records "
                           f"> {g['max_independent_disagreement_fraction']:.0%}")
    return {"open": not reasons, "thresholds": g, "reasons": reasons, "counts": c,
            "fingerprint": state["fingerprint"]["combined"]}


def record(cfg) -> dict:
    """Write the manifest for this run and append any change to the history (never silent)."""
    state = compute(cfg)
    if not state["available"]:
        return {"status": "not_available", "reasons": state["reasons"]}
    manifest_path = cfg.out("processed", "validation_manifest.json")
    history = cfg.out("processed", "validation_history.jsonl")
    new = {"fingerprint": state["fingerprint"], "counts": state["counts"],
           "included_visit_ids": sorted(state["table"].loc[state["table"]["inclusion"] == "included", "visit_id"]),
           "recorded_utc": pd.Timestamp.now(tz="UTC").isoformat()}
    old = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if old is None or old.get("fingerprint", {}).get("combined") != new["fingerprint"]["combined"] \
            or old.get("included_visit_ids") != new["included_visit_ids"]:
        before, after = set(old["included_visit_ids"]) if old else set(), set(new["included_visit_ids"])
        entry = {"recorded_utc": new["recorded_utc"], "previous_fingerprint": old["fingerprint"]["combined"] if old else None,
                 "fingerprint": new["fingerprint"]["combined"],
                 "changed_inputs": _changed(old["fingerprint"], new["fingerprint"]) if old else "first record",
                 "promoted_visits": sorted(after - before), "demoted_visits": sorted(before - after),
                 "counts_before": old["counts"] if old else None, "counts_after": new["counts"]}
        with history.open("a") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
    manifest_path.write_text(json.dumps(new, indent=2, default=str))
    return {"status": "recorded", "counts": state["counts"], "stale_reasons": state["reasons"]}
