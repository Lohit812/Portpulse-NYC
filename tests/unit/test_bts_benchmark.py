"""Benchmark compatibility: only all-dimension matches are 'compatible'; elapsed time is never benchmarked."""

import importlib.util

from portpulse.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("bts", REPO_ROOT / "scripts/bts_benchmark.py")
bts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bts)


def test_national_or_other_year_benchmarks_are_context_only():
    res = {r["id"]: r for r in (bts.assess(b) for b in bts.BENCHMARKS)}
    assert res["bts_top25_container_dwell_2019"]["comparison"] == "context_only"
    assert res["bts_berthing_time_by_port_2024"]["comparison"] == "not_available"
    if res["bts_top25_container_dwell_2023_06"]["value"] is not None:      # needs data/raw/bts (git-ignored)
        assert res["bts_top25_container_dwell_2023_06"]["comparison"] == "context_only"
        assert res["bts_nynj_container_calls_vs_ais_pilot_arrivals"]["comparison"] == "context_only"


def test_only_an_all_yes_comparison_is_compatible():
    b = {"id": "x", "value": 1.0, "geography": "", "period": "", "ours": "",
         "compatibility": {"definition": "yes: same", "population": "yes", "geography": "yes", "period": "partial"}}
    assert bts.assess(b)["comparison"] == "context_only"
    b["compatibility"]["period"] = "yes: same year"
    assert bts.assess(b)["comparison"] == "compatible"


def test_population_mismatch_alone_prevents_compatibility():
    b = {**next(x for x in bts.BENCHMARKS if x["id"] == "bts_berthing_time_by_port_2024"), "value": 20.0}
    r = bts.assess(b)
    assert r["compatibility"]["geography"] == "yes" and r["compatibility"]["period"] == "yes"
    assert r["comparison"] == "context_only"          # proxy tier is not ICST-verified container ships


def test_no_benchmark_compares_pre_terminal_elapsed_time():
    assert not any("elapsed" in b["metric"] for b in bts.BENCHMARKS)
