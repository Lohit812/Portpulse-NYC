"""Artifact lineage for real-data runs: which inputs produced which outputs.

Each upstream step (ingest, quality, cohort, events) writes ``lineage_<step>.json`` in the
processed directory. It records SHA-256 hashes of every input file, of the configuration
sections and source modules that determine the step's behaviour, and of every output it wrote.
:func:`check` recomputes all of them. A record is stale if:
  * an output was modified or replaced after the step wrote it;
  * an input, configuration section or source module changed after the step ran;
  * the chain is broken (a step's input is not the output its upstream step recorded).
A missing record is itself a reason. Nothing stored can keep an evidence status valid once any
artifact it depends on has changed: the validation gate fails closed on any of these reasons.
"""

from __future__ import annotations

import glob
import hashlib
import json
from pathlib import Path

import pandas as pd

SRC = Path(__file__).resolve().parents[1]
STEPS = ("ingest", "quality", "cohort", "events")
CONFIG_SECTIONS = {"ingest": ("ingestion",), "quality": ("quality",), "cohort": ("cohort",), "events": ("events",)}
SOURCES = {
    "ingest": ("ingestion/adapters.py", "ingestion/schema.py"),
    "quality": ("quality/checks.py",),
    "cohort": ("vessels/cohort.py", "vessels/verification.py", "vessels/registry.py"),
    "events": ("events/detector.py", "geography/geofences.py"),
}


def sha(path: Path) -> str:
    path = Path(path)
    if not path.exists():
        return "absent"
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def config_hash(cfg, section: str) -> str:
    return hashlib.sha256(json.dumps(cfg[section], sort_keys=True, default=str).encode()).hexdigest()


def raw_ais_files(cfg) -> list[Path]:
    return sorted(Path(p) for p in glob.glob(str(cfg.path("raw_ais"))))


def step_files(cfg, step: str) -> tuple[dict[str, Path], dict[str, Path]]:
    """Input and output files of a step (names are stable keys)."""
    i, p = cfg.out("interim", "x").parent, cfg.out("processed", "x").parent
    ledger = cfg.root / cfg["paths"].get("vessel_evidence", "data/raw/vessel_evidence.csv")
    if step == "ingest":
        return {f"raw_ais/{f.name}": f for f in raw_ais_files(cfg)}, {"ais_canonical": i / "ais_canonical.parquet"}
    if step == "quality":
        return {"ais_canonical": i / "ais_canonical.parquet"}, {"ais_quality": i / "ais_quality.parquet"}
    if step == "cohort":
        return ({"ais_quality": i / "ais_quality.parquet", "registry": cfg.path("registry"), "evidence_ledger": ledger},
                {"ais_cohort": i / "ais_cohort.parquet", "vessels": p / "vessels.parquet"})
    if step == "events":
        return ({"ais_cohort": i / "ais_cohort.parquet", "geofences": cfg.path("geofences")},
                {"events": p / "events.parquet", "visits": p / "visits.parquet", "ais_states": p / "ais_states.parquet"})
    raise ValueError(step)


def _record(cfg, step: str) -> dict:
    ins, outs = step_files(cfg, step)
    return {"step": step,
            "inputs": {k: sha(v) for k, v in ins.items()},
            "config": {s: config_hash(cfg, s) for s in CONFIG_SECTIONS[step]},
            "sources": {s: sha(SRC / s) for s in SOURCES[step]},
            "outputs": {k: sha(v) for k, v in outs.items()}}


def path(cfg, step: str) -> Path:
    return cfg.out("processed", f"lineage_{step}.json")


def write(cfg, step: str) -> dict:
    rec = {**_record(cfg, step), "written_utc": pd.Timestamp.now(tz="UTC").isoformat()}
    path(cfg, step).write_text(json.dumps(rec, indent=2))
    return rec


UPSTREAM = {"quality": ("ingest", "ais_canonical"), "cohort": ("quality", "ais_quality"),
            "events": ("cohort", "ais_cohort")}


def check(cfg, steps=STEPS) -> list[str]:
    """Reasons the stored lineage no longer describes the current artifacts (empty = consistent)."""
    reasons, stored = [], {}
    for step in steps:
        p = path(cfg, step)
        if not p.exists():
            reasons.append(f"lineage missing for step '{step}' (rerun it so its inputs and outputs are recorded)")
            continue
        stored[step] = old = json.loads(p.read_text())
        now = _record(cfg, step)
        for part, label in (("outputs", "output modified after the step wrote it"),
                            ("inputs", "input changed after the step ran"),
                            ("config", "configuration changed after the step ran"),
                            ("sources", "source code changed after the step ran")):
            changed = sorted(k for k in set(old.get(part, {})) | set(now[part])
                             if old.get(part, {}).get(k) != now[part].get(k))
            if changed:
                reasons.append(f"stale '{step}': {label}: {', '.join(changed)}")
    for step, (up, key) in UPSTREAM.items():
        if step in stored and up in stored and stored[step]["inputs"].get(key) != stored[up]["outputs"].get(key):
            reasons.append(f"broken lineage: '{step}' did not run on the '{key}' that '{up}' recorded")
    return reasons
