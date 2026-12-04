# Research-validity review and recommendation (2026-11-13)

This report is the Task 6 deliverable. Preserved unchanged:
* frozen synthetic results;
* the 2023 pilot;
* the five-block §10 experiment and its test outputs.

No berth-arrival timestamp has been independently verified.

| Task | Deliverable |
|---|---|
| 1 Leakage audit | `reports/research/expansion_2023/leakage_audit/leakage_audit_report.md` |
| 2 Validation fingerprint and lineage | `src/portpulse/datasets/lineage.py`, `validation_state.fingerprint`, `tests/integration/test_validation_lineage.py` |
| 3 Target feasibility | `reports/research/target_feasibility/target_feasibility_report.md` |
| 4 Dwell and occupancy | `reports/research/dwell_2023/dwell_and_occupancy_report.md`; protocol §11 |
| 5 Evidence tiers | `docs/evidence_tiers.md` |

## 1. Leakage audit (Task 1)

**Code review.** `static_by_mmsi()` and `proxy_vessels()` used whole-window AIS static data. That fed both the
vessel's own length and the population counted by the traffic features. The feature audit had no availability
check for static attributes.

**Time-truncated rebuild.** For all 169 §10 rows, the detector was re-run on AIS up to t0, and static attributes were
recomputed from AIS up to t0.
* **0 of 2,873 feature values differ.**
* No vessel present at t0 changed class.

**Conclusions unchanged.** Nothing was refitted or re-scored, and the test period was not revisited.

**Code changes.** `static_as_of()` was added, with a regression test, and the new dwell study uses it for every row.

## 2. Validation fingerprint (Task 2)

**What the fingerprint now covers:**
* raw AIS files;
* `ais_canonical`, `ais_quality`, `ais_cohort`, `vessels`, `events`, `visits` and `ais_states`;
* registry, evidence ledger and geofence;
* the ingestion, quality, cohort, events and validation config sections;
* the source modules of each step;
* the lineage records;
* the review labels.

**New lineage records.** Every upstream step (ingest, quality, cohort, events) now writes `lineage_<step>.json` with
the hashes of its inputs, config, sources and outputs. `validation_state.compute()` recomputes them. The gate
**fails closed** in any of these cases:
* an output was modified after its step wrote it;
* an input, config section or source changed after the step ran;
* the chain is broken (an upstream step was re-run without its downstream steps);
* a lineage record is missing.

**Regression tests:** 15 new tests (`tests/integration/test_validation_lineage.py`) check that:
* each of the 7 artifacts, silently edited, closes the gate with a reason that names it;
* changed event or quality configuration closes the gate;
* changed source code closes the gate;
* a missing lineage record closes the gate;
* re-running an upstream step without its downstream step closes the gate;
* an edited status or manifest file cannot open the gate;
* honest re-runs restore the gate, and the change is logged in the history.

## 3. Why the elapsed-time target is ~2.3 h (Task 3)

* **It is pilotage transit.** Along-track distance is 17.6 nm (IQR 17.0–18.5) at 7.7 kn (IQR 7.1–8.3). The target's
  median is 2.28 h with an IQR of only 0.45 h.
* **Harbour anchorage is rare for container ships:** 4 of 257 visits (1.6 %).
* **The long tail is small:** 6 of 188 eligible visits exceed 3 h.
* **Event uncertainty is negligible:** the bounds are 2.3 min wide, 6 % of the target's SD.
* **Exclusions are mostly observation-related.** Entry was not observed for 17 % of visits; no arrival was detected for
  7 %.
* **Waiting happens before the target starts.** 4–9 % of ships sat 10–22 h seaward of the COLREGS entry line before
  entering. The target begins at that line, so it cannot see this waiting.
* **Congestion claims are not supported.**

## 4. Dwell and occupancy (Task 4)

**Dwell** has a Kaplan–Meier median of 23–29 h and an IQR of about 16–38 h. It differs strongly by terminal and
carries roughly four times the relative spread of transit. Censoring matters: naive complete-stay medians in 7-day
blocks were up to 6 h too low.

**The pre-registered dwell prediction experiment** had a new evaluation period, 2023-11-29 … 12-19 (110 stays, 108
vessels). Its gate **stayed closed**: 67 complete training stays against the 80 required. As registered, nothing was
fitted or scored.

**Anchorage occupancy** in the harbour is dominated by service craft, tankers and other cargo. Container ships
appear in it in at most 18.5 % of hours, in mid-December.

## 5. Evidence tiers (Task 5)

`docs/evidence_tiers.md` separates five things:
* government-supported container type;
* probable container-terminal caller;
* fully evidence-verified vessel (currently 0);
* AIS-reconstructed event;
* independently corroborated operational event (currently 0 records).

Detector agreement and BTS aggregates are listed as consistency checks, never as timestamp accuracy.

## 6. Recommendation: what should the final project emphasise?

**A combination, with clear roles. Lead with terminal dwell, and keep harbour transit as a validated baseline
measure. Treat anchorage and waiting activity as a descriptive, separately defined outcome.**

1. **Terminal dwell is the primary outcome.**
   * It is the only AIS quantity here with substantial, terminal-specific variation.
   * BTS uses the same AIS-dwell concept, so aggregate comparison is at least well defined.
   * It needs long continuous windows with censoring handled explicitly (KM/IPCW). That means chunked detector
     processing, or more memory, to build training periods of several weeks.
   * A new dwell experiment must use a further unused evaluation period, because E1–E3 have now been described.
2. **Harbour transit (the current target) is a reported, stable measure,** not a prediction target.
   * It is about 2.3 h of pilotage transit, stable across seasons and analysis choices.
   * The median predicts it as well as any model tried.
   * It is useful as a data-quality and detector-consistency check.
   * It must not be described as waiting or congestion.
3. **Anchorage and waiting activity is a descriptive outcome**, with a new, separately pre-registered event
   definition:
   * an approach-area start (offshore stationary periods before entry);
   * a wider clip box;
   * harbour anchorage occupancy by vessel category.

   This is where waiting is actually visible: about 5–9 % of container arrivals, more in December. It needs its own
   definition, version number and unused evaluation period before any predictive use.
4. **Accuracy and causal claims stay out of scope** until independent operational records (berth logs, pilot or VTS
   records) exist for a sample of events and the strict gate's thresholds are met.

## 7. Tests

The full local suite was run at the end of this round; the result is given in the delivery message. New this round:
* 15 lineage and fingerprint tests;
* 6 dwell and censoring tests;
* 1 leakage-guard test;
* 2 frozen-config tests.
