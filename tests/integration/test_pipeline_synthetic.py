import hashlib
from pathlib import Path

import pandas as pd

import portpulse
from portpulse.synthetic.generator import generate
from tests.conftest import make_small_cfg


def _table(cfg, name):
    return pd.read_csv(cfg.path("reports") / "tables" / f"{name}.csv")


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_generator_is_deterministic_and_seed_sensitive(tmp_path, demo_cfg_template):
    a = generate(make_small_cfg(tmp_path / "a", demo_cfg_template, n_days=6))
    b = generate(make_small_cfg(tmp_path / "b", demo_cfg_template, n_days=6))
    c = generate(make_small_cfg(tmp_path / "c", demo_cfg_template, n_days=6, seed=7))
    assert _digest(a["raw_ais"]) == _digest(b["raw_ais"])
    assert _digest(a["truth"]) == _digest(b["truth"])
    assert _digest(a["raw_ais"]) != _digest(c["raw_ais"])


def test_ground_truth_is_stored_apart_and_never_referenced_by_reconstruction_code(demo_run):
    assert demo_run.path("ground_truth_dir").name == "ground_truth"
    raw_cols = pd.read_csv(demo_run.path("raw_ais"), nrows=1).columns
    assert not any("truth" in c or "terminal" in c for c in raw_cols)
    src = Path(portpulse.__file__).parent
    for pkg in ("events", "features", "quality", "ingestion", "vessels", "geography", "modeling", "simulation"):
        for f in (src / pkg).glob("*.py"):
            assert "ground_truth" not in f.read_text(), f"{f} must not touch ground truth"


def test_synthetic_defects_are_present_and_detected(demo_run):
    q = _table(demo_run, "quality_summary").set_index("flag")["rows_flagged"]
    for flag in ("invalid_coordinates", "bad_timestamp", "duplicate", "out_of_order", "gap_before",
                 "identifier_inconsistent", "position_spike", "conflicting_position", "invalid_sog", "invalid_heading"):
        assert q[flag] > 0, flag
    ais = pd.read_parquet(demo_run.out("interim", "ais_quality.parquet"))
    raw_rows = sum(1 for _ in open(demo_run.path("raw_ais"))) - 1
    assert len(ais) == raw_rows                      # flagged, never silently dropped


def test_event_reconstruction_against_ground_truth(demo_run):
    by_type = _table(demo_run, "event_validation_by_type").set_index("event_type")
    for etype in ("harbor_entry", "harbor_exit", "berth_departure"):
        assert by_type.loc[etype, "precision"] >= 0.97 and by_type.loc[etype, "recall"] >= 0.97
    assert by_type.loc["terminal_arrival", "recall"] >= 0.93
    assert by_type.loc["terminal_arrival", "precision"] >= 0.93
    assert by_type.loc["anchorage_start", "precision"] >= 0.93
    assert by_type.loc["harbor_entry", "abs_error_min_median"] < 1.0
    by_q = _table(demo_run, "event_validation_by_quality").set_index("quality_status")
    assert by_q.loc["ok", "truth_within_plausible_interval"] >= 0.98
    assert by_q.loc["ok", "abs_error_min_max"] <= demo_run["events"]["primary_max_interval_minutes"]
    tv = _table(demo_run, "target_validation_summary")
    assert (tv["target_mae_hours"] < 0.25).all() and (tv["terminal_correct"] == 1.0).all()


def test_primary_cohort_contains_only_verified_container_vessels(demo_run):
    visits = pd.read_parquet(demo_run.out("processed", "visits.parquet"))
    assert set(visits.loc[visits["primary_eligible"], "classification_status"]) == {"verified_container"}
    assert (visits.loc[~visits["primary_eligible"], "exclusion_reason"] != "").all()
    assert visits["visit_id"].is_unique
    elig = visits[visits["primary_eligible"]]
    assert (elig["pre_terminal_elapsed_hours"] > 0).all()
    assert (elig["elapsed_lower_hours"] <= elig["elapsed_upper_hours"]).all()
    # missing events are never filled in
    assert visits.loc[visits["left_censored"], "entry_utc"].isna().all()


def test_every_report_table_and_figure_is_labelled_synthetic(demo_run):
    tables = list((demo_run.path("reports") / "tables").glob("*.csv"))
    assert len(tables) >= 25
    for t in tables:
        assert set(pd.read_csv(t)["data_label"]) <= {"SYNTHETIC"}, t.name
    assert "fictional" in (demo_run.path("reports") / "generated_results.md").read_text()
    assert len(list((demo_run.path("reports") / "figures").glob("*.png"))) >= 5
    assert (demo_run.path("reports") / "review" / "review_labels.csv").exists()


def test_review_labels_are_never_overwritten(demo_run):
    from portpulse.reporting.review import build_review_pack
    labels = demo_run.path("reports") / "review" / "review_labels.csv"
    labels.write_text(labels.read_text() + "V123,reviewer,2031-07-01,yes,yes,yes,yes,,,chart,ok\n")
    build_review_pack(demo_run, pd.read_parquet(demo_run.out("processed", "visits.parquet")))
    assert "V123" in labels.read_text()


def test_synthetic_run_records_every_step_completed(demo_run):
    import json
    status = json.loads(demo_run.out("processed", "run_status.json").read_text())
    assert list(status) == ["generate", "ingest", "quality", "cohort", "events", "validate-events", "features",
                            "train", "evaluate", "simulate", "report"]
    assert all(v["state"] == "completed" for v in status.values())
    assert not (demo_run.path("reports") / "run_feasibility_report.md").exists()
