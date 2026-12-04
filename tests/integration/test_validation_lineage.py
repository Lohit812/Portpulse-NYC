"""Stale or modified artifacts cannot keep a valid evidence status (fabricated fixture, MID 999).

The `ready` fixture is a fully evidenced fixture run whose gate is open. Each test changes ONE thing
after the run, without re-running the step that owns it, and checks that the gate closes with a
reason naming it. Honest re-runs re-open the gate, so the check is about lineage, not a one-way lock.
"""

import json

import pandas as pd
import pytest

from portpulse.datasets import lineage
from portpulse.datasets import validation_state as vs
from portpulse.pipeline import (
    real_modeling_gate,
    step_cohort,
    step_events,
    step_quality,
    step_validate_events,
)
from tests.integration.test_modeling_gate import ready  # noqa: F401  (fixture)

ARTIFACTS = {
    "ais_canonical": ("interim", "ais_canonical.parquet", "ingest"),
    "ais_quality": ("interim", "ais_quality.parquet", "quality"),
    "ais_cohort": ("interim", "ais_cohort.parquet", "cohort"),
    "vessels": ("processed", "vessels.parquet", "cohort"),
    "events": ("processed", "events.parquet", "events"),
    "visits": ("processed", "visits.parquet", "events"),
    "ais_states": ("processed", "ais_states.parquet", "events"),
}


def _tamper(path):
    """A plausible silent edit: drop the last row and write the file back."""
    df = pd.read_parquet(path)
    df.iloc[:-1].to_parquet(path, index=False)


def test_fixture_gate_is_open_and_every_step_has_lineage(ready):  # noqa: F811
    assert real_modeling_gate(ready)["open"]
    assert lineage.check(ready) == []
    fp = vs.fingerprint(ready)
    for key in ARTIFACTS:
        assert fp[key] != "absent", key
    assert fp["raw_ais"] and set(fp["config"]) >= {"quality", "cohort", "events"}
    assert "events/detector.py" in fp["sources"] and set(fp["lineage"]) == set(lineage.STEPS)


@pytest.mark.parametrize("name", list(ARTIFACTS))
def test_a_silently_modified_artifact_closes_the_gate(ready, name):  # noqa: F811
    kind, fname, step = ARTIFACTS[name]
    _tamper(ready.out(kind, fname))
    g = real_modeling_gate(ready)
    assert not g["open"]
    assert any(f"stale '{step}'" in r and name in r for r in g["reasons"]), g["reasons"]
    assert any("stale validation manifest" in r and name in r for r in g["reasons"]), g["reasons"]


def test_a_changed_event_configuration_closes_the_gate(ready):  # noqa: F811
    ready["events"]["berth_min_minutes"] = 90.0
    g = real_modeling_gate(ready)
    assert not g["open"] and any("stale 'events': configuration changed" in r for r in g["reasons"])


def test_a_changed_quality_configuration_closes_the_gate(ready):  # noqa: F811
    ready["quality"]["gap_minutes"] = 45.0
    g = real_modeling_gate(ready)
    assert not g["open"] and any("stale 'quality': configuration changed" in r for r in g["reasons"])


def test_changed_source_code_closes_the_gate(ready, tmp_path, monkeypatch):  # noqa: F811
    src = tmp_path / "detector_copy.py"
    src.write_text("# version 1\n")
    monkeypatch.setitem(lineage.SOURCES, "events", (str(src),))
    lineage.write(ready, "events")
    step_validate_events(ready)
    assert real_modeling_gate(ready)["open"]
    src.write_text("# version 2\n")
    g = real_modeling_gate(ready)
    assert not g["open"] and any("source code changed" in r for r in g["reasons"])


def test_a_missing_lineage_record_closes_the_gate(ready):  # noqa: F811
    lineage.path(ready, "cohort").unlink()
    g = real_modeling_gate(ready)
    assert not g["open"] and any("lineage missing for step 'cohort'" in r for r in g["reasons"])


def test_rerunning_an_upstream_step_without_its_downstream_step_is_detected(ready):  # noqa: F811
    """Quality and cohort re-run on modified AIS; events is NOT re-run: its outputs describe old inputs."""
    ais = pd.read_parquet(ready.out("interim", "ais_canonical.parquet"))
    ais.iloc[:-1].to_parquet(ready.out("interim", "ais_canonical.parquet"), index=False)
    lineage.write(ready, "ingest")              # as if ingest had produced this file
    step_quality(ready)
    step_cohort(ready)
    g = real_modeling_gate(ready)
    assert not g["open"]
    assert any("stale 'events': input changed after the step ran: ais_cohort" in r for r in g["reasons"])
    assert any("broken lineage: 'events'" in r for r in g["reasons"])


def test_honest_reruns_restore_the_gate_and_the_change_is_logged(ready):  # noqa: F811
    _tamper(ready.out("processed", "visits.parquet"))
    assert not real_modeling_gate(ready)["open"]
    step_events(ready)                           # re-run the owning step from its recorded inputs
    step_validate_events(ready)
    assert real_modeling_gate(ready)["open"]
    hist = [json.loads(x) for x in ready.out("processed", "validation_history.jsonl").read_text().splitlines()]
    assert len(hist) >= 2 and hist[-1]["changed_inputs"] != "first record"


def test_editing_a_stored_status_file_cannot_open_the_gate(ready):  # noqa: F811
    ready["modeling"]["real_data_gate"]["min_validated_visits"] = 2       # gate now closed on evidence
    assert not real_modeling_gate(ready)["open"]
    status = ready.out("processed", "event_validation_status.json")
    status.write_text(json.dumps({"validated_visits": 500, "independent_confirmed_visits": 500}))
    manifest = ready.out("processed", "validation_manifest.json")
    m = json.loads(manifest.read_text())
    m["counts"]["validated_visits"] = 500
    manifest.write_text(json.dumps(m))
    g = real_modeling_gate(ready)
    assert not g["open"] and g["counts"]["validated_visits"] == 1
