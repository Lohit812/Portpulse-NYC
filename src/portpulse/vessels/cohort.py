"""Real-data cohort construction: the ONLY path by which real AIS rows get a vessel status.

Fail-closed rules:
  * no registry file           -> every vessel 'unknown'
  * no evidence ledger         -> empty ledger: every high-confidence container claim fails
  * evidence problems          -> rows demoted (apply_evidence_rule); if any row of an IMO fails,
                                  every row of that IMO is demoted, so an MMSI change cannot be
                                  verified through one good row
  * after classification       -> any verified_container whose rows did not all pass the
                                  evidence check raises EvidenceRuleViolation (should be impossible)
Validity periods are checked against the actual AIS observation span of each MMSI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from portpulse.vessels.registry import classify_vessels, load_registry, resolve_identity
from portpulse.vessels.verification import (
    EVIDENCE_COLUMNS,
    apply_evidence_rule,
    check_manual_registry,
)


class EvidenceRuleViolation(RuntimeError):
    """A vessel reached verified_container without passing the evidence rule."""


@dataclass
class CohortResult:
    resolved: pd.DataFrame
    vessels: pd.DataFrame
    problems: pd.DataFrame
    info: dict


def observation_spans(ais: pd.DataFrame) -> dict[int, tuple[pd.Timestamp, pd.Timestamp]]:
    """MMSI -> (first, last) timestamp over usable AIS rows."""
    usable = ais[~ais["excluded"]] if "excluded" in ais else ais
    usable = usable.dropna(subset=["timestamp_utc"])
    return {int(m): (g.min(), g.max()) for m, g in usable.groupby("mmsi")["timestamp_utc"]}


def _paths(cfg) -> tuple[Path, Path, Path]:
    p = cfg["paths"]
    return (cfg.path("registry"), cfg.root / p.get("vessel_evidence", "data/raw/vessel_evidence.csv"),
            cfg.root / p.get("vessel_evidence_dir", "data/raw/vessel_evidence"))


def _demote_whole_vessel(reg: pd.DataFrame) -> pd.DataFrame:
    reg = reg.copy()
    failed_imos = set(reg.loc[reg["evidence_check"] != "passed", "imo"].dropna())
    for imo in failed_imos:
        m = (reg["imo"] == imo) & (reg["evidence_check"] == "passed") & \
            (reg["vessel_category"].astype(str).str.lower() == "container") & (reg["source_confidence"] == "high")
        reg.loc[m, "source_confidence"] = "insufficient_evidence"
        reg.loc[m, "evidence_check"] = "demoted_with_vessel"
    return reg


def build_real_cohort(cfg, ais: pd.DataFrame, today: pd.Timestamp | None = None) -> CohortResult:
    if cfg.is_synthetic:
        raise RuntimeError("build_real_cohort is for real-data mode; the synthetic demo has no evidence ledger")
    reg_path, ev_path, ev_dir = _paths(cfg)
    if not reg_path.exists():
        resolved = ais.assign(registry_imo=pd.array([pd.NA] * len(ais), dtype="Int64"),
                              identity_match_method="unmatched", classification_status="unknown")
        empty = pd.DataFrame(columns=["imo", "vessel_identifier", "classification_status", "evidence_check"])
        return CohortResult(resolved, empty, pd.DataFrame(columns=["row", "imo", "mmsi", "problem"]),
                            {"registry": "absent", "evidence_ledger": "not read", "rows": 0,
                             "rows_failing_evidence_rule": 0, "verified_container_vessels": 0})
    reg = load_registry(reg_path)
    evidence = pd.read_csv(ev_path, dtype=str) if ev_path.exists() else pd.DataFrame(columns=EVIDENCE_COLUMNS)
    problems = check_manual_registry(reg, evidence, observation_spans(ais), ev_dir, today)
    checked = _demote_whole_vessel(apply_evidence_rule(reg, problems))
    vessels = classify_vessels(checked)
    by_imo = checked.groupby("imo")["evidence_check"].agg(lambda s: "passed" if (s == "passed").all() else "failed")
    vessels["evidence_check"] = vessels["imo"].map(by_imo).fillna("failed")
    bad = vessels[(vessels["classification_status"] == "verified_container") & (vessels["evidence_check"] != "passed")]
    if len(bad):
        raise EvidenceRuleViolation(f"verified_container without passing evidence: {bad['imo'].tolist()}")
    resolved = resolve_identity(ais, checked, vessels)
    n_ver = int((vessels["classification_status"] == "verified_container").sum())
    return CohortResult(resolved, vessels, problems, {
        "registry": "present", "evidence_ledger": "present" if ev_path.exists() else "absent (all claims fail)",
        "rows": int(len(reg)), "evidence_rows": int(len(evidence)),
        "rows_failing_evidence_rule": int(problems["row"].nunique()) if len(problems) else 0,
        "verified_container_vessels": n_ver,
        "status_counts": vessels["classification_status"].value_counts().to_dict()})
