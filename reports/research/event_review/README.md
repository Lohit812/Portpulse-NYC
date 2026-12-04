# Structured human event review — 20 visits (reserved window 2024-06-11..13)

**Status: not reviewed.** Every human column in `event_review_packet.csv` is blank. No labels were generated.

* `event_review_packet.csv` (37 columns; rebuilt blank in round 7 with the reference fields): 120 rows, one per visit and item. The items are `harbor_entry`, `entry_is_seaward`,
  `ais_coverage`, `anchorage`, `terminal_assignment` and `terminal_arrival`. The context columns hold the frozen
  detector's output (geofence v0.4.0-enc, entry definition `seaward_entry_line`). Its uncertainty
  interval is in `detected_earliest_utc` .. `detected_latest_utc`.
* `index.html` is an offline form. It shows each visit's zoomed detail figure (entry crossing, terminal arrival,
  speed and AIS gaps) and has one input row per item. **Export CSV** downloads the packet with your entries;
  nothing is uploaded.
* Visits are ordered by priority. No vessel is independently verified, so visits of vessels that the public
  pre-screen marks as likely container ships come first, and the one likely non-container vessel
  (NOWOWIEJSKI) comes last. Event review does not depend on vessel type.

Fields per row: `decision` (accepted / rejected / not_observable / not_applicable),
`corrected_estimated_utc` with `corrected_earliest_utc` / `corrected_latest_utc`, `uncertainty_minutes`,
`terminal_identity`, `evidence_type`, `evidence_source`, `reference_retrieved_date`,
`disagreement_reason` (required when rejected), `reviewer_name`, `reviewer_affiliation`, `review_date`, `notes`.

**Independent operational records (round 7 rules).** A record can confirm an event only if all of these hold:
1. The reviewer states it is the **same event** (`same_event_confirmed = yes`) and gives `reference_record_id`,
   `reference_vessel_imo`, `reference_retrieved_date` and `reference_uncertainty_minutes` (the record's own time
   resolution). For terminal events, `reference_terminal_id` is also required.
2. Its `reference_event_type` matches the detector's definition. Entry needs `entry_line_crossing_record` (a crossing
   of the 33 CFR 80.165 line). Arrival needs `all_fast`, `first_line_ashore` or `berthed_record`. Pilot boarding,
   pilot disembarkation, sea-buoy passage, anchorage arrival, ETAs, schedules, notices of arrival and gate events are
   **different events**.
3. It names the same vessel (IMO) and, for terminal events, the same terminal.
4. `reference_event_utc` lies inside the detected plausible interval, widened by **±30 min** plus the record's
   resolution. 30 min is the detector's own limit for an accepted event interval and the AIS gap threshold.

If any of these fails, the result is `independent_record_disagreement` (time) or `independent_record_incompatible_definition`,
`_not_same_event`, `_vessel_mismatch` or `_terminal_mismatch`. These are **unresolved**: the visit is excluded, and the
reviewer's `decision` cannot override that. The reference time and its difference from the detection are kept. Valid rows
from different reviewers that disagree (decision, reference times more than 30 min apart, terminal) give `review_conflict`,
as do duplicate rows from one reviewer. The detector's own outputs replace any detection context copied into a label file.
A visit is `independent_record_confirmed` only when agreeing records cover **both** entry and arrival.

**Two kinds of evidence, never mixed:**
* `manual_ais_track_review` means a person judged the detector from the same AIS track. It is counted as
  **agreement** and never as accuracy.
* `independent_operational_record` means a record not derived from AIS gives the event time (for example a
  terminal berth log or a pilot boarding record). Only these rows produce timestamp errors.

Check a filled file: `uv run portpulse event-review-check --labels <file>`. It is read-only and exits with
status 1 if a row has a problem. An automated reviewer name is refused.
Rebuild: `uv run python scripts/build_event_review_packet.py`. It refuses to overwrite a packet with entries.

The older per-visit template `pilot_r4/review/human_review_labels.csv` is kept unchanged and is still blank.
This packet supersedes it for new reviews; it covers the same 20 visits.
