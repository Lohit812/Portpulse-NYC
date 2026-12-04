"""Reproducible manual-review workflow for reconstructed visits.

``build_review_pack`` draws a stratified sample, renders one figure per visit (track
over geofences, speed timeline, event markers with uncertainty intervals, AIS gaps)
and writes a review queue. Reviewers record judgements in ``review_labels.csv``; that
file is created once as an empty template and never overwritten, and automated
detections are never edited.
"""

from __future__ import annotations

import logging

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from portpulse.config import Config
from portpulse.geography.geofences import GeofenceSet

log = logging.getLogger(__name__)

EVENT_COLOURS = {"harbor_entry": "#1b9e77", "anchorage_start": "#7570b3", "anchorage_end": "#7570b3",
                 "terminal_arrival": "#d95f02", "berth_departure": "#a6761d", "harbor_exit": "#666666"}
LABEL_COLUMNS = ["visit_id", "reviewer", "review_date", "entry_correct", "terminal_arrival_correct",
                 "terminal_correct", "anchorage_episodes_correct", "corrected_entry_utc",
                 "corrected_terminal_arrival_utc", "reference_source", "notes"]


def stratified_sample(visits: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """Sample visits across terminal, elapsed-time tercile, vessel status, quality and period."""
    v = visits.copy()
    elapsed = v["pre_terminal_elapsed_hours"] if "pre_terminal_elapsed_hours" in v else pd.Series(np.nan, index=v.index)
    v["elapsed_band"] = "none"
    ok = elapsed.notna()
    if ok.sum() >= 3:
        v.loc[ok, "elapsed_band"] = pd.qcut(elapsed[ok], 3, labels=["short", "mid", "long"], duplicates="drop").astype(str)
    v["period"] = v["first_inside_utc"].dt.strftime("%Y-%m")
    v["stratum"] = (v["terminal_id"].replace("", "no_terminal") + "/" + v["elapsed_band"] + "/"
                    + v["data_quality_category"])
    rng = np.random.default_rng(seed)
    groups = [g.sample(frac=1.0, random_state=int(rng.integers(1 << 31))) for _, g in v.groupby("stratum")]
    picked, depth = [], 0
    while len(picked) < min(n, len(v)):          # round-robin so every stratum is represented first
        took = False
        for g in groups:
            if depth < len(g) and len(picked) < n:
                picked.append(g.iloc[depth])
                took = True
        if not took:
            break
        depth += 1
    return pd.DataFrame(picked).reset_index(drop=True)


def plot_visit(visit: pd.Series, trace: pd.DataFrame, events: pd.DataFrame, geo: GeofenceSet,
               label: str, gap_minutes: float, extent: tuple[float, float, float, float] | None = None):
    """Figure for one visit: map (left) and speed timeline (right)."""
    tr = trace[trace["visit_id"] == visit["visit_id"]].sort_values("timestamp_utc")
    ev = events[events["visit_id"] == visit["visit_id"]]
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1, 1.25]})
    for z in geo.zones:
        parts = list(getattr(z.geometry, "geoms", [z.geometry]))
        for part in parts[1:]:
            ax.plot(*part.exterior.xy, color="#d95f02", linewidth=1)
        x, y = parts[0].exterior.xy
        style = {"harbor": ("#888888", "--"), "anchorage": ("#7570b3", "-"),
                 "terminal_approach": ("#e6ab02", ":"), "terminal_berth": ("#d95f02", "-"),
                 "exclusion": ("red", "--")}[z.zone_type]
        ax.plot(x, y, color=style[0], linestyle=style[1], linewidth=1)
    ax.plot(tr["longitude"], tr["latitude"], color="#1f78b4", linewidth=0.8, marker=".", markersize=2)
    gaps = tr[tr["gap_minutes_before"] > gap_minutes]
    ax.scatter(gaps["longitude"], gaps["latitude"], s=40, facecolors="none", edgecolors="red", label="first point after gap")
    w, e, so, no = extent or (-74.22, -73.93, 40.47, 40.72)
    ax.set_xlim(w, e)
    ax.set_ylim(so, no)
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title(f"{visit['vessel_identifier']}  visit {visit['visit_id']}", fontsize=9)
    ax2.plot(tr["timestamp_utc"], tr["speed_knots"], color="#1f78b4", linewidth=0.8)
    for g in gaps.itertuples():
        ax2.axvspan(g.timestamp_utc - pd.Timedelta(minutes=g.gap_minutes_before), g.timestamp_utc,
                    color="red", alpha=0.15)
    for e in ev.itertuples():
        c = EVENT_COLOURS[e.event_type]
        ax2.axvspan(e.earliest_plausible_timestamp_utc, e.latest_plausible_timestamp_utc, color=c, alpha=0.3)
        ax2.axvline(e.estimated_timestamp_utc, color=c, linewidth=1.2)
        ax2.text(e.estimated_timestamp_utc, ax2.get_ylim()[1] * 0.98, f" {e.event_type}\n {e.confidence_category}",
                 rotation=90, va="top", fontsize=6, color=c)
    ax2.set_ylabel("speed (knots)")
    ax2.set_title(f"terminal={visit['terminal_id'] or '-'}  elapsed={visit['pre_terminal_elapsed_hours']:.2f} h  "
                  f"quality={visit['data_quality_category']}  (red = AIS gap, bands = event uncertainty)", fontsize=8)
    ax2.tick_params(axis="x", labelsize=7, rotation=20)
    fig.suptitle(label, fontsize=9, color="darkred")
    fig.tight_layout()
    return fig


def build_review_pack(cfg: Config, visits: pd.DataFrame, out_dir=None, population: pd.DataFrame | None = None,
                      label: str | None = None, extent: tuple[float, float, float, float] | None = None,
                      sample_size: int | None = None, fixed_visit_ids: list[str] | None = None) -> pd.DataFrame:
    """Write the review queue, figures and (once) the empty label template.

    By default the sample is drawn from the primary cohort. ``population`` overrides that
    (used by the real-data pilot to review explicitly UNVERIFIED candidates); ``label`` is
    printed on every figure.
    """
    out_dir = out_dir or cfg.path("reports") / "review"
    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    events = pd.read_parquet(cfg.out("processed", "events.parquet"))
    trace = pd.read_parquet(cfg.out("processed", "ais_states.parquet"))
    geo = GeofenceSet.load(cfg.path("geofences"))
    cohort = population if population is not None else visits[
        visits["classification_status"].isin(cfg["cohort"]["primary_statuses"])]
    if fixed_visit_ids is not None:
        # Re-use a previously drawn sample (e.g. the visits reserved for validation), in order.
        stratified = stratified_sample(visits, len(visits), cfg["seed"]).set_index("visit_id")
        keep = [v for v in fixed_visit_ids if v in stratified.index]
        sample = stratified.loc[keep].reset_index()
    else:
        sample = stratified_sample(cohort, sample_size or cfg["validation"]["review_sample_size"], cfg["seed"]) \
            if len(cohort) else cohort.assign(stratum=[], period=[])
    for _, v in sample.iterrows():
        fig = plot_visit(v, trace, events, geo, label or cfg.data_label, cfg["quality"]["gap_minutes"], extent)
        fig.savefig(out_dir / "figures" / f"{v['visit_id']}.png", dpi=110)
        plt.close(fig)
    cols = ["visit_id", "vessel_identifier", "stratum", "period", "terminal_id", "entry_utc",
            "terminal_arrival_utc", "pre_terminal_elapsed_hours", "entry_confidence",
            "terminal_arrival_confidence", "data_quality_category", "exclusion_reason"]
    sample[cols].to_csv(out_dir / "review_queue.csv", index=False)
    labels = out_dir / "review_labels.csv"
    if not labels.exists():
        pd.DataFrame(columns=LABEL_COLUMNS).to_csv(labels, index=False)
    log.info("review pack: %d visits in %s", len(sample), out_dir.relative_to(cfg.root))
    return sample
