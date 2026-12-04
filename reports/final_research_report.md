# PortPulse NYC v1.0: final research report

**AIS-inferred container-vessel movements in the Port of New York and New Jersey: reconstruction, a negative
prediction result, and a censoring-aware description of terminal dwell and anchorage activity.**

Release v1.0, 2026-11-13. Every real-data figure below is **AIS-inferred**:
* No event time has been independently corroborated by an operational record.
* No vessel meets the strict evidence rule for a fully verified identity (0 `verified_container` vessels).
* Vessel *type* is supported for 2023 by the USACE Entrances & Clearances inventory
  (`government_supported_container`, ICST 310). That is a different, weaker tier; see
  [`docs/evidence_tiers.md`](../docs/evidence_tiers.md).

Synthetic results, which show that the software works on generated data, are in
[`research_report.md`](research_report.md) and [`generated_results.md`](generated_results.md). They are not findings
about the port.

---

## 1. Data and evidence

| Source | Use | Provenance |
|---|---|---|
| MarineCadastre daily AIS (NOAA/BOEM, public) | 2024: 9 days; 2023: 3-day pilot, five 7-day blocks, a 28-day continuous window | sha256 manifests in `reports/research/expansion_2023/` and `reports/research/dwell_2023/`; [`configs/data_sources.yml`](../configs/data_sources.yml) |
| USACE Vessel Entrances & Clearances 2023 | Government vessel-type tier (ICST 310), port 398 | sha256 in `configs/data_sources.yml`; adapter `portpulse.proxy.usace_ec` |
| BTS Port Performance data (5rpz-kgm9, nfsh-p62e) | Aggregate context; one compatible check of the E&C reading | [`bts_benchmark.json`](research/proxy_track/bts_benchmark.json) |

Every 2023 analysis was pre-registered before its AIS was downloaded:
[`docs/public_proxy_protocol.md`](../docs/public_proxy_protocol.md), §8 pilot, §10 expansion, §11 dwell. The frozen
definitions throughout are:
* geofence v0.4.0-enc;
* the detector;
* the COLREGS-line entry definition;
* the stop-cluster parameters;
* the tier rules.

## 2. Outcome A: AIS reconstruction of container-vessel movements

**Method.** AIS goes through ingestion, ten quality checks (flagged, never silently deleted) and a geofenced state
machine. The machine produces harbour entry, anchorage, terminal arrival, berth departure and exit events. Each event
time comes with an earliest/latest plausible interval.

A second, independent detector (stop episodes plus DBSCAN clusters, derived on one period and frozen) is used only
for consistency checks.

**Findings.**
* **Event intervals.** At MarineCadastre sampling the plausible intervals are about **1.15 min** wide (median entry
  and arrival). Intervals across AIS gaps are wider and flagged.
* **Detector consistency, 2023.** At the first terminal call, **195 of 200** arrivals agree within 30 min between the
  two detectors. Stop-cluster locations transfer across years: 76–96 % of container-terminal stops fall in clusters
  frozen on June 2024.
* **Vessel type, 2023 (38 days).** The AIS self-declared proxy (cargo, at least 150 m, a terminal stop) and the
  government inventory agree on 215 container visits. The proxy misses 13 and admits 27 bulk or Ro/Ro visits.
* **E&C reading.** It reproduces BTS's 2023 NY/NJ container-vessel call count exactly (2,253.5).
* **Data defects found and handled:**
  * one MMSI shared by two transmitters, which produced an impossible 0.3-minute visit (sensitivity S1);
  * unescaped quotes in 5 MarineCadastre files (counted fallback; 3 rows rejected);
  * a duplicate-row bug in the first proxy run (corrected and documented in protocol §9).

**What this does not show.** Detector agreement uses the same AIS for both detectors, so it is consistency, not
accuracy. Whether "stopped in a 250 m berth zone" coincides with "all fast" has not been checked against any
record. **No accuracy figure is claimed.**

## 3. Outcome B: chronological prediction of pre-terminal elapsed time (negative result)

**Target.** `pre_terminal_elapsed_hours = terminal arrival − harbour entry` (COLREGS line), AIS-inferred. It is not
berth waiting or congestion.

**Design (§10, pre-registered).**
* Population: `government_supported_container` visits meeting the frozen eligibility rules.
* Splits: fit on Jan, Mar and May 2023 (100 visits); calibrate on Aug (36); test once on 14–20 Nov (33 visits from 33
  vessels).
* Models: global median, length-band median, ridge, HistGradientBoosting and LightGBM, chosen on temporal folds
  within the fit period.
* Decision rule: the 95 % vessel-bootstrap CI of the MAE difference must lie below 0.

**Result: no learned model beat the median.**

| Model | Test MAE (h) | MAE − median MAE, 95 % CI |
|---|---|---|
| Global median | **0.246** | — |
| Length-band median | 0.243 | −0.003 [−0.032, +0.025] |
| Ridge | 0.265 | +0.019 [−0.024, +0.062] |
| LightGBM | 0.297 | +0.051 [−0.038, +0.134] |
| HistGradientBoosting | 0.406 | +0.160 [+0.041, +0.279] (worse) |

* 90 % conformal intervals covered 94–97 % of test visits.
* A pre-declared sensitivity analysis removed 0 rows.
* **Leakage audit:** the features of all 169 rows were rebuilt from AIS truncated at each prediction time.
  **0 of 2,873 values differ**
  ([leakage audit](research/expansion_2023/leakage_audit/leakage_audit_report.md)).

**Why the result is negative** ([target feasibility](research/target_feasibility/target_feasibility_report.md)):
* **The target is pilotage transit:** 17.6 nm at 7.7 kn, median **2.28 h**, IQR only 0.45 h.
* **Harbour anchorage is rare:** 4 of 257 container visits.
* **Measurement is not the limit:** event uncertainty is about 2 minutes, roughly 6 % of the target's spread.
* **Waiting happens before the target starts.** 4–9 % of container ships sat 10–22 h seaward of the entry line before
  entering, so by construction the target cannot see it.

The study therefore **does not support any claim about congestion.**

## 4. Outcome C: terminal dwell and anchorage activity, accounting for censoring

The full analysis is in the [dwell and occupancy report](research/dwell_2023/dwell_and_occupancy_report.md),
pre-registered in §11.

**Dwell** is the first terminal call's AIS stationary time in a 250 m charted-berth zone, capped at 120 h. It is
AIS-inferred, not berth occupancy from operational records.

**Censoring.** Stays still running at window end are treated as censored:
* Kaplan–Meier medians for all windows;
* inverse-probability-of-censoring weights for training rows;
* full ≥ 120 h follow-up for the new evaluation window (2023-11-27 … 12-24, 28 continuous days, never used before).

**Findings.**

| Quantity | Value |
|---|---|
| Kaplan–Meier median dwell, 7 windows | 22.8–29.1 h |
| P(dwell > 48 h) | 0.00–0.24 |
| Naive complete-stay median in 7-day blocks | up to 6 h too low (e.g. 17.6 h vs KM 23.4 h); censoring matters |
| Evaluation stays (n = 110, all complete) | median 26.2 h, IQR 16.3–37.9 h; about 4× the relative spread of transit |

Dwell by terminal in the evaluation window:

| Terminal | Median dwell | Stays |
|---|---|---|
| Newark/Elizabeth | 28.5 h | 90 |
| Howland Hook | 12.2 h | 10 |
| Red Hook | 20.8 h | 5 |
| Bayonne | 67.8 h | 5 |

* **Dwell prediction was not performed.** The pre-registered gate needed ≥ 80 complete training stays and there were
  67. Nothing was fitted or scored.
* **Anchorage occupancy** inside the harbour is dominated by service craft (about 5–7 vessels per hour), tankers
  (1–3) and non-container cargo. Container ships are in a harbour anchorage in 0–18.5 % of hours, most in mid-December.
* **Exploratory, not pre-registered:** stationary periods of ≥ 6 h seaward of the entry line before entry occurred in
  4.7 % of container entries in B1–B4 and 9.2 % in late November–December.

## 5. Simulation (exploratory)

The SimPy berth-queue experiments run on synthetic, explicitly simplified assumptions: modelled service positions
and fitted service times. They are a thinking tool for how arrival patterns and modelled capacity interact. **They do
not establish, estimate or predict any actual operational improvement at the port**, and no simulated reduction is a
result about the real port.

## 6. Conclusions

1. **Public AIS can reconstruct container-vessel movements consistently.** Two detectors agree, locations are
   stable, and government vessel type is available for 2023. The accuracy of individual event times remains unknown
   without operational records.
2. **Pre-terminal elapsed time from the COLREGS line is predictable only to the median.** It is a tightly controlled
   transit of about 2.3 h. This negative result is robust: leakage-checked, pre-registered and scored once.
3. **Terminal dwell is the informative AIS outcome.** It has large, terminal-specific variation, and analysing it
   requires explicit censoring handling. Predicting it needs longer continuous training windows than v1.0 had.
4. **Waiting is visible only outside the transit target:** offshore before entry, and occasionally at harbour
   anchorages.

Limitations and follow-on research are in [`docs/portfolio/limitations_and_future_research.md`](../docs/portfolio/limitations_and_future_research.md),
the research-validity review in [`research/feasibility/research_validity_review_2026-11-13.md`](research/feasibility/research_validity_review_2026-11-13.md),
and the full limitation list in [`docs/research_limitations.md`](../docs/research_limitations.md).
