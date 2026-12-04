import json

import pandas as pd


def _table(cfg, name):
    return pd.read_csv(cfg.path("reports") / "tables" / f"{name}.csv")


def test_all_scenarios_ran_with_invariants_and_uncertainty(demo_run):
    sc = _table(demo_run, "simulation_scenarios")
    names = set(sc["scenario"])
    assert {"A_baseline_empirical_replay", "B_arrival_smoothing", "E_disruption", "S_pooled_homogeneous_berths",
            "A2_fitted_stochastic_arrivals", "A3_synthetic_illustrative_poisson"} <= names
    assert any(n.startswith("C_capacity_plus") for n in names) and any(n.startswith("D_service_sigma") for n in names)
    for col in ("mean_queue_wait_hours", "median_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length",
                "maximum_queue_length", "berth_utilization", "vessels_completed", "unfinished_vessels"):
        assert sc[col].notna().all()
    assert (sc["replications"] == demo_run["simulation"]["replications"]).all()
    inv = _table(demo_run, "simulation_invariants")
    assert (inv["runs_passing"] == inv["runs_checked"]).all()
    d = _table(demo_run, "simulation_differences")
    assert ((d["ci_low"] <= d["mean_difference"]) & (d["mean_difference"] <= d["ci_high"])).all()


def test_paired_scenarios_share_arrival_counts_and_capacity_never_hurts(demo_run):
    runs = pd.read_parquet(demo_run.out("processed", "simulation_runs.parquet"))
    wide = runs.pivot(index="replication", columns="scenario", values="vessels_arrived")
    base = wide["A_baseline_empirical_replay"]
    for name in wide.columns:
        if name[0] in "BCDES" and not name.startswith("sens"):
            assert (wide[name] - base).abs().max() <= 1, name      # smoothing may move one arrival across warm-up
    waits = runs.pivot(index="replication", columns="scenario", values="mean_queue_wait_hours")
    for name in waits.columns:
        if name.startswith("C_capacity_plus") or name.startswith("S_pooled"):
            assert (waits[name] <= waits["A_baseline_empirical_replay"] + 1e-9).all(), name


def test_simulation_is_classified_exploratory(demo_run):
    status = json.loads(demo_run.out("processed", "simulation_status.json").read_text())
    assert status["classification"] == "exploratory_illustrative_scenario_model"
    fit = _table(demo_run, "simulation_service_fit")
    assert "berth occupancy" in fit["source"].iloc[0]              # never the pre-terminal target


def test_capacity_basis_is_labelled_observed_peak_occupancy(demo_run):
    berths = _table(demo_run, "simulation_modelled_berths")
    assert set(berths["capacity_basis"]) == {"observed_peak_concurrent_occupancy"}
    status = json.loads(demo_run.out("processed", "simulation_status.json").read_text())
    assert status["berth_capacity_basis"] == "observed_peak_concurrent_occupancy"


def test_simulation_step_skips_with_a_reason_when_inputs_are_too_sparse(demo_run, tmp_path):
    import copy
    import shutil

    from portpulse.config import Config
    from portpulse.pipeline import step_simulate
    raw = copy.deepcopy(dict(demo_run))
    cfg = Config(raw)
    cfg.root = tmp_path
    src = demo_run.out("processed", "visits.parquet")
    visits = pd.read_parquet(src).head(3)                       # far too few for a fit
    visits.to_parquet(cfg.out("processed", "visits.parquet"), index=False)
    shutil.copy(demo_run.path("geofences"), tmp_path / "g.geojson")
    step_simulate(cfg)
    status = json.loads(cfg.out("processed", "simulation_status.json").read_text())
    assert status["classification"] == "not_run" and "durations" in status["reason"]
    assert not (cfg.path("reports") / "tables" / "simulation_scenarios.csv").exists()
