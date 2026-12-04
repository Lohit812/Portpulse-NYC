# Research presentation outline (≈15 minutes)

1. **The question (1 min).** Can AIS tell us how long container ships take from the harbour
   boundary to a terminal, and can that be predicted at the moment they cross?
2. **What the outcome is — and is not (1.5 min).** Elapsed time ≠ waiting ≠ congestion. Show the
   formula and the list of things it is not.
3. **Why AIS is hard (1.5 min).** Gaps, duplicates, spikes, crew-entered fields, "cargo ≠
   container". One slide of flagged defects.
4. **From positions to events (3 min).** Geofences, the state machine, one annotated visit
   figure with uncertainty bands. Left/right censoring. Stable visit ids.
5. **Does the reconstruction work? (2 min).** Synthetic ground-truth table; then the honest
   slide: what would be needed to say the same on real data (review protocol).
6. **Leakage control (1.5 min).** Availability audit; the "delete the future and rebuild" test;
   why the terminal of the eventual berth is an oracle feature.
7. **Prediction (2 min).** Baselines first. Chronological split. In the demo the tuned models do
   **not** beat the median on MAE when the destination is unknown, and intervals under-cover on
   the later period. Why that is the right kind of result to show.
8. **Simulation as a thinking tool (1.5 min).** Assumptions slide; paired scenario differences;
   pooled-versus-terminal-specific berths as the structural sensitivity; the mismatch with the
   anchorage proxy.
9. **Limits and what a PhD project would add (1 min).** Reviewed geofences, registry, a year of
   AIS, operational references, censoring-aware (survival) models, destination inference.
10. **Ask.** Data access, domain supervision, which research question to sharpen first.

Backup slides: quality thresholds and rationale; cohort flow; split dates; bootstrap method;
simulation invariants.
