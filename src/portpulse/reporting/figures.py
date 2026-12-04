"""Static report figures and the auto-generated results summary. Every figure carries the data label."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from portpulse.config import Config


def _read(cfg: Config, name: str) -> pd.DataFrame:
    return pd.read_csv(cfg.path("reports") / "tables" / f"{name}.csv")


def _save(cfg: Config, fig, name: str) -> None:
    fig.text(0.995, 0.005, cfg.data_label, ha="right", va="bottom", fontsize=8, color="darkred")
    out = cfg.path("reports") / "figures"
    out.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(out / f"{name}.png", dpi=130)
    plt.close(fig)


def make_figures(cfg: Config) -> list[str]:
    made = []
    mt = pd.read_parquet(cfg.out("processed", "modeling_table.parquet"))
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
    ax[0].hist(mt["pre_terminal_elapsed_hours"], bins=40, color="#1f78b4")
    ax[0].set_xlabel("pre-terminal elapsed time (hours)")
    ax[0].set_ylabel("eligible visits")
    ax[0].set_title("Target distribution")
    for term, g in mt.groupby("terminal_id"):
        x = np.sort(g["pre_terminal_elapsed_hours"])
        ax[1].plot(x, np.arange(1, len(x) + 1) / len(x), label=f"{term} (n={len(g)})")
    ax[1].set_xscale("log")
    ax[1].set_xlabel("hours (log scale)")
    ax[1].set_ylabel("cumulative share")
    ax[1].set_title("By terminal of eventual berth")
    ax[1].legend(fontsize=7)
    _save(cfg, fig, "target_distribution")
    made.append("target_distribution")

    val = cfg.out("processed", "event_validation_matches.parquet")
    if val.exists():
        m = pd.read_parquet(val)
        tp = m[m["outcome"] == "TP"]
        fig, ax = plt.subplots(figsize=(7, 3.8))
        types = sorted(tp["event_type"].unique())
        ax.boxplot([tp.loc[tp["event_type"] == t, "abs_error_minutes"] for t in types], tick_labels=types, showfliers=True)
        ax.set_yscale("symlog", linthresh=1)
        ax.set_ylabel("absolute timestamp error (minutes)")
        ax.set_title("Event timestamp error vs synthetic ground truth")
        ax.tick_params(axis="x", labelsize=7, rotation=15)
        _save(cfg, fig, "event_timestamp_error")
        made.append("event_timestamp_error")

    preds = pd.read_parquet(cfg.out("processed", "test_predictions.parquet"))
    metrics = _read(cfg, "model_metrics_test")
    boot = _read(cfg, "model_mae_bootstrap")
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for ax, (exp, g) in zip(axes, metrics.groupby("experiment", sort=False), strict=True):
        b = boot[(boot["experiment"] == exp) & (boot["cluster"] == "calendar_week") & boot["quantity"].str.startswith("MAE[")
                 & ~boot["quantity"].str.contains(" - ")]
        lo = g["mae"].to_numpy() - b["ci_low"].to_numpy()
        hi = b["ci_high"].to_numpy() - g["mae"].to_numpy()
        ax.barh(g["model"], g["mae"], xerr=[lo, hi], color="#1f78b4", capsize=3)
        ax.set_title(f"{exp}\nheld-out test MAE, 95% week-block bootstrap CI", fontsize=9)
        ax.set_xlabel("MAE (hours)")
        ax.invert_yaxis()
    _save(cfg, fig, "model_comparison_test")
    made.append("model_comparison_test")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, (exp, g) in zip(axes, preds[preds["model"] == "E_lightgbm"].groupby("experiment", sort=False), strict=True):
        g = g.sort_values("prediction_hours")
        ax.errorbar(g["pre_terminal_elapsed_hours"], g["prediction_hours"],
                    yerr=[g["prediction_hours"] - g["interval_low_log"], g["interval_high_log"] - g["prediction_hours"]],
                    fmt="o", markersize=3, elinewidth=0.5, color="#1f78b4", ecolor="#a6cee3")
        lim = max(g["pre_terminal_elapsed_hours"].max(), g["interval_high_log"].max()) * 1.05
        ax.plot([0, lim], [0, lim], color="grey", linestyle="--", linewidth=0.8)
        ax.set_xlabel("observed (hours)")
        ax.set_ylabel("predicted with conformal interval (hours)")
        ax.set_title(f"LightGBM, test period — {exp}", fontsize=9)
    _save(cfg, fig, "predicted_vs_observed_test")
    made.append("predicted_vs_observed_test")

    d = _read(cfg, "simulation_differences")
    d = d[d["metric"] == "mean_queue_wait_hours"]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    ax.errorbar(d["mean_difference"], d["scenario"], xerr=[d["mean_difference"] - d["ci_low"], d["ci_high"] - d["mean_difference"]],
                fmt="o", color="#d95f02", capsize=3)
    ax.axvline(0, color="grey", linewidth=0.8)
    ax.set_xlabel("change in simulated mean queue wait vs baseline (hours), 95% CI, paired replications")
    ax.set_title("SIMULATED scenario differences (exploratory model, not causal evidence)", fontsize=9)
    ax.tick_params(axis="y", labelsize=7)
    ax.invert_yaxis()
    _save(cfg, fig, "simulation_scenario_differences")
    made.append("simulation_scenario_differences")
    return made


def md_table(df: pd.DataFrame, digits: int = 3) -> str:
    df = df.drop(columns=[c for c in ("data_label",) if c in df.columns])
    def fmt(v) -> str:
        if isinstance(v, float | np.floating):
            return "" if np.isnan(v) else f"{v:.{digits}f}"
        return str(v)
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


SECTIONS = [
    ("AIS quality checks", "quality_summary", ["check_number", "flag", "policy", "rows_flagged", "rate"]),
    ("Cohort flow", "cohort_flow", None),
    ("Visit eligibility", "visit_eligibility_flow", None),
    ("Event validation by type (vs synthetic ground truth)", "event_validation_by_type", None),
    ("Event validation by quality status", "event_validation_by_quality", None),
    ("Target validation", "target_validation_summary", None),
    ("Feature availability audit", "feature_audit", ["feature_name", "availability_class", "rows_checked", "rows_violating", "eligible", "in_model"]),
    ("Chronological splits", "model_split_summary", None),
    ("Target summary (development periods only)", "model_target_summary", None),
    ("Held-out test metrics (hours)", "model_metrics_test", None),
    ("Bootstrap intervals for MAE and MAE differences", "model_mae_bootstrap", None),
    ("Prediction-interval coverage on the test period", "interval_coverage", None),
    ("SHAP stability (early vs late development period)", "model_shap_stability", ["experiment", "feature", "rank_early", "rank_late", "spearman_rank_correlation"]),
    ("Simulation: arrival-process check", "simulation_arrival_check", None),
    ("Simulation: service-time fit", "simulation_service_fit", None),
    ("Simulation: modelled berths", "simulation_modelled_berths", None),
    ("Simulation: scenario results", "simulation_scenarios", ["scenario", "replications", "mean_queue_wait_hours", "mean_queue_wait_hours_ci_low", "mean_queue_wait_hours_ci_high", "median_queue_wait_hours", "p90_queue_wait_hours", "mean_queue_length", "maximum_queue_length", "berth_utilization", "vessels_completed", "unfinished_vessels"]),
    ("Simulation: paired differences vs baseline", "simulation_differences", ["scenario", "metric", "mean_difference", "ci_low", "ci_high", "replications"]),
    ("Simulation: sensitivity to mean service time", "simulation_sensitivity", None),
    ("Simulation: invariants", "simulation_invariants", None),
    ("Simulation: plausibility comparison", "simulation_plausibility_check", ["quantity", "value"]),
]


def write_generated_results(cfg: Config) -> None:
    """Render every result table into one markdown file so the report never quotes stale numbers."""
    parts = [f"# Generated results — {cfg.data_label}", "",
             "Produced by `portpulse run report`. Do not edit by hand.", ""]
    if cfg.is_synthetic:
        parts += ["> **Every number below comes from fictional, generated data.** They show that the software "
                  "works; they say nothing about the Port of New York and New Jersey.", ""]
    for title, name, cols in SECTIONS:
        path = cfg.path("reports") / "tables" / f"{name}.csv"
        if not path.exists():
            parts += [f"## {title}", "", "_Not available for this run (pending)._", ""]
            continue
        df = pd.read_csv(path)
        parts += [f"## {title}", "", md_table(df[cols] if cols else df), ""]
    (cfg.path("reports") / "generated_results.md").write_text("\n".join(parts))
