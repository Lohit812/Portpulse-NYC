"""Build the first validated real-visit dataset (eligible records only) across the real windows.

    uv run python scripts/build_validated_visit_dataset.py

Runs ingest -> quality -> cohort -> events for each real config (frozen detector, geofence
v0.4.0-enc, evidence rule), reads any filled event-review label files
(reports/research/event_review/event_review_labels*.csv), and writes to
reports/research/validated_dataset/:
  validated_dataset_summary.json   counts, exclusions, distribution (only if eligible records exist)
  candidate_visit_accounting.csv   why each candidate visit is in or out (no elapsed times for excluded visits)
  validated_visits.csv             ONLY written when at least one visit passes every gate
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

import pandas as pd

from portpulse.config import load_config
from portpulse.datasets.validated_visits import DATASET_COLUMNS, build_for_config, load_labels
from portpulse.pipeline import step_cohort, step_events, step_ingest, step_quality

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/research/validated_dataset"
CONFIGS = {"2024-06-11..13 (reserved review window)": "configs/research.yaml",
           "2024-06-25..27 (geofence diagnosis window)": "configs/research_eval.yaml",
           "2024-10-15..17 (final evaluation window)": "configs/research_final.yaml"}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    label_files = sorted(glob.glob(str(ROOT / "reports/research/event_review/event_review_labels*.csv")))
    labels = load_labels(label_files)
    packet = pd.read_csv(ROOT / "reports/research/vessel_verification/lookup_packet.csv")
    candidates = set(packet["mmsi"].astype(int))
    tables, per_window = [], {}
    for window, path in CONFIGS.items():
        cfg = load_config(path)
        for step in (step_ingest, step_quality, step_cohort, step_events):
            step(cfg)
        t, s = build_for_config(cfg, labels, candidates)
        t.insert(0, "window", window)
        tables.append(t)
        per_window[window] = s
    table = pd.concat(tables, ignore_index=True)
    included = table[table["inclusion"] == "included"]
    accounting = table[["window", "visit_id", "vessel_identifier", "historical_mmsi", "assigned_terminal",
                        "event_review_status", "inclusion", "exclusion_reason"]]
    accounting.to_csv(OUT / "candidate_visit_accounting.csv", index=False)
    if len(included):
        included[["window", *DATASET_COLUMNS]].to_csv(OUT / "validated_visits.csv", index=False)
    elif (OUT / "validated_visits.csv").exists():
        (OUT / "validated_visits.csv").unlink()
    total = {"label_files_read": [str(Path(f).relative_to(ROOT)) for f in label_files],
             "vessels_independently_verified": max(s["vessels_independently_verified"] for s in per_window.values()),
             "candidate_visits": int(len(table)),
             "human_reviewed_visits": int(sum(s["human_reviewed_visits"] for s in per_window.values())),
             "eligible_validated_visits": int(len(included)),
             "excluded_visits": int((table["inclusion"] == "excluded").sum()),
             "exclusion_reasons": table.loc[table["inclusion"] == "excluded", "exclusion_reason"].value_counts().to_dict(),
             "validated_visits_file": "written" if len(included) else "not written: no visit passed every gate",
             "per_window": per_window,
             "predictive_modelling": "not justified: 0 eligible validated visits" if len(included) < 100 else "",
             "candidate_definition": "visits of the 118 look-up-packet MMSIs (AIS-declared cargo type 70-79 and >=150 m, "
                                     "or stationary in a terminal zone) plus any verified vessel"}
    (OUT / "validated_dataset_summary.json").write_text(json.dumps(total, indent=2, default=str))
    print(json.dumps({k: v for k, v in total.items() if k != "per_window"}, indent=2, default=str))


if __name__ == "__main__":
    main()
