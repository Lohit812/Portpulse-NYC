# Human review protocol — 20 real vessel visits

> **Current form (round 6):** review in `reports/research/event_review/` (`index.html` offline form →
> exported CSV `event_review_labels_<initials>.csv`, checked with `portpulse event-review-check`). It covers
> the same 20 visits item by item (entry, seaward classification, AIS coverage, anchorage, terminal
> assignment, terminal arrival) with accepted/rejected, corrected time and uncertainty, terminal identity,
> evidence type and source, disagreement reason, reviewer and date. `manual_ais_track_review` rows are
> agreement only; `independent_operational_record` rows are the only basis for timestamp errors. Filled
> files feed `scripts/build_validated_visit_dataset.py`. The per-visit template described below is kept
> unchanged for reference.

**Purpose.** To obtain human judgements of the events the detector reconstructed from real AIS,
and, where obtainable, independent reference times.

**What this produces.** Two separate results, never merged:
1. **Review agreement.** A named person, looking at the same AIS as the detector, judges each
   event. This shows whether the detector does what a careful human would do with the same data.
   It is *not* accuracy.
2. **Reference accuracy.** Detected times compared with an *independent operational record*: a
   terminal gate or berth log, a pilot record, a port-authority record, an operator schedule
   with actual times, or a vessel log. The pipeline computes this only from rows that cite such
   a record (`portpulse.reporting.human_review.reference_accuracy`).

The earlier AI-assisted first pass (`reports/research/pilot/review/review_labels_first_pass_ai.csv`)
is kept as it is. It is not human, not independent, and not an input to either result. Reviewers
should **not** read it before finishing their own labels.

## Sample

The 20 visits drawn in the first pilot (`reports/research/pilot/review/review_queue.csv`) are
**reserved for validation**: 11–13 June 2024, stratified by terminal, elapsed-time band and data
quality. No geofence or detector parameter may be changed using these trajectories or this
window. The re-runs in `reports/research/pilot_r2/review/` (geofence v0.3.0) and
`reports/research/pilot_r4/review/` (geofence v0.4.0, **current**) use the same 20 visit IDs.
Reviewers fill **`pilot_r4/review/human_review_labels.csv`**; the r2 file is kept unchanged.

## Files

| File | Who writes it | Content |
|---|---|---|
| `pilot_r4/review/human_review_labels.csv` | Pipeline creates it **once**, prefilling the context columns; never overwritten | One row per visit and reviewer |
| `pilot_r4/review/figures/<visit_id>.png` | Pipeline | Track over geofences, speed timeline, event bands, AIS gaps |
| `pilot_r4/review/human_review_problems.csv` | Pipeline, every run | Validation problems in filled rows |
| `pilot_r4/review/detail/index.html` | `scripts/build_review_detail_pack.py` (read-only page; records nothing) | All 20 visits: context columns, overview link, zoomed detail figure |
| `pilot_r4/review/detail/<visit_id>_detail.png` | same script | Zoom on the entry crossing (the vessel's points from outside the harbour, the documented seaward line in green, event estimate and bounds as diamonds), zoom on the terminal arrival (v0.4.0 berth zones with charted ENC berth numbers), and the speed timeline with the visit shaded |
| `pilot_r4/review/detail/consistency_check.csv` | same script | Confirms each visit is re-detected by the frozen detector with identical entry and arrival times (20/20 on 2026-11-12) |

Validate a filled file at any time (read-only; exit status 1 if any row has a problem):
`uv run portpulse review-check --labels reports/research/pilot_r4/review/human_review_labels.csv`.
The same pack exists for the final-evaluation sample in `final_eval_2024-10/pilot/review/` (see
`docs/final_evaluation_protocol.md`).

Context columns (`visit_id` … `detected_exclusion_reason`) are read-only. Every other column is
filled by the reviewer. Add one extra row per visit for each additional reviewer.

## Procedure for each visit

1. **Open the figure and the trace.** If needed, load `data/processed/research/ais_states.parquet`
   and filter on `visit_id`. Note any AIS gaps (red bands).
2. **Harbour entry.** The research definition is the first inbound crossing of the COLREGS line,
   33 CFR 80.165 (`entry_definition: seaward_entry_line`).
   - `entry_judgement`:
     - `correct`: the vessel did cross the line inbound, and the detected time is inside the
       interval you would give.
     - `incorrect`: there was no such crossing, or the time is outside your interval.
     - `not_observable`: a gap hides it.
     - `not_applicable`: the vessel was already inside when the data start.
   - If `incorrect` and you can place the crossing, give `entry_corrected_utc` **and** its
     `entry_corrected_earliest_utc` / `entry_corrected_latest_utc`. These are the last
     observation before the crossing and the first after it. A corrected time without bounds is rejected.
3. **Terminal arrival.** The research definition is the start of a sustained stationary stay at
   a container-terminal berth. A stop at a non-container berth, or in an anchorage, is not a
   terminal arrival. Judge it the same way as the entry, with the same bound rules.
4. **Terminal identity.**
   - `terminal_judgement`:
     - `correct` or `incorrect` **only** with documentary evidence of which facility the vessel
       was at: a NOAA ENC berth feature, a USACE dock record, a terminal's published berth list,
       an operator schedule or a port-authority record.
     - Record `terminal_observed_name`, `berth_identifier`, `terminal_evidence_type` (from the
       controlled list) and `terminal_evidence_reference` (a URL, DOI, or `doc:` identifier).
     - Otherwise use `undeterminable`.
5. **Independent reference** (optional, rarely available).
   - If you hold an operational record giving the actual entry or all-fast time, set
     `reference_type` (terminal_record, pilot_record, port_authority_record, operator_schedule
     or vessel_log).
   - Also give `reference_entry_utc` / `reference_arrival_utc`, `reference_source`, and
     `reference_retrieved_date`.
   - If you only looked at the track, use `visual_track_only`. If none applies, use `none`.
6. **Uncertainty.** Set `overall_confidence` (high, medium or low) and describe anything unclear
   in `uncertainty_notes`: gaps, berth shifts, a stop of unclear purpose, terminal identity.
7. Record `reviewer_name` (a person), `reviewer_affiliation`, `review_date` and `review_minutes`.

## Double review

At least 6 of the 20 visits (one per terminal and per elapsed-time band) get a second
independent reviewer. That reviewer must not see the first reviewer's row. Disagreements are
discussed afterwards, and the outcome is written as a *new* row with
`notes: adjudicated`. Original rows are never edited.

## What the software checks (`validate_labels`)

- Reviewer is a named person. Blank, AI, script, bot or "test" reviewers are refused.
- `review_date` is a real date.
- Judgements come from the controlled vocabularies.
- Corrected times are ISO 8601, have earliest/latest bounds, and lie inside them.
- A terminal judgement has evidence of a controlled type and a resolvable reference.
- An independent reference has a source and a retrieval date.
- Rows that fail any check are excluded from both results and listed in `human_review_problems.csv`.

## Reporting

- Agreement counts per question, with binomial confidence intervals, overall and by terminal and
  data-quality stratum; inter-reviewer agreement on the double-reviewed subset.
- Reference accuracy is reported only if at least one independent reference exists; otherwise
  state that it was not computed and why.
- Report every unresolved case.

Software cannot tell whether a person actually looked: the protocol makes each label attributable
and checkable, not automatically true.
