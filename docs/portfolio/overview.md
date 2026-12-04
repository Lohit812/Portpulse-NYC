# PortPulse NYC: project overview

## The question

How long do container ships take between reaching the Port of New York and New Jersey and reaching a terminal berth?
How long do they then stay? Can any of this be measured, or predicted, from **public** AIS data alone?

## Why it is hard

* **AIS is incomplete and self-reported.** There are gaps, duplicated and shared MMSIs, crew-entered fields, and
  "cargo" that does not mean "container".
* **Timestamps for "arrived at the berth" exist only in operational records,** and those are not public.
* **The obvious outcome measures the wrong thing.** Time from the harbour boundary to the berth turns out to be
  pilotage transit, not waiting.

## Approach

* **One pipeline for every data source.** The same reproducible pipeline runs on a synthetic port, where ground truth
  is known, and on real MarineCadastre AIS:
  * adapter and ten quality checks;
  * vessel-evidence tiers;
  * a geofenced state machine that gives every event an earliest/latest plausible time;
  * leakage-audited features;
  * chronological splits;
  * a test period that is scored once.
* **Pre-registration.** Every real-data experiment was written down and committed before its AIS was downloaded:
  windows, populations, models, gates and decision rules. The test periods were never reused for tuning.
* **Evidence tiers kept separate.** Government-supported vessel type (USACE ICST 310) is never confused with a fully
  verified vessel identity. Detector agreement and BTS aggregates are never treated as timestamp accuracy.
* **Fail-closed integrity.** Every upstream artifact records its lineage, and the real-data modelling gate closes if
  any input, setting, code module or output changed afterwards.

## Outcomes

* **A. AIS reconstruction of container-vessel movements.** Events have ~1-minute plausible intervals. Two independent
  detectors agree, stop locations are stable across years, and government vessel type is available for 2023.
* **B. Prediction of pre-terminal elapsed time: negative result.** The target is ~2.28 h of pilotage transit. On a
  pre-registered November 2023 test week, no learned model beats the median (MAE 0.246 h). A time-truncated rebuild
  shows the features carry no leakage.
* **C. Terminal dwell and anchorage activity, censoring-aware.** Median dwell is 23–29 h, it varies strongly by
  terminal, and naive summaries are biased by censoring. Dwell prediction was deliberately not run because its
  sample-size gate stayed closed. Waiting appears offshore before entry and occasionally at harbour anchorages, not in
  the transit time.

## What was built

| Component | Description |
|---|---|
| Python package `portpulse` | ingestion, quality, vessels, geography, events, features, modeling, simulation, evaluation, reporting, proxy track, lineage |
| CLI | `portpulse run <step>`, plus clip, inspect and evidence tools |
| Analysis scripts | Eight scripts for the real-data analyses |
| Dashboard | Eight-page Streamlit app |
| Tests | 400+ tests, including leakage, lineage, censoring and evidence-rule regressions |
| Exploratory simulation | SimPy berth-queue model on synthetic assumptions |

## What it does not claim

* No real-world event-time accuracy: there are 0 operational records.
* No fully verified vessel identities: 0 meet the strict rule.
* No congestion finding.
* No simulated operational improvement presented as real.
