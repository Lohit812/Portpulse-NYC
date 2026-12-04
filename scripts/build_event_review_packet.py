"""20-visit structured human event-review packet (reserved window 2024-06-11..13).

    uv run python scripts/build_event_review_packet.py

Writes reports/research/event_review/:
  event_review_packet.csv   one row per (visit, item); context filled, every human column blank
  index.html                offline review form: figures + one input row per item; "Export CSV"
                            downloads the packet with the reviewer's entries (nothing is uploaded)
  README.md                 how to review and how results are counted

The 20 visits are the reserved human-review sample (fixed in docs/human_review_protocol.md),
re-detected by the frozen detector and geofence v0.4.0-enc. Ordered by review priority:
no vessel is independently verified, so visits of vessels the public pre-screen marks as likely
container ships come first. The packet is never overwritten once it exists, so filled entries
cannot be lost; use --force only for a fresh, unfilled packet.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import pandas as pd

from portpulse.config import load_config
from portpulse.events.detector import detect_events
from portpulse.ingestion.adapters import get_adapter
from portpulse.pipeline import load_geofences
from portpulse.quality.checks import run_quality_checks
from portpulse.reporting.event_review import (
    COLUMNS,
    DECISIONS,
    DISAGREEMENT_REASONS,
    EVIDENCE_TYPES,
    HUMAN_COLUMNS,
    INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES,
    INDEPENDENT_ITEMS,
    KNOWN_INCOMPATIBLE_EVENT_TYPES,
    REFERENCE_EVENT_TYPES,
    build_rows,
    with_all_columns,
)
from portpulse.vessels.cohort import build_real_cohort

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/research/event_review"
SAMPLE = ROOT / "reports/research/pilot_r4/review/human_review_labels.csv"
PRESCREEN = ROOT / "reports/research/vessel_verification/prescreen_public_sources_2026-11-12.csv"
PACKET = ROOT / "reports/research/vessel_verification/lookup_packet.csv"
PRIORITY = {"likely_container_pending_registry": 0, "identity_history_needed": 1, "": 2, "likely_not_container": 4}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="rebuild even if a packet exists (refused if it has entries)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "event_review_packet.csv"
    if target.exists():
        existing = with_all_columns(pd.read_csv(target, dtype=str).fillna(""))
        if (existing[HUMAN_COLUMNS] != "").any().any():
            raise SystemExit(f"{target} contains reviewer entries; refusing to overwrite")
        if not args.force:
            raise SystemExit(f"{target} exists; use --force to rebuild an unfilled packet")

    cfg = load_config("configs/research.yaml")
    sample = pd.read_csv(SAMPLE, dtype=str).fillna("")
    ais = get_adapter(cfg["ingestion"]["adapter"]).load(cfg.path("raw_ais"))
    cohort = build_real_cohort(cfg, run_quality_checks(ais, cfg["quality"]))
    events, visits, trace = detect_events(cohort.resolved, load_geofences(cfg), cfg["events"])
    pre = pd.read_csv(PRESCREEN).set_index("mmsi_observed")["prescreen_outcome"]
    pk = pd.read_csv(PACKET).set_index("mmsi")

    order = []
    for _, s in sample.iterrows():
        mmsi = int(s["vessel_identifier"].removeprefix("MMSI"))
        p = pre.get(mmsi, "")
        tier = pk["tier"].get(mmsi, "C")
        order.append((PRIORITY.get(p, 2), 0 if tier == "A" else 1, s["visit_id"], p, mmsi))
    order.sort()
    rows = []
    for rank, (_, _tier, vid, p, _mmsi) in enumerate(order, start=1):
        v = visits[visits["visit_id"] == vid]
        if v.empty:
            raise SystemExit(f"reserved visit {vid} not re-detected by the frozen detector")
        v = v.iloc[0]
        s = sample[sample["visit_id"] == vid].iloc[0]
        ctx = {"priority_rank": rank, "visit_id": vid, "vessel_identifier": v["vessel_identifier"],
               "ais_declared_name": s["ais_declared_name"], "vessel_status": v["classification_status"],
               "vessel_prescreen": p or "not_prescreened",
               "figure": f"../pilot_r4/review/detail/{vid}_detail.png"}
        rows += build_rows(v, events, trace, cfg["quality"]["gap_minutes"], ctx)
    packet = pd.DataFrame(rows)[COLUMNS]
    packet.to_csv(target, index=False)
    write_form(packet)
    print(f"{packet['visit_id'].nunique()} visits, {len(packet)} review rows -> {target}")


def ref_types(item: str) -> tuple[str, ...]:
    return (*REFERENCE_EVENT_TYPES.get(item, ()), *KNOWN_INCOMPATIBLE_EVENT_TYPES)


def write_form(packet: pd.DataFrame) -> None:
    data = json.dumps(packet.fillna("").astype(str).to_dict("records"))
    opts = lambda vals: "".join(f"<option>{v}</option>" for v in ("", *vals))  # noqa: E731
    sections = []
    for vid, g in packet.groupby("visit_id", sort=False):
        r0 = g.iloc[0]
        trs = []
        for idx, r in g.iterrows():
            timed = r["item"] in ("harbor_entry", "terminal_arrival")
            trs.append(
                f"<tr data-i='{idx}'><td><b>{r['item']}</b><br><small>{html.escape(r['detected_value'])}"
                f"<br>{html.escape(str(r['detected_estimated_utc']))} [{html.escape(str(r['detected_earliest_utc']))}"
                f" – {html.escape(str(r['detected_latest_utc']))}]<br>{html.escape(r['detected_detail'])}</small></td>"
                f"<td><select data-f='decision'>{opts(DECISIONS)}</select></td>"
                f"<td><select data-f='disagreement_reason'>{opts(DISAGREEMENT_REASONS)}</select></td>"
                + ("<td><input data-f='corrected_estimated_utc' placeholder='YYYY-MM-DDTHH:MM:SSZ'>"
                   "<input data-f='corrected_earliest_utc' placeholder='earliest'>"
                   "<input data-f='corrected_latest_utc' placeholder='latest'></td>" if timed else "<td>—</td>")
                + "<td><input data-f='uncertainty_minutes' size=5></td>"
                + ("<td><input data-f='terminal_identity'></td>" if r["item"] == "terminal_assignment" else "<td>—</td>")
                + f"<td><select data-f='evidence_type'>{opts(EVIDENCE_TYPES)}</select>"
                  "<input data-f='evidence_source' placeholder='figure/trace reviewed, or record source'>"
                + (("<details><summary>independent record</summary>"
                    "<input data-f='reference_record_id' placeholder='record id'>"
                    f"<select data-f='reference_event_type'>{opts(ref_types(r['item']))}</select>"
                    + ("<input data-f='reference_event_utc' placeholder='record time UTC YYYY-MM-DDTHH:MM:SSZ'>"
                       if timed else "")
                    + "<input data-f='reference_uncertainty_minutes' placeholder='record resolution, min (>=0)'>"
                    "<input data-f='reference_vessel_imo' placeholder='IMO named in the record'>"
                    + ("<input data-f='reference_terminal_id' placeholder='terminal id in the record'>"
                       if r["item"] != "harbor_entry" else "")
                    + f"<select data-f='same_event_confirmed'>{opts(('yes', 'no'))}</select> same event?"
                    "<input data-f='reference_retrieved_date' placeholder='record retrieved YYYY-MM-DD'>"
                    "</details>") if r["item"] in INDEPENDENT_ITEMS else "")
                + "</td><td><input data-f='notes'></td></tr>")
        sections.append(
            f"<section><h2>#{r0['priority_rank']} {vid} — {html.escape(r0['vessel_identifier'])} "
            f"{html.escape(r0['ais_declared_name'])}</h2><p>vessel status: <b>{r0['vessel_status']}</b> · "
            f"public pre-screen: {r0['vessel_prescreen']} (a hint, not evidence)</p>"
            f"<a href='{r0['figure']}'><img src='{r0['figure']}' width='1000'></a>"
            "<table><tr><th>item / detected</th><th>decision</th><th>reason if rejected</th>"
            "<th>corrected time (UTC)</th><th>± min</th><th>terminal</th><th>evidence</th><th>notes</th></tr>"
            + "".join(trs) + "</table></section>")
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>PortPulse event review — 20 visits</title>
<style>body{{font:13px system-ui;margin:1.5em;max-width:1200px}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:3px;vertical-align:top}}input{{width:95%;margin:1px 0}}section{{margin:2em 0}}
.warn{{color:#8b0000}}#bar{{position:sticky;top:0;background:#fff;padding:.5em 0;border-bottom:1px solid #ccc}}</style></head><body>
<h1>Human event review — reserved sample (2024-06-11..13), geofence v0.4.0-enc</h1>
<p class="warn">REAL AIS; no vessel is independently verified. Nothing is saved or sent anywhere: press
<b>Export CSV</b> and save the file as <code>reports/research/event_review/event_review_labels_&lt;your-initials&gt;.csv</code>.
Then run <code>uv run portpulse event-review-check --labels &lt;file&gt;</code>. Rules: docs/human_review_protocol.md.</p>
<p><b>evidence_type</b>: <code>manual_ais_track_review</code> when you judged from the figure/trace (gives agreement,
not accuracy); <code>independent_operational_record</code> only when you cite a record not derived from AIS
(berth log, port movement record), fill the "independent record" fields, and say whether it is the
<i>same event</i>. A record confirms the detection only if its event type matches the detector's definition
(entry: crossing record of the COLREGS line; arrival: all fast / first line ashore / berthed), it names the
same vessel and terminal, and its time lies within the detected interval ± {INDEPENDENT_AGREEMENT_TOLERANCE_MINUTES:.0f} min
(plus the record's own resolution). Otherwise it is reported as an unresolved disagreement; your decision does
not override that. Pilot boarding, ETAs and schedules are different events.</p>
<div id="bar">Reviewer name <input id="rn" style="width:14em"> affiliation <input id="ra" style="width:12em">
review date <input id="rd" placeholder="YYYY-MM-DD" style="width:8em"> <button onclick="exportCsv()">Export CSV</button></div>
{''.join(sections)}
<script>
const ROWS = {data};
const COLS = {json.dumps(COLUMNS)};
function q(v) {{ v = (v ?? '').toString(); return /[",\\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }}
function exportCsv() {{
  const name = document.getElementById('rn').value.trim(), date = document.getElementById('rd').value.trim();
  if (!name || !date) {{ alert('Enter your name and the review date first.'); return; }}
  const rows = ROWS.map(r => Object.assign({{}}, r));
  document.querySelectorAll('tr[data-i]').forEach(tr => {{
    const r = rows[+tr.dataset.i]; let any = false;
    tr.querySelectorAll('[data-f]').forEach(el => {{ r[el.dataset.f] = el.value.trim(); if (el.value.trim()) any = true; }});
    if (any) {{ r.reviewer_name = name; r.reviewer_affiliation = document.getElementById('ra').value.trim(); r.review_date = date; }}
  }});
  const csv = [COLS.join(',')].concat(rows.map(r => COLS.map(c => q(r[c])).join(','))).join('\\n') + '\\n';
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], {{type: 'text/csv'}}));
  a.download = 'event_review_labels.csv'; a.click();
}}
</script></body></html>"""
    (OUT / "index.html").write_text(page)


if __name__ == "__main__":
    main()
