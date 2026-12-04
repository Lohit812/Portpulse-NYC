# Five-slide presentation outline (≈ 8 minutes)

**Slide 1. The question and the honest framing (1.5 min).**
* Can public AIS measure how container ships move through the Port of NY/NJ, and predict it?
* State up front: every number is AIS-inferred. Vessel type is government-supported (USACE ICST 310), not verified
  identity. There are no operational timestamps.
* Visual: the evidence-tier ladder (`docs/evidence_tiers.md`).

**Slide 2. Outcome A: reconstructing movements (1.5 min).**
* Pipeline: AIS, then quality flags, geofenced state machine, and events with ~1-min plausible intervals.
* Consistency: two independent detectors agree on 195/200 first calls, and stop locations are stable across years.
* Data defects caught: a shared MMSI and malformed files.
* Caveat: consistency is not accuracy.

**Slide 3. Outcome B: a pre-registered negative result (2 min).**
* The target is ~2.28 h of pilotage transit: 17.6 nm at 7.7 kn, IQR 0.45 h.
* On the November 2023 test week, scored once, the median baseline (MAE 0.246 h) is not beaten by ridge, gradient
  boosting or LightGBM.
* A leakage audit rebuilt from truncated AIS shows 0 of 2,873 values differ.
* Lesson: the target measures transit. Waiting happens offshore, before the target starts.

**Slide 4. Outcome C: dwell and anchorage, censoring-aware (2 min).**
* Kaplan–Meier median dwell is 23–29 h. Naive medians run up to 6 h low because of censoring.
* Strong differences between terminals.
* Dwell prediction was not run: the pre-registered gate stayed closed (67 < 80).
* Anchorage occupancy is mostly service craft and tankers. Container ships wait offshore in 5–9 % of entries
  (exploratory).
* Visual: dwell by terminal; KM vs naive medians.

**Slide 5. What it means and what is next (1 min).**
* Supported: reconstruction, a robust negative transit result, and dwell as the informative AIS outcome.
* Not claimed: event accuracy, congestion, or real operational gains from the exploratory SimPy model.
* Optional follow-on: operational records for validation; dwell prediction on long, pre-registered windows; an
  approach-area waiting outcome.
