"""Zoomed detail figures and a read-only index page for a HUMAN event-review sample.

    uv run python scripts/build_review_detail_pack.py \
        --config configs/research.yaml \
        --labels reports/research/pilot_r4/review/human_review_labels.csv

* Re-runs the frozen pipeline path (adapter -> quality -> build_real_cohort -> detect_events) and
  checks that every visit in the labels file is re-detected with the SAME entry and arrival
  timestamps; a mismatch is reported and no figure is drawn for that visit.
* Writes figures and index.html next to the labels file, under ``detail/``.
* Never writes to the labels file and never fills a judgement. The labels CSV stays the only
  place a reviewer records anything.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402

from portpulse.config import load_config  # noqa: E402
from portpulse.events.detector import detect_events  # noqa: E402
from portpulse.geography.enc import cells, read_layer  # noqa: E402
from portpulse.ingestion.adapters import get_adapter  # noqa: E402
from portpulse.pipeline import load_geofences  # noqa: E402
from portpulse.quality.checks import run_quality_checks  # noqa: E402
from portpulse.reporting.human_review import JUDGEMENT_COLUMNS  # noqa: E402
from portpulse.vessels.cohort import build_real_cohort  # noqa: E402

EVENT_COLOURS = {"harbor_entry": "#1b9e77", "terminal_arrival": "#d95f02", "berth_departure": "#7570b3",
                 "harbor_exit": "#666666", "anchorage_start": "#e7298a", "anchorage_end": "#e7298a"}
ENC_DIR = "data/raw/geography/enc"
ENTRY_HALF_DEG, TERMINAL_HALF_DEG = 0.035, 0.012


def _ts(v):
    t = pd.to_datetime(v, utc=True, errors="coerce") if isinstance(v, str) and v else pd.NaT
    return t


def _draw_zones(ax, geo, box, entry_edges):
    for z in geo.zones:
        if not z.geometry.intersects(box):
            continue
        style = {"harbor": ("#888888", "--"), "anchorage": ("#7570b3", "-"), "terminal_approach": ("#e6ab02", ":"),
                 "terminal_berth": ("#d95f02", "-"), "exclusion": ("red", "--")}[z.zone_type]
        for part in getattr(z.geometry, "geoms", [z.geometry]):
            ax.plot(*part.exterior.xy, color=style[0], ls=style[1], lw=1)
            if z.zone_type == "terminal_berth":
                ax.fill(*part.exterior.xy, color="#d95f02", alpha=0.10)
    harbor = next(z for z in geo.zones if z.zone_type == "harbor").geometry
    xy = list(harbor.exterior.coords)
    for i in entry_edges or []:
        (x1, y1), (x2, y2) = xy[i], xy[i + 1]
        ax.plot([x1, x2], [y1, y2], color="#1b9e77", lw=3, alpha=0.7)


def _track(ax, tr, t0, t1, gap, t_ref):
    seg = tr[(tr["timestamp_utc"] >= t0) & (tr["timestamp_utc"] <= t1)]
    sc = ax.scatter(seg["longitude"], seg["latitude"], c=(seg["timestamp_utc"] - t_ref).dt.total_seconds() / 60,
                    s=6, cmap="coolwarm", vmin=-120, vmax=120, zorder=3)
    ax.plot(seg["longitude"], seg["latitude"], color="#1f78b4", lw=0.5, zorder=2)
    g = seg[seg["gap_minutes_before"] > gap]
    ax.scatter(g["longitude"], g["latitude"], s=50, facecolors="none", edgecolors="red", zorder=4)
    return sc


def figure(row, tr, vessel_tr, ev, geo, berths, gap):
    """``tr`` = the visit's points; ``vessel_tr`` = all of the vessel's points (to show the approach
    from outside the harbour, which is not part of the visit)."""
    entry = ev[ev["event_type"] == "harbor_entry"]
    arr = ev[ev["event_type"] == "terminal_arrival"]
    fig = plt.figure(figsize=(15, 9.5))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1])
    t_first, t_last = tr["timestamp_utc"].min(), tr["timestamp_utc"].max()
    panels = [("entry", entry, ENTRY_HALF_DEG), ("terminal arrival", arr, TERMINAL_HALF_DEG)]
    for k, (title, e, half) in enumerate(panels):
        ax = fig.add_subplot(gs[0, k])
        if len(e):
            t = e["estimated_timestamp_utc"].iloc[0]
            near = tr.iloc[(tr["timestamp_utc"] - t).abs().argsort()[:1]]
            cx, cy = float(near["longitude"].iloc[0]), float(near["latitude"].iloc[0])
            t0, t1 = t - pd.Timedelta(hours=2), t + pd.Timedelta(hours=2)
        else:
            cx, cy = float(tr["longitude"].median()), float(tr["latitude"].median())
            t, t0, t1 = t_first, t_first, t_last
        box = shapely.box(cx - half, cy - half * 0.76, cx + half, cy + half * 0.76)
        _draw_zones(ax, geo, box, geo.entry_edges if title == "entry" else None)
        if title != "entry":
            for b in berths.itertuples():
                if b.geometry is not None and b.geometry.intersects(box):
                    c = b.geometry.centroid
                    ax.plot(c.x, c.y, "o", ms=3, color="#444")
                    ax.annotate(str(b.OBJNAM).strip(), (c.x, c.y), fontsize=6, xytext=(2, 2), textcoords="offset points")
        sc = _track(ax, vessel_tr, t0, t1, gap, t)
        for _, x in e.iterrows():
            for lab in ("earliest_plausible_timestamp_utc", "latest_plausible_timestamp_utc", "estimated_timestamp_utc"):
                p = vessel_tr.iloc[(vessel_tr["timestamp_utc"] - x[lab]).abs().argsort()[:1]]
                ax.plot(p["longitude"], p["latitude"], marker="D", ms=7, mfc="none", color=EVENT_COLOURS[x["event_type"]])
        ax.set_xlim(cx - half, cx + half)
        ax.set_ylim(cy - half * 0.76, cy + half * 0.76)
        ax.set_aspect(1 / 0.76)
        ax.tick_params(labelsize=7)
        detected = (f"detected {e['estimated_timestamp_utc'].iloc[0]:%Y-%m-%d %H:%M:%S} UTC "
                    f"[{e['earliest_plausible_timestamp_utc'].iloc[0]:%H:%M:%S} – {e['latest_plausible_timestamp_utc'].iloc[0]:%H:%M:%S}]"
                    if len(e) else "NOT detected")
        extra = f"  crossing={e['crossing_class'].iloc[0]}" if title == "entry" and len(e) else ""
        ax.set_title(f"{title}: {detected}{extra}", fontsize=8)
        cb = fig.colorbar(sc, ax=ax, fraction=0.035)
        cb.set_label("minutes relative to the detected event (blue = before)", fontsize=7)
    ax3 = fig.add_subplot(gs[1, :])
    span = vessel_tr[(vessel_tr["timestamp_utc"] >= t_first - pd.Timedelta(hours=1))
                     & (vessel_tr["timestamp_utc"] <= t_last + pd.Timedelta(hours=1))]
    ax3.plot(span["timestamp_utc"], span["speed_knots"], color="#1f78b4", lw=0.8, marker=".", ms=2)
    ax3.axvspan(t_first, t_last, color="#cccccc", alpha=0.15, zorder=0)
    for g in span[span["gap_minutes_before"] > gap].itertuples():
        ax3.axvspan(g.timestamp_utc - pd.Timedelta(minutes=g.gap_minutes_before), g.timestamp_utc, color="red", alpha=0.15)
    for _, x in ev.iterrows():
        c = EVENT_COLOURS[x["event_type"]]
        ax3.axvspan(x["earliest_plausible_timestamp_utc"], x["latest_plausible_timestamp_utc"], color=c, alpha=0.25)
        ax3.axvline(x["estimated_timestamp_utc"], color=c, lw=1.2)
        ax3.text(x["estimated_timestamp_utc"], ax3.get_ylim()[1] * 0.95, f" {x['event_type']}", rotation=90,
                 va="top", fontsize=7, color=c)
    ax3.set_ylabel("speed over ground (knots)")
    ax3.set_xlabel("UTC")
    ax3.grid(alpha=0.3)
    fig.suptitle(f"REAL AIS (MarineCadastre, CC0) — vessel type UNVERIFIED — {row['vessel_identifier']} "
                 f"({row['ais_declared_name']}) visit {row['visit_id']} — geofences {geo.version}.\n"
                 "Green thick line = documented seaward entry line; red circles / bands = AIS gaps; "
                 "diamonds = event estimate and plausible bounds; grey band = visit.", fontsize=8, color="darkred")
    fig.tight_layout()
    return fig


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--labels", required=True)
    args = ap.parse_args()
    cfg = load_config(args.config)
    labels_path = Path(args.labels)
    before = labels_path.read_bytes()
    labels = pd.read_csv(labels_path, dtype=str).fillna("")
    out = labels_path.parent / "detail"
    out.mkdir(exist_ok=True)

    ais = get_adapter(cfg["ingestion"]["adapter"]).load(cfg.path("raw_ais"))
    checked = run_quality_checks(ais, cfg["quality"])
    resolved = build_real_cohort(cfg, checked).resolved
    geo = load_geofences(cfg)
    events, visits, trace = detect_events(resolved, geo, cfg["events"])
    berths = pd.concat([read_layer(c, "BERTHS") for c in cells(cfg.root / ENC_DIR)], ignore_index=True)
    gap = cfg["quality"]["gap_minutes"]

    checks = []
    for _, r in labels.iterrows():
        v = visits[visits["visit_id"] == r["visit_id"]]
        status = "found"
        if v.empty:
            status = "visit_not_re_detected"
        else:
            for col, vcol in (("detected_entry_utc", "entry_utc"), ("detected_terminal_arrival_utc", "terminal_arrival_utc")):
                a, b = _ts(r[col]), v[vcol].iloc[0]
                same = (pd.isna(a) and pd.isna(b)) or (not pd.isna(a) and not pd.isna(b)
                                                       and abs((a - b).total_seconds()) < 1)
                if not same:
                    status = f"mismatch_{col}"
        fig_name = ""
        if status == "found":
            tr = trace[trace["visit_id"] == r["visit_id"]].sort_values("timestamp_utc")
            vessel_tr = trace[trace["vessel_identifier"] == r["vessel_identifier"]].sort_values("timestamp_utc")
            ev = events[events["visit_id"] == r["visit_id"]]
            f = figure(r, tr, vessel_tr, ev, geo, berths, gap)
            fig_name = f"{r['visit_id']}_detail.png"
            f.savefig(out / fig_name, dpi=120)
            plt.close(f)
        checks.append({"visit_id": r["visit_id"], "consistency_with_frozen_detector": status, "detail_figure": fig_name})
    chk = pd.DataFrame(checks)
    chk.to_csv(out / "consistency_check.csv", index=False)
    assert labels_path.read_bytes() == before, "labels file must not change"

    reviewed = labels["reviewer_name"].ne("").sum()
    rows = []
    for (_, r), (_, c) in zip(labels.iterrows(), chk.iterrows(), strict=True):
        ctx = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(r[k])}</td></tr>"
                      for k in labels.columns if k not in JUDGEMENT_COLUMNS and k != "visit_id")
        img = (f'<a href="{c["detail_figure"]}"><img src="{c["detail_figure"]}" width="900"></a>'
               if c["detail_figure"] else f"<p><b>No figure: {c['consistency_with_frozen_detector']}</b></p>")
        over = f'<a href="../{html.escape(r["figure_file"])}">overview figure</a>' if r["figure_file"] else ""
        rows.append(f'<section id="{r["visit_id"]}"><h2>{html.escape(r["visit_id"])} — '
                    f'{html.escape(r["vessel_identifier"])} {html.escape(r["ais_declared_name"])}</h2>'
                    f'<p>{over} · consistency: {c["consistency_with_frozen_detector"]}</p>'
                    f'<table>{ctx}</table>{img}</section>')
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Human event review — {labels_path.parent.parent.name}</title>
<style>body{{font:14px system-ui;margin:2em;max-width:1000px}}table{{border-collapse:collapse;font-size:12px}}
th,td{{border:1px solid #ccc;padding:2px 6px;text-align:left}}section{{margin-bottom:3em}}.warn{{color:darkred}}</style></head><body>
<h1>Human event review — {len(labels)} visits</h1>
<p class="warn">REAL AIS, vessel type UNVERIFIED. This page is read-only and records nothing.
Record judgements only in <code>{html.escape(labels_path.name)}</code>, following <code>docs/human_review_protocol.md</code>.
Then run <code>uv run portpulse review-check --labels {html.escape(str(labels_path))}</code>.</p>
<p>Rows with a reviewer name at build time: {reviewed} of {len(labels)}. Visits re-detected identically by the frozen
detector: {int((chk['consistency_with_frozen_detector'] == 'found').sum())} of {len(chk)}.</p>
<p>Judgement columns to fill (blank until you review): {', '.join(JUDGEMENT_COLUMNS)}.</p>
{''.join(rows)}</body></html>"""
    (out / "index.html").write_text(page)
    print(json.dumps(chk["consistency_with_frozen_detector"].value_counts().to_dict()), f"-> {out}")



if __name__ == "__main__":
    main()
