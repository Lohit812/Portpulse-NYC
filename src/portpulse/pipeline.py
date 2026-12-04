"""Pipeline steps. Each step reads files written by earlier steps and writes its own,
so any step can be re-run and inspected on its own."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import duckdb
import pandas as pd

from portpulse.config import Config
from portpulse.datasets import lineage
from portpulse.geography.geofences import GeofenceSet
from portpulse.ingestion.adapters import get_adapter
from portpulse.quality.checks import quality_summary, run_quality_checks
from portpulse.vessels.registry import (
    classify_vessels,
    cohort_flow,
    load_registry,
    registry_conflicts,
    resolve_identity,
)

log = logging.getLogger(__name__)


def table(cfg: Config, name: str, df: pd.DataFrame) -> None:
    """Write a report table as CSV, stamped with the data label."""
    path = cfg.path("reports") / "tables" / f"{name}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    out["data_label"] = "SYNTHETIC" if cfg.is_synthetic else "REAL"
    out.to_csv(path, index=False)
    log.info("wrote table %s (%d rows)", path.relative_to(cfg.root), len(out))


def load_geofences(cfg: Config) -> GeofenceSet:
    geo = GeofenceSet.load(cfg.path("geofences"))
    if not cfg.is_synthetic and not geo.all_reviewed:
        log.warning("REAL mode with UNREVIEWED geofences (%s): events are provisional", geo.version)
    return geo


def step_generate(cfg: Config) -> None:
    if not cfg.is_synthetic:
        raise RuntimeError("synthetic generation is only available in synthetic mode")
    from portpulse.synthetic.generator import generate
    generate(cfg)


def step_ingest(cfg: Config) -> None:
    adapter = get_adapter(cfg["ingestion"]["adapter"])
    ais = adapter.load(cfg.path("raw_ais"))
    ais.to_parquet(cfg.out("interim", "ais_canonical.parquet"), index=False)
    lineage.write(cfg, "ingest")
    log.info("ingested %d AIS rows from %s", len(ais), adapter.source_dataset)


def step_quality(cfg: Config) -> None:
    ais = pd.read_parquet(cfg.out("interim", "ais_canonical.parquet"))
    checked = run_quality_checks(ais, cfg["quality"])
    path = cfg.out("interim", "ais_quality.parquet")
    checked.to_parquet(path, index=False)
    lineage.write(cfg, "quality")
    table(cfg, "quality_summary", quality_summary(checked))
    by_vessel = duckdb.sql(f"""
        SELECT mmsi,
               count(*)                                              AS rows_total,
               sum(excluded::INT)                                    AS rows_excluded,
               sum(qf_gap_before::INT)                               AS gaps,
               round(max(gap_minutes_before), 1)                     AS longest_gap_minutes,
               round(median(gap_minutes_before) FILTER (WHERE NOT excluded), 2) AS median_interval_minutes,
               sum(qf_implied_speed::INT)                            AS implied_speed_flags
        FROM read_parquet('{path}') GROUP BY mmsi ORDER BY mmsi""").df()
    table(cfg, "quality_by_mmsi", by_vessel)
    decisions = (checked[checked["excluded"]].groupby("exclusion_reason").size()
                 .rename("rows_excluded").reset_index())
    table(cfg, "quality_exclusion_decisions", decisions)


def step_cohort(cfg: Config) -> None:
    """Vessel classification. Real-data mode goes through the evidence rule (fail closed);
    the synthetic demo keeps its fictional registry path unchanged."""
    ais = pd.read_parquet(cfg.out("interim", "ais_quality.parquet"))
    if cfg.is_synthetic:
        reg = load_registry(cfg.path("registry"))
        vessels = classify_vessels(reg)
        resolved = resolve_identity(ais, reg, vessels)
        conflicts = registry_conflicts(reg)
    else:
        from portpulse.vessels.cohort import build_real_cohort
        result = build_real_cohort(cfg, ais)
        vessels, resolved = result.vessels, result.resolved
        table(cfg, "registry_problems", result.problems)
        write_json(cfg, "cohort_evidence_status.json", result.info)
        conflicts = registry_conflicts(load_registry(cfg.path("registry"))) if cfg.path("registry").exists() \
            else pd.DataFrame(columns=["imo", "conflict", "detail"])
        log.info("real-data cohort: %s", result.info)
    resolved.to_parquet(cfg.out("interim", "ais_cohort.parquet"), index=False)
    vessels.to_parquet(cfg.out("processed", "vessels.parquet"), index=False)
    lineage.write(cfg, "cohort")
    table(cfg, "vessel_classification", vessels)
    table(cfg, "registry_conflicts", conflicts)
    table(cfg, "cohort_flow", cohort_flow(resolved, cfg["cohort"]["primary_statuses"],
                                          cfg["cohort"]["sensitivity_statuses"]))


def write_json(cfg: Config, name: str, obj: dict) -> None:
    path = cfg.out("processed", name)
    path.write_text(json.dumps(obj, indent=2, default=str))


def step_events(cfg: Config) -> None:
    from portpulse.events.detector import detect_events
    ais = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"))
    events, visits, trace = detect_events(ais, load_geofences(cfg), cfg["events"])
    events.to_parquet(cfg.out("processed", "events.parquet"), index=False)
    visits.to_parquet(cfg.out("processed", "visits.parquet"), index=False)
    trace.to_parquet(cfg.out("processed", "ais_states.parquet"), index=False)
    lineage.write(cfg, "events")
    flow = (visits.groupby(["classification_status", "primary_eligible", "exclusion_reason"]).size()
            .rename("visits").reset_index())
    table(cfg, "visit_eligibility_flow", flow)
    log.info("reconstructed %d events, %d visits (%d primary-eligible)", len(events), len(visits),
             int(visits["primary_eligible"].sum()))


def step_validate_events(cfg: Config) -> None:
    """Event validation. Quantitative only in synthetic mode, where ground truth exists."""
    from portpulse.reporting.review import build_review_pack
    events = pd.read_parquet(cfg.out("processed", "events.parquet"))
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    build_review_pack(cfg, visits)
    if not cfg.is_synthetic:
        from portpulse.datasets.validation_state import record
        rec = record(cfg)                       # manifest + append-only history of every change
        c = rec.get("counts", {})
        write_json(cfg, "event_validation_status.json", {
            "status": "informational only; the modelling gate recomputes from evidence and ignores this file",
            "validated_visits": c.get("validated_visits", 0),
            "independent_confirmed_visits": c.get("independent_confirmed_visits", 0),
            "event_accuracy": "computed only from agreeing independent records (see event_review.summarise)"})
        if rec.get("stale_reasons"):
            log.warning("validation state changed since the last run: %s", "; ".join(rec["stale_reasons"]))
        return
    from portpulse.evaluation import event_validation as evv
    truth = pd.read_parquet(cfg.path("ground_truth_dir") / "visits_truth.parquet")
    primary = events[events["classification_status"].isin(cfg["cohort"]["primary_statuses"])
                     & (events["quality_status"] != "transient_crossing")]
    t_ev = evv.truth_events(truth)
    t_ev = t_ev[t_ev["vessel_identifier"].isin(primary["vessel_identifier"].unique())]
    matches = evv.match_events(primary, t_ev, cfg["validation"]["match_tolerance_minutes"])
    matches.to_parquet(cfg.out("processed", "event_validation_matches.parquet"), index=False)
    table(cfg, "event_validation_by_type", evv.summarise(matches, "event_type"))
    det = matches[matches["outcome"] != "FN"]
    table(cfg, "event_validation_by_quality", evv.summarise(det, "quality_status"))
    tp = matches[matches["outcome"] == "TP"]
    dist = (tp.groupby("event_type")["abs_error_minutes"]
            .quantile([0.5, 0.75, 0.9, 0.95, 0.99, 1.0]).unstack().round(2).reset_index())
    dist.columns = ["event_type"] + [f"q{int(float(c) * 100)}" for c in dist.columns[1:]]
    table(cfg, "event_validation_error_quantiles", dist)
    table(cfg, "event_validation_unmatched", matches[matches["outcome"] != "TP"].drop(
        columns=["abs_error_minutes", "truth_in_interval"], errors="ignore"))
    tv = evv.validate_targets(visits, matches, truth)
    tv.to_parquet(cfg.out("processed", "target_validation.parquet"), index=False)
    elig = tv[tv["primary_eligible"] & tv["truth_visit_id"].notna()]
    summary = (elig.groupby("data_quality_category")
               .agg(visits=("visit_id", "size"),
                    target_mae_hours=("target_abs_error_hours", "mean"),
                    target_p90_abs_error_hours=("target_abs_error_hours", lambda s: s.quantile(0.9)),
                    target_max_abs_error_hours=("target_abs_error_hours", "max"),
                    true_within_bounds=("true_within_target_bounds", "mean"),
                    terminal_correct=("terminal_correct", "mean")).reset_index())
    table(cfg, "target_validation_summary", summary)


def step_features(cfg: Config) -> None:
    from portpulse.features.build import audit_features, compute_features, feature_specs
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    events = pd.read_parquet(cfg.out("processed", "events.parquet"))
    trace = pd.read_parquet(cfg.out("processed", "ais_states.parquet"))
    vessels = pd.read_parquet(cfg.out("processed", "vessels.parquet"))
    weather = pd.read_parquet(cfg.path("weather"))
    geo = load_geofences(cfg)
    terminals = sorted({z.terminal_id for z in geo.of_type("terminal_berth")})
    rows = visits[visits["primary_eligible"]].copy()
    rows["prediction_time_utc"] = rows["entry_latest_utc"]
    feats = compute_features(rows, events, trace, vessels, weather, geo, cfg["features"],
                             cfg["cohort"]["primary_statuses"], cfg["events"]["long_gap_minutes"])
    keep = ["visit_id", "entry_utc", "terminal_arrival_utc", "terminal_arrival_available_utc", "terminal_id",
            "pre_terminal_elapsed_hours", "elapsed_lower_hours", "elapsed_upper_hours",
            "data_quality_category", "n_anchorage_episodes", "anchorage_hours_inferred"]
    table_df = rows[keep].merge(feats, on="visit_id").sort_values("prediction_time_utc").reset_index(drop=True)
    audit = audit_features(feature_specs(cfg["features"]["arrival_windows_hours"], terminals), table_df)
    table_df.to_parquet(cfg.out("processed", "modeling_table.parquet"), index=False)
    audit.to_parquet(cfg.out("processed", "feature_audit.parquet"), index=False)
    table(cfg, "feature_audit", audit)
    bad = audit[~audit["eligible"]]["feature_name"].tolist()
    log.info("modeling table: %d visits x %d columns; features failing the availability audit: %s",
             len(table_df), table_df.shape[1], bad)


# Real-data modelling gate. Predictive performance on real data is NOT reported until the
# validated-visit dataset, RECOMPUTED from the registry/evidence ledger, the detector outputs and
# the human review labels (portpulse.datasets.validation_state), meets every threshold: distinct
# verified vessels, validated visits, accepting reviewers, double review and independent
# confirmation. No stored file (CSV, status JSON, manifest) can open it.
def real_modeling_gate(cfg: Config) -> dict:
    from portpulse.datasets.validation_state import gate
    return gate(cfg)


def _gate_closed(cfg: Config, step: str) -> bool:
    if cfg.is_synthetic:
        return False
    gate = real_modeling_gate(cfg)
    write_json(cfg, "modeling_status.json", {"step": step, **gate,
               "result": "real-data predictive performance NOT reported" if not gate["open"] else "gate open"})
    if not gate["open"]:
        log.warning("real-data modelling gate closed; %s skipped: %s", step, "; ".join(gate["reasons"]))
    return not gate["open"]


def _gate_result(cfg: Config) -> dict:
    return {"state": SKIPPED_INSUFFICIENT_EVIDENCE,
            "reason": "validated-cohort gate closed: " + "; ".join(real_modeling_gate(cfg)["reasons"])}




def step_train(cfg: Config) -> dict | None:
    if _gate_closed(cfg, "train"):
        return _gate_result(cfg)
    from portpulse.modeling.train import train_all
    mt = pd.read_parquet(cfg.out("processed", "modeling_table.parquet"))
    audit = pd.read_parquet(cfg.out("processed", "feature_audit.parquet"))
    out = train_all(mt, audit, cfg["modeling"], cfg["seed"])
    out["predictions"].to_parquet(cfg.out("processed", "model_predictions.parquet"), index=False)
    out["splits"].to_parquet(cfg.out("processed", "splits.parquet"), index=False)
    for name in ("cv_results", "split_summary", "target_summary", "shap_global", "shap_local", "shap_stability"):
        table(cfg, f"model_{name}", out[name])


def step_evaluate(cfg: Config) -> dict | None:
    if _gate_closed(cfg, "evaluate"):
        return _gate_result(cfg)
    from portpulse.modeling.evaluate import evaluate
    preds = pd.read_parquet(cfg.out("processed", "model_predictions.parquet"))
    out = evaluate(preds, cfg["modeling"], cfg["seed"])
    out.pop("test_predictions").to_parquet(cfg.out("processed", "test_predictions.parquet"), index=False)
    for name, df in out.items():
        table(cfg, name, df)


def _max_concurrent_berths(visits: pd.DataFrame) -> dict[str, int]:
    """Largest number of cohort vessels simultaneously between terminal arrival and berth departure."""
    out = {}
    v = visits.dropna(subset=["terminal_arrival_utc", "berth_departure_utc"])
    for term, g in v[v["terminal_id"] != ""].groupby("terminal_id"):
        ev = pd.concat([pd.Series(1, index=g["terminal_arrival_utc"]), pd.Series(-1, index=g["berth_departure_utc"])])
        ev = ev.reset_index().sort_values(["index", 0])     # departures before arrivals at ties
        out[str(term)] = int(ev[0].cumsum().max())
    return out


CAPACITY_BASES = ("verified_inventory", "hypothetical")
# Terminology. A *service position* is one place where the model serves one vessel at a time.
# OBSERVED_PEAK_BASIS = "the most verified container vessels the detector saw berthed at the
# same time at that terminal". It is NOT a berth count and NOT terminal capacity (quay length,
# cranes, labour). If detection is complete it is a lower bound on the service positions
# the terminal actually had for these vessels; modelling with it therefore tends to
# OVERSTATE simulated queueing.
OBSERVED_PEAK_BASIS = "observed_peak_concurrent_occupancy"


def resolve_berths(cfg: Config, cohort: pd.DataFrame, terminals: set[str]) -> tuple[dict[str, int], str]:
    """Modelled berths per terminal and the basis for them.

    ``berths_by_terminal`` is either ``observed_peak_concurrent_occupancy`` (see
    OBSERVED_PEAK_BASIS; ``max_observed_concurrency`` is accepted as an old name) or an explicit mapping, which must come with ``berth_capacity_basis`` set to
    ``verified_inventory`` (cite the source in data_sources.yml) or ``hypothetical``.
    """
    scfg = cfg["simulation"]
    spec = scfg["berths_by_terminal"]
    if spec in ("observed_peak_concurrent_occupancy", "max_observed_concurrency"):   # second name: deprecated alias
        berths, basis = _max_concurrent_berths(cohort), OBSERVED_PEAK_BASIS
    elif isinstance(spec, dict):
        basis = scfg.get("berth_capacity_basis")
        if basis not in CAPACITY_BASES:
            raise ValueError("an explicit berths_by_terminal mapping needs simulation.berth_capacity_basis "
                             f"set to one of {CAPACITY_BASES}")
        berths = {str(k): int(v) for k, v in spec.items()}
        if any(v < 1 for v in berths.values()):
            raise ValueError("every configured terminal needs at least one berth")
    else:
        raise ValueError("simulation.berths_by_terminal must be 'observed_peak_concurrent_occupancy' or a mapping")
    missing = sorted(terminals - set(berths))
    if missing:
        raise ValueError(f"no modelled berths for terminals that appear in the arrivals: {missing}")
    return berths, basis


def step_simulate(cfg: Config) -> None:
    """Exploratory scenario model. Inputs: reconstructed arrival times and AIS-inferred
    berth occupancy. No independent queue or service measurements exist, so nothing here
    is calibrated or validated against real berth operations.

    If the inputs are too sparse to fit, the step records why and stops instead of
    producing numbers from an unsupported fit."""
    import numpy as np

    from portpulse.simulation import inputs as sim_inputs
    from portpulse.simulation.experiments import run_experiments
    visits = pd.read_parquet(cfg.out("processed", "visits.parquet"))
    cohort = visits[visits["classification_status"].isin(cfg["cohort"]["primary_statuses"])]
    entered = cohort.dropna(subset=["entry_utc"]).sort_values("entry_utc")
    replay = entered[entered["terminal_id"] != ""]          # a berth pool needs a known terminal
    arrivals = sim_inputs.empirical_replay(replay["entry_utc"])
    local_hour = replay["entry_utc"].dt.tz_convert(cfg["features"]["local_timezone"]).dt.hour.to_numpy()
    check = sim_inputs.poisson_check(arrivals, local_hour)
    check["visits_dropped_no_terminal"] = int(len(entered) - len(replay))
    table(cfg, "simulation_arrival_check", pd.DataFrame([check]))
    occupancy = cohort["berth_occupancy_hours_inferred"].to_numpy(dtype=float)
    try:
        fit = sim_inputs.fit_lognormal(occupancy)
        if len(arrivals) < 2:
            raise sim_inputs.InsufficientDataError(f"only {len(arrivals)} usable arrivals")
    except sim_inputs.InsufficientDataError as exc:
        log.warning("simulation skipped: %s", exc)
        write_json(cfg, "simulation_status.json", {"classification": "not_run", "reason": str(exc)})
        return
    fit["source"] = "AIS-inferred berth occupancy (stationary in a berth zone), not measured cargo-handling time"
    berths, basis = resolve_berths(cfg, cohort, set(replay["terminal_id"]))
    table(cfg, "simulation_modelled_berths", pd.DataFrame(
        [{"terminal_id": k, "modelled_berths": v, "capacity_basis": basis} for k, v in berths.items()]))
    out = run_experiments(arrivals, replay["terminal_id"].to_numpy(), local_hour, berths, fit,
                          cfg["simulation"], cfg["seed"], check)
    skipped = out.pop("skipped_scenarios")
    grid = cfg["simulation"].get("smoothing_alpha_grid")
    if grid:
        from portpulse.simulation.experiments import smoothing_sensitivity
        table(cfg, "simulation_smoothing_sensitivity", smoothing_sensitivity(
            arrivals, replay["terminal_id"].to_numpy(), berths, fit, grid, cfg["simulation"]["replications"],
            cfg["simulation"]["warmup_hours"], cfg["seed"]))
    tds = cfg["simulation"].get("terminal_day_smoothing")
    if tds:
        from portpulse.simulation.experiments import terminal_day_smoothing
        table(cfg, "simulation_terminal_day_smoothing", terminal_day_smoothing(
            arrivals, replay["terminal_id"].to_numpy(), replay["entry_utc"].iloc[0], berths, fit, tds["alphas"],
            cfg["simulation"]["replications"], cfg["simulation"]["warmup_hours"], cfg["seed"],
            cfg["features"]["local_timezone"]))
    out.pop("example_log").to_parquet(cfg.out("processed", "simulation_example_log.parquet"), index=False)
    out.pop("simulation_runs").to_parquet(cfg.out("processed", "simulation_runs.parquet"), index=False)
    for name, df in out.items():
        table(cfg, name, df)
    table(cfg, "simulation_service_fit", pd.DataFrame([fit]))
    base = out["simulation_scenarios"].set_index("scenario").loc["A_baseline_empirical_replay"]
    anch = cohort.loc[cohort["primary_eligible"], "anchorage_hours_inferred"]
    table(cfg, "simulation_plausibility_check", pd.DataFrame([
        {"quantity": "simulated mean berth-queue wait (terminal-specific berths), hours", "value": base["mean_queue_wait_hours"]},
        {"quantity": "simulated p90 berth-queue wait, hours", "value": base["p90_queue_wait_hours"]},
        {"quantity": "AIS-inferred mean anchorage-polygon time per eligible visit, hours", "value": anch.mean()},
        {"quantity": "AIS-inferred p90 anchorage-polygon time, hours", "value": anch.quantile(0.9)},
        {"quantity": "share of eligible visits with an inferred anchorage episode", "value": (anch > 0).mean()},
    ]).assign(note="Different quantities: anchorage time is a proxy that also contains weather and other holds. "
                   "This is a plausibility comparison, NOT a validation."))
    write_json(cfg, "simulation_status.json", {
        "classification": "exploratory_illustrative_scenario_model",
        "reason": "no independent berth-queue or service-time measurements are available",
        "modelled_berths": berths,
        "berth_capacity_basis": basis,
        "service_position_terminology": "modelled_berths = modelled service positions (one vessel each); "
                                        "observed peak concurrent occupancy is not a berth count",
        "skipped_scenarios": skipped,
        "berth_structure": "one pool per terminal; berths identical within a terminal",
        "arrival_population": "verified container vessels only (other traffic is not simulated)",
        "horizon_hours": float(np.max(arrivals) + 24.0)})


def step_report(cfg: Config) -> None:
    from portpulse.reporting.figures import make_figures, write_generated_results
    made = make_figures(cfg)
    write_generated_results(cfg)
    log.info("figures: %s; results summary: reports/generated_results.md", ", ".join(made))


STEPS = {
    "generate": step_generate, "ingest": step_ingest, "quality": step_quality, "cohort": step_cohort,
    "events": step_events, "validate-events": step_validate_events, "features": step_features,
    "train": step_train, "evaluate": step_evaluate, "simulate": step_simulate, "report": step_report,
}


def step_pilot(cfg: Config) -> None:
    from portpulse.pilot import run_pilot
    run_pilot(cfg)


# Steps that are run on request only (never by ``run all``).
EXTRA_STEPS = {"pilot": step_pilot}


# --- Execution states --------------------------------------------------------------------
# Every step of ``run all`` ends in exactly one of these states (recorded in run_status.json):
COMPLETED = "completed"
SKIPPED_INSUFFICIENT_EVIDENCE = "skipped_insufficient_evidence"   # nothing validated to work on
BLOCKED_MISSING_INPUT = "blocked_missing_input"                   # evidence exists, an input does not
FAILED = "failed"                                                 # the step raised an error
EXECUTION_STATES = (COMPLETED, SKIPPED_INSUFFICIENT_EVIDENCE, BLOCKED_MISSING_INPUT, FAILED)
# Real-data steps that need a validated empirical cohort (never run on unverified candidates).
EVIDENCE_DEPENDENT_STEPS = ("features", "train", "evaluate", "simulate")


class PipelineFailed(RuntimeError):
    """At least one step failed; run_status.json says which and why."""


def evidence_counts(cfg: Config) -> dict:
    """Verified vessels (evidence rule) and primary-eligible visits produced so far in this run."""
    out = {"verified_container_vessels": 0, "visits": 0, "primary_eligible_visits": 0}
    status = cfg.out("processed", "cohort_evidence_status.json")
    if status.exists():
        out["verified_container_vessels"] = int(json.loads(status.read_text()).get("verified_container_vessels", 0))
    visits = cfg.out("processed", "visits.parquet")
    if visits.exists():
        v = pd.read_parquet(visits, columns=["primary_eligible"])
        out["visits"], out["primary_eligible_visits"] = int(len(v)), int(v["primary_eligible"].sum())
    return out


def _precondition(cfg: Config, name: str, results: dict) -> tuple[str, str] | None:
    """Return (state, reason) when a real-data step must not run; None to run it."""
    failed = [n for n, r in results.items() if r["state"] == FAILED]
    if failed and not (name == "report" and not cfg.is_synthetic):
        return BLOCKED_MISSING_INPUT, f"upstream step failed: {', '.join(failed)}"
    if cfg.is_synthetic or name not in EVIDENCE_DEPENDENT_STEPS:
        return None
    n = evidence_counts(cfg)
    if n["verified_container_vessels"] == 0:
        return SKIPPED_INSUFFICIENT_EVIDENCE, ("verified real-data cohort is empty: 0 vessels passed the evidence "
                                               "rule (no independent registry evidence recorded)")
    if n["primary_eligible_visits"] == 0:
        return SKIPPED_INSUFFICIENT_EVIDENCE, (f"{n['verified_container_vessels']} verified vessel(s) but 0 "
                                               "primary-eligible visits")
    if name == "features":
        if not cfg.path("weather").exists():
            return BLOCKED_MISSING_INPUT, f"weather input not found: {cfg['paths']['weather']}"
        return None
    if name in ("train", "evaluate"):
        upstream = results.get("features" if name == "train" else "train", {"state": BLOCKED_MISSING_INPUT})
        if upstream["state"] != COMPLETED:
            return upstream["state"], f"upstream step not completed ({upstream['state']}): {upstream.get('reason', '')}"
    gate = real_modeling_gate(cfg)
    if not gate["open"]:                       # train / evaluate / simulate need validated events too
        return SKIPPED_INSUFFICIENT_EVIDENCE, "validated-cohort gate closed: " + "; ".join(gate["reasons"])
    return None


def write_run_feasibility_report(cfg: Config, results: dict) -> Path:
    """Real-data run report: what ran, what was skipped or blocked and why. Contains no findings."""
    n = evidence_counts(cfg)
    lines = [f"# Real-data run report — {cfg.data_label}", "",
             "Generated by `portpulse run all`. It records what the pipeline did; it contains **no empirical "
             "findings** about the port. Synthetic demo results are unaffected.", "",
             f"* Geofences: `{cfg['paths']['geofences']}`; entry definition: "
             f"`{cfg['events'].get('entry_definition', 'any_boundary')}`",
             f"* Evidence-verified container vessels: **{n['verified_container_vessels']}**",
             f"* Reconstructed visits (all vessels, unverified included): {n['visits']}; "
             f"primary-eligible: **{n['primary_eligible_visits']}**", "",
             "| Step | State | Reason |", "|---|---|---|"]
    lines += [f"| {k} | {v['state']} | {v.get('reason', '')} |" for k, v in results.items()]
    skipped = [k for k, v in results.items() if v["state"] != COMPLETED]
    lines += ["", "## Why steps were not run" if skipped else "## All steps completed", ""]
    if any(results.get(k, {}).get("state") == SKIPPED_INSUFFICIENT_EVIDENCE for k in EVIDENCE_DEPENDENT_STEPS):
        lines += ["Feature engineering, model training, evaluation and simulation need independently verified "
                  "container vessels with validated events. Running them on unverified AIS candidates would "
                  "produce numbers that look like research findings but are not, so they were skipped and no "
                  "tables were written for them. See `docs/vessel_lookup_procedure.md` and "
                  "`docs/human_review_protocol.md` for what unlocks them.", ""]
    if any(v["state"] == BLOCKED_MISSING_INPUT for v in results.values()):
        lines += ["A `blocked_missing_input` step had the evidence it needs but not a required input file.", ""]
    if any(v["state"] == FAILED for v in results.values()):
        lines += ["A `failed` step raised an error; its reason is the error message. Later steps were blocked.", ""]
    path = cfg.path("reports") / "run_feasibility_report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def run_all(cfg: Config) -> dict:
    """Run every step in order and record one execution state per step.

    Synthetic mode: every step must complete (any failure raises, as before).
    Real mode: evidence-dependent steps are skipped while no validated cohort exists, blocked
    when an input file is missing, and the report step always writes run_feasibility_report.md.
    Raises PipelineFailed after recording the status if any step failed.
    """
    results: dict[str, dict] = {}
    for name in STEPS:
        if name == "generate" and not cfg.is_synthetic:
            continue                                   # synthetic-only step; not part of a real run
        log.info("=== %s ===", name)
        pre = _precondition(cfg, name, results)
        if pre is not None:
            results[name] = {"state": pre[0], "reason": pre[1]}
            log.warning("%s: %s — %s", name, *pre)
            continue
        if name == "report" and not cfg.is_synthetic:
            results[name] = {"state": COMPLETED, "reason": ""}
            write_json(cfg, "run_status.json", results)
            write_run_feasibility_report(cfg, results)
            continue
        try:
            out = STEPS[name](cfg)
            results[name] = out if isinstance(out, dict) else {"state": COMPLETED, "reason": ""}
        except Exception as exc:                       # recorded, then re-raised as PipelineFailed
            log.exception("step %s failed", name)
            results[name] = {"state": FAILED, "reason": f"{type(exc).__name__}: {exc}"}
    write_json(cfg, "run_status.json", results)
    if not cfg.is_synthetic:
        write_run_feasibility_report(cfg, results)
    failed = [k for k, v in results.items() if v["state"] == FAILED]
    if failed:
        raise PipelineFailed(f"failed steps: {failed}; see run_status.json")
    return results
