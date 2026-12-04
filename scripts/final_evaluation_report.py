"""Tabulate the pre-registered final evaluation (docs/final_evaluation_protocol.md).

Reads the outputs of the main pipeline and pilot steps run with configs/research_final.yaml
and writes reports/research/final_eval_2024-10/final_evaluation_summary.json plus exclusion
tables. Computes nothing that the protocol does not list.

    uv run python scripts/final_evaluation_report.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess

import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.reporting import human_review as hr


def main() -> None:
    cfg = load_config("configs/research_final.yaml")
    out = cfg.path("reports")
    pilot = json.loads((out / "pilot/pilot_summary.json").read_text())
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    wl = pd.read_csv(out / "pilot/vessel_verification_worklist.csv")
    cand = set("MMSI" + wl.loc[wl["declared_cargo_type"] & (wl["length"] >= 150), "mmsi"].astype(str))
    pop = visits[visits["vessel_identifier"].isin(cand)].copy()
    pop["entry_crossing_class"] = pop["entry_crossing_class"].fillna("").replace("", "no_entry_observed")
    # Conditional exclusion: the reason each candidate visit WOULD get if its vessel were
    # verified. Same frozen detector and geofences; only the status column is overridden.
    # This describes data completeness; it is NOT a claim that these vessels are container ships.
    from portpulse.events.detector import detect_events
    from portpulse.pipeline import load_geofences
    ais = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"))
    ais = ais[ais["vessel_identifier"].isin(cand)].assign(classification_status="verified_container")
    _, what_if, _ = detect_events(ais, load_geofences(cfg), cfg["events"])
    pop = pop.merge(what_if[["visit_id", "exclusion_reason"]].rename(
        columns={"exclusion_reason": "reason_if_vessel_were_verified"}), on="visit_id", how="left")
    pop["reason_if_vessel_were_verified"] = pop["reason_if_vessel_were_verified"].replace("", "would_be_eligible")
    pop["has_terminal_arrival"] = pop["terminal_arrival_utc"].notna()
    excl = (pop.groupby(["classification_status", "exclusion_reason", "reason_if_vessel_were_verified",
                         "entry_crossing_class", "has_terminal_arrival"],
                        dropna=False).size().rename("visits").reset_index())
    excl.to_csv(out / "candidate_visit_exclusions.csv", index=False)
    labels = pd.read_csv(out / "pilot/review/human_review_labels.csv", dtype=str)
    status = json.loads(cfg.out("processed", "modeling_status.json").read_text())
    det = REPO_ROOT / "src/portpulse/events/detector.py"
    summary = {
        "protocol": "docs/final_evaluation_protocol.md",
        "window_utc": cfg["pilot"]["evaluation_window_utc"],
        "code_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                      cwd=REPO_ROOT).stdout.strip(),
        "detector_sha256": hashlib.sha256(det.read_bytes()).hexdigest(),
        "geofence_version": pilot["geofence_version"],
        "geofence_sha256": hashlib.sha256(cfg.path("geofences").read_bytes()).hexdigest(),
        "ais": {k: pilot["ais"][k] for k in ("source_files", "source_md5_b64", "national_rows_before_clip",
                                             "rows_ingested", "distinct_mmsi")},
        "ais_quality": pilot["quality"],
        "1_verified_container_eligibility": {
            "verified_container_vessels": pilot["registry"]["verified_container_vessels_in_sample"],
            "registry": pilot["registry"]["status"],
            "primary_eligible_visits": int(visits["primary_eligible"].sum()),
            "unverified_candidate_visits": int(len(pop)),
            "unverified_candidates_with_seaward_entry_and_arrival": int(
                ((pop["entry_crossing_class"] == "seaward") & pop["has_terminal_arrival"]).sum()),
            "unverified_candidate_arrivals_by_terminal": pop.loc[pop["has_terminal_arrival"], "terminal_id"]
            .value_counts().to_dict()},
        "2_event_review_agreement": {**hr.summarise(labels),
                                     "status": "not available" if labels["reviewer_name"].fillna("").eq("").all()
                                     else "see summary"},
        "3_independent_timestamp_errors": hr.reference_accuracy(labels),
        "4_exclusions": {"candidate_visits_by_reason": pop["exclusion_reason"].value_counts().to_dict(),
                         "candidate_entry_crossing_class": pop["entry_crossing_class"].value_counts().to_dict(),
                         "conditional_reason_if_vessel_were_verified": pop["reason_if_vessel_were_verified"]
                         .value_counts().to_dict(),
                         "conditional_note": "same frozen detector with vessel status overridden; describes AIS "
                                             "completeness only, not vessel type",
                         "ais_rows_excluded": pilot["quality"]["rows_excluded"],
                         "table": "candidate_visit_exclusions.csv"},
        "5_predictive_model_performance": status["result"],
        "modelling_gate_reasons": status["reasons"],
        "deviations": ["Weather inputs absent, so the features step was not run; it is not needed because the "
                       "modelling gate is closed.",
                       "The main pipeline's validate-events step also wrote an all-vessel review pack under "
                       "review/; the human-review sample for this evaluation is pilot/review (candidate population)."],
    }
    (out / "final_evaluation_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
