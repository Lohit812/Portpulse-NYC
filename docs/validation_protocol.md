# Validation protocol

## Synthetic mode (implemented)
The generator writes true event times to `data/synthetic/ground_truth/`. Reconstruction code
never reads that directory (a test scans the source to enforce it). `portpulse run validate-events`
matches detected and true events one-to-one within vessel and event type (nearest in time,
tolerance 60 min) and reports precision, recall, false positives/negatives, timestamp error
(mean, median, p90, max, quantiles), the share of true times that fall inside the plausible
interval, all by event type and by quality status, plus the list of unmatched cases.
Target error and terminal assignment are checked per visit.

What this shows: the detector recovers events from tracks **generated to fit these geofences**.
It does not show how the detector behaves on real tracks.

## Real mode (pending — requires data and people)
No ground truth exists. The pipeline therefore refuses to compute event accuracy and writes
`event_validation_status.json` with `status: pending`. What can be done:

1. **Review pack.** `validate-events` draws a stratified sample (terminal × elapsed-time
   tercile × quality category, round-robin so every stratum appears) and writes, per visit, a
   figure with the track over the geofences, the speed timeline, event markers, uncertainty
   bands and AIS gaps (`reports/review/figures/`), plus `review_queue.csv`.
2. **Labels.** Reviewers fill `reports/review/review_labels.csv` (one row per visit and
   reviewer: is the entry right, is the arrival right, is the terminal right, corrected times,
   reference used). The file is created once and never overwritten; automated detections are
   never edited.
3. **Independent references, where obtainable.** Terminal or pilot records of first line /
   all fast, port-authority vessel call lists, published berth schedules. Record the source
   per label.
4. **Reporting.** With labels: agreement rates with binomial intervals by stratum, timestamp
   differences where a reference time exists, inter-reviewer agreement on a double-reviewed
   subset, and the count of cases reviewers could not resolve. Without labels: say so.

## Gate
No substantive claim about predictive performance on real data may be made until step 4 has
been reported. If agreement is poor for a terminal or a data-quality stratum, fix the
geofences or detector, or drop that stratum from the research question.
