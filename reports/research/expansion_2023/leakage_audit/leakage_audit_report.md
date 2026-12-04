# Prediction-time leakage audit of the §10 modelling features (Task 1)

**Result:** 0 of 2,873 feature values change when everything after each row's prediction time is deleted. The §10
conclusions stand, and no model was refitted or re-scored. The test outputs of §10 are unchanged.

## 1. Code review: where future information could enter

Prediction time is `t0 = entry_latest_utc`, the first AIS report inside the harbour.

| Path | What it does | Leak possible? |
|---|---|---|
| `proxy.analysis.static_by_mmsi()` | One row per MMSI: the declared type is the mode, and the length the maximum, over **the whole window**, read from raw AIS | **Yes, in principle.** A vessel's length, or its class, can come from static messages received after t0. |
| `proxy.modeling.proxy_vessels()` | Builds the vessel table from that static frame and classes each vessel as `ais_cargo_150m` or `other` | **Yes, in principle.** It inherits the whole-window statics. That table supplies (a) the target vessel's own `vessel_length_m` and (b) the population counted in every traffic feature. |
| relabelling `events.classification_status` from `proxy_vessels` | Decides which other vessels' entries count as arrivals | Same as above |
| `features.build.compute_features()`: arrivals | Other vessels' `harbor_entry` events with `available_time_utc < t0` | Only if the detector emitted an entry earlier than it could have known it, e.g. by filtering transient crossings with later data |
| `compute_features()`: traffic state | Each other vessel's latest state at or before t0, dropped if silent for more than 6 h | Only if the state machine were not causal |
| feature availability audit | Checks per-row availability columns | **Gap.** Static attributes have no availability column, so the audit cannot catch a static leak. |

Also reviewed, but these concern who is modelled rather than what the model sees:
* **Rows are selected on `government_supported_container`.** That tier uses E&C filings dated up to 3 days after the
  visit. ICST type is a fixed vessel property, so an operational predictor would use the previous year's inventory
  instead. This is noted as a deployment difference; the type itself does not leak.
* **Rows require an observed terminal arrival.** That is a condition on label availability. In §10 no
  government-container visit was excluded as "arrival censored at window end" (0 visits), so it did not remove long
  transits.

## 2. Empirical test: rebuilding from time-truncated AIS

The script is `scripts/audit_feature_leakage_2023.py`. For each of the 169 modelling rows (B1–B5, fit, calibration
and test):
1. The **frozen detector was re-run** on quality-checked AIS with timestamps ≤ t0. This regenerated events and the
   state trace.
2. Vessel attributes were **recomputed from raw AIS with timestamps ≤ t0**: mode of type and max of length, the
   same aggregation as `static_by_mmsi`. They are now `proxy.modeling.static_as_of()`.
3. `compute_features` was re-run, and all 17 model features were compared with the stored values.

| Measure | Result |
|---|---|
| Values compared | 2,873 (169 rows × 17 features) |
| Values that differ | **0** (tolerance 1e-9; missing values must match) |
| Rows with any difference | 0, in fit, calibration and test alike |
| Changes to the length band (model B's grouping) | 0 |
| Rows where a vessel already present at t0 had not yet become "cargo ≥ 150 m" by t0 | 0 |
| Rows where a vessel was "cargo ≥ 150 m" at t0 but not over the whole window | 0 |
| Whole-window cargo vessels not yet seen at t0 (median per row) | 27 |

Those 27 vessels per row arrive later. They have no state at t0 and enter no count, so they cannot affect a feature.

**Why the latent leak had no effect.** AIS static messages (type and length) are broadcast every 6 minutes from the
first report onward, and they did not change within these windows. The whole-window value therefore equals the
as-of value for every vessel present at t0. The detector is causal for both arrival availability and state, as the
synthetic test `tests/integration/test_leakage.py` already showed. This audit confirms it on real AIS.

## 3. Does any previous conclusion change?

**No.** The rebuilt features are identical, so the §10 models, metrics, bootstrap intervals and the conclusion that no
model beats the global median are unchanged. Nothing was refitted, re-selected or re-scored, and the existing test
period was not looked at again. The rebuilt table is kept as `modeling_table_truncated_rebuild.parquet`.

## 4. What changed in the code

* `proxy.modeling.static_as_of(obs, t0)` computes vessel attributes from AIS up to t0.
  `tests/unit/test_proxy_modeling.py::test_static_as_of_ignores_ais_received_after_the_prediction_time` shows that a
  vessel first broadcasting its type or length after t0 is not counted at t0, although the whole-window static
  would count it.
* The new dwell study (§11, `proxy.dwell.features`) uses `static_as_of` for every row. Leakage there is excluded by
  construction, not merely absent by luck. It also records an availability timestamp for the traffic features,
  which the run checks.
* The §10 code path is left as it ran, so the preserved results remain reproducible byte for byte. Its latent risk
  is documented here and was shown to be inactive for these data.

## 5. Files

* `feature_comparison.csv`: one row per (visit, feature), with the stored and rebuilt values.
* `classification_drift.csv`: per row, the vessel-class differences between as-of t0 and the whole window.
* `leakage_audit_summary.json`.
* `modeling_table_truncated_rebuild.parquet`.
