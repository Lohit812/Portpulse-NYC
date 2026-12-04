"""Process genuine manual look-ups through the fail-closed pipeline, for every real window.

    uv run python scripts/process_vessel_evidence.py            # after register-evidence / add-registry-row

For each real config: ingest -> quality -> cohort (build_real_cohort: evidence rule against that
window's AIS observation spans) -> events -> validate-events (validation manifest + history).
Then rebuilds the validated-visit dataset across windows. Prints, per registry row, whether it
verified and every evidence problem. It never edits the registry or ledger.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from portpulse.config import load_config
from portpulse.pipeline import (
    step_cohort,
    step_events,
    step_ingest,
    step_quality,
    step_validate_events,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ("configs/research.yaml", "configs/research_eval.yaml", "configs/research_final.yaml")


def main() -> None:
    for path in CONFIGS:
        cfg = load_config(path)
        print(f"\n=== {path} ({cfg['paths']['raw_ais']}) ===")
        if not cfg.path("registry").exists():
            print("no registry file: every vessel stays 'unknown' (0 verified)")
        for step in (step_ingest, step_quality, step_cohort, step_events, step_validate_events):
            step(cfg)
        status = json.loads(cfg.out("processed", "cohort_evidence_status.json").read_text())
        print("cohort:", {k: status.get(k) for k in ("registry", "evidence_ledger", "rows",
                                                     "rows_failing_evidence_rule", "verified_container_vessels")})
        vessels = pd.read_parquet(cfg.out("processed", "vessels.parquet"))
        if len(vessels):
            print(vessels[["imo", "vessel_name", "classification_status", "evidence_check"]].to_string(index=False))
        problems = cfg.path("reports") / "tables" / "registry_problems.csv"
        if problems.exists() and len(p := pd.read_csv(problems)):
            print("evidence problems (rows are demoted until fixed):")
            print(p[["imo", "mmsi", "problem"]].to_string(index=False))
    print("\n=== validated-visit dataset ===")
    subprocess.run([sys.executable, str(ROOT / "scripts/build_validated_visit_dataset.py")], check=True)


if __name__ == "__main__":
    main()
