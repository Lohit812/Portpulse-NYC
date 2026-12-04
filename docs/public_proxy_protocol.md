# Public-data proxy track — pre-declared protocol

Written 2026-11-12 **before** any clustering or sensitivity result was computed. Parameters and
grids below are fixed. Every grid cell is reported, not only the best one. Nothing in this track
changes the strict verification track (`verified_container`, evidence ledger, human review) or the
frozen synthetic results.

## 1. Methodological basis

* **BTS Port Performance Freight Statistics (PPFS) technical documentation** (bts.gov/PPFS-Tech-Docs):
  * Dwell time is the span between the earliest and the last sequential AIS reports of a stationary
    vessel inside a terminal geofence.
  * Container calls shorter than 4 h or longer than 120 h are excluded.
  * A call requires ≥2 h of dwell; events less than 2 h apart are merged.
  * AIS positions were sampled at 5-minute intervals.
  * Berths were identified from clusters of ≥10 AIS reports near docks.
  * Vessel type comes from the USACE Navigation Data Center inventory, matched by IMO, using ICST codes.
    Container ships are ICST 310; Ro/Ro container (ICST 338) is not counted as container.
* **Published AIS stop/port-call research.** Stops are detected as low-speed episodes with time and gap
  constraints, and density-based clustering (DBSCAN/HDBSCAN) of stop locations is used to recover berths
  and anchorages. Cluster locations are then checked against charted or official facility geography.

## 2. Periods

| Period | Role in this track |
|---|---|
| 2024-06-25..27 | **Development**: stop clusters are derived here and then **frozen** |
| 2024-06-11..13 | **Stability**: clusters are re-derived independently and compared with the frozen set; frozen clusters are applied |
| 2024-10-15..17 | **Not used** by this track. It remains the frozen final evaluation of the polygon detector, and no event definition is tuned on it |
| 2023 pilot window | Planned once 2023 AIS and the USACE 2023 Entrances & Clearances file are reachable (see §6) |

## 3. Stop-episode detector (independent of the polygon state machine)

Distances are geodesic (WGS84; `pyproj.Geod`). An episode is a maximal run of a vessel's usable AIS reports
that satisfies all of these:
* SOG ≤ `speed_kn`, and the implied geodesic speed between consecutive reports is ≤ `speed_kn` + 1 kn;
* no gap between consecutive reports exceeds `max_gap_min` (a longer gap splits the episode);
* every report is within `radius_m` of the episode's running median position;
* duration (last − first report) ≥ `min_dwell_min`.

Intervals:
* start ∈ [last report before the episode, first report of the episode];
* end ∈ [last report of the episode, first report after it].

A start or end next to a gap longer than `max_gap_min`, or at the edge of the data window, is flagged
`start_unobserved` / `end_unobserved`.

**Primary configuration** (chosen a priori to mirror the polygon detector's berth rule): `speed_kn` 0.5,
`min_dwell_min` 60, `max_gap_min` 30, `radius_m` 150.

## 4. Clustering and geography cross-check

* DBSCAN with the haversine metric on episode median positions. Primary: `eps_m` 250, `min_samples` 2.
  Noise episodes stay unclustered.
* Each cluster gets a geography label, using no AIS and nothing tuned:
  * `container_terminal`: hull within 250 m of a v0.4.0 container berth zone, or nearest charted ENC berth
    or USACE dock record that is a container record;
  * `anchorage`: centroid inside a 33 CFR 110.155 anchorage;
  * `other_berth`: within 250 m of any other ENC berth or USACE dock;
  * `unassigned`: otherwise.
* Frozen cluster set = development clusters (id, centroid, member hull buffered by `eps_m`, label).
  Episodes in other periods are assigned to the nearest frozen cluster within `eps_m` of its hull, or none.

## 5. Pre-declared grids (all cells reported)

| Grid | Values |
|---|---|
| speed_kn | 0.3, 0.5, 1.0 |
| min_dwell_min | 30, 60, 120, 240 |
| max_gap_min | 15, 30, 60 |
| radius_m | 150, 300 |
| eps_m × min_samples | {150, 250, 400} × {2, 3} |
| AIS downsampling | native (~1 min), 5 min (BTS), 10 min |
| Geofence version (polygon detector) | v0.2.0-cfr, v0.3.0-usace, v0.4.0-enc |
| Entry boundary (polygon detector) | `seaward_entry_line`, `any_boundary` |
| Inclusion rule (proxy tier) | length ≥ 150 / ≥ 200 m; terminal dwell ≥ 2 / ≥ 4 h; with / without the voyage-plausibility condition |

Each one-factor grid varies one parameter from the primary configuration. The full factorial is not run.

Outputs per cell, where defined:
* episodes, clusters and noise share;
* container-terminal arrivals;
* polygon-versus-cluster agreement (matched arrivals; median and IQR of start differences);
* dwell distribution (median, IQR);
* proxy-cohort size.

## 6. Evidence tiers (separate samples, never pooled)

| Tier | Rule | Status today |
|---|---|---|
| `verified_container` | Evidence ledger and human review (strict track) | 0 vessels |
| `government_supported_container` | Unambiguous IMO match to the USACE Entrances & Clearances record with ICST 310, entrance/clearance at a NY/NJ port within ±3 days of the AIS visit, and the MMSI→IMO link from AIS static data consistent across the visit. Ro/Ro container (ICST 338) and other cargo codes are separate tiers. Ambiguous matches are rejected. | Blocked: E&C file not reachable yet |
| `probable_container_terminal_caller` | AIS cargo type 70–79, length ≥ 150 m, a stop episode of ≥ 2 h inside a container-terminal cluster or a v0.4.0 berth zone, and voyage plausibility (a seaward entry or a seaward exit observed in the window) | Computable from AIS |

The second and third tiers are **never** presented as independently verified container ships.

## 7. Evidence categories (never interchangeable)

`synthetic_ground_truth_validated` · `ais_method_agreement_checked` · `ais_manually_reviewed` ·
`externally_aggregate_benchmarked` · `independently_event_time_corroborated`.

## 8. Addendum (2026-11-12, written after the USACE file and before any 2023 AIS was downloaded)

* **USACE E&C 2023 obtained** (`Entrances_Clearances_2023.xlsx`, NDC library document
  5c8077e4-23a6-4cb2-e9a5-86272e6fd2ca). The library lists **no 2024 release** (latest: 2023).
* Confirmed schema (sheet "Definition"):
  * `ECDATE` is `mmydd` (single-digit year), so dates are day-level only.
  * `PORT` is the district and port code; NY/NJ is 398, "Port Authority of New York and New Jersey".
  * Other fields: `ICST`/`ICST_DESC`, `CONTAINER` ('C'), `IMO`.
  * Sheets: "2023 Inbound" (TYPEDOC 0 = entrances) and "2023 Outbound" (TYPEDOC 1 = clearances).
* **2023 pilot window: 2023-06-13..15 (Tue–Thu)**, three MarineCadastre daily files from coast.noaa.gov. It is chosen to
  match the weekday pattern and season of the 2024 windows. It has not been looked at.
* Everything is applied **frozen**:
  * polygon detector and geofence v0.4.0-enc;
  * stop-episode parameters and the stop clusters frozen on 2024-06-25..27 (a cross-year stability test);
  * tier rules;
  * the E&C matching rule in `portpulse.proxy.usace_ec`: one valid AIS IMO; port 398; entrance within ±3 days of
    terminal arrival, or clearance within ±3 days of departure; a single ICST code; 310 / 338 / other kept separate.
* **Reported:**
  * `government_supported_container` versus `probable_container_terminal_caller` membership (cross-tabulation);
  * proxy measurements per tier, kept separate;
  * polygon-vs-cluster agreement;
  * the E&C NY/NJ ICST-310 entrance count for the same three days as an aggregate check of arrival counts. Its
    definitions differ (a CBP entrance is not an AIS terminal arrival), so it is context only.

## 9. Addendum (2026-11-12, written AFTER the 2023 pilot was run): corrections and implementation notes

Nothing below changes a frozen parameter. It records what had to be decided while implementing §8,
and a bug found while running it.

* **Correction to the first proxy-track run (2024).** `match_polygon_to_clusters` merged its results on
  `visit_id`, and `tier_visits` merged every arrival event of a visit. A visit with several terminal
  calls was therefore duplicated (cross-joined). Fixed: matches are row-aligned with arrival events, and
  each visit keeps the match of its own first terminal call (`first_call_match`). A regression test covers it.
  The 2024 track was re-run with the fix:
  * frozen clusters and stability are unchanged (same sha256);
  * development-window numbers are unchanged;
  * stability window: the tier is **25 visits**, not 34. Matched arrivals are 28/28, not 34/34, and the
    \|p90\| start difference is 2.8 min, not 4.2 min;
  * the reported dwell instability was mostly the artefact. Geofence v0.3.0 had given a 6.8 h / 1.2 h median
    from 40 / 90 duplicated rows; it now gives 19.8 h / 17.3 h. A 30-min `berth_min_minutes` had given about
    1 h; it now gives 20.8 h / 19.6 h.

  The superseded files are in git history (commit `c4d0a3d` and earlier).
* **Departure time for the E&C clearance window.** The rule uses `berth_departure_utc`, or `exit_utc` when the
  visit has no berth departure.
* **AIS IMO for a visit.** Taken from the clipped MarineCadastre rows of that MMSI between the visit's first and
  last inside reports. `IMO0000000` counts as a distinct, invalid value, so a visit broadcasting both it and a
  valid IMO is rejected (frozen rule; it happened once).
* **CSV parsing.** AIS_2023_06_13 contains an unescaped quote. The clip falls back to quote-disabled parsing and
  rejects (and counts) rows whose field count is wrong; 0 rows were rejected.
* **BTS.** The per-port berthing-time page is a non-tabular story and could not be read. The compatible
  comparison actually made is the 2023 NY/NJ container-vessel call count (BTS 5rpz-kgm9) against the same
  quantity computed from the E&C file.

## 10. Pre-registration: 2023 expansion and chronological holdout (2026-11-12, BEFORE any new AIS was downloaded)

Written after the 2023 pilot (§8–9) and before any day listed below was downloaded or looked at.
Nothing here alters a frozen parameter: the geofence, detector, stop and cluster settings, tier rules and E&C
matching rule all stay as they are.

### 10.1 Windows

Five blocks of seven consecutive days, Tuesday to Monday. They are spread over 2023 so that season enters the test.
The pilot (13–15 June) and every October date are excluded.

| Block | Days (UTC) | Role |
|---|---|---|
| B1 | 2023-01-17 .. 2023-01-23 | fit |
| B2 | 2023-03-14 .. 2023-03-20 | fit |
| B3 | 2023-05-09 .. 2023-05-15 | fit |
| B4 | 2023-08-15 .. 2023-08-21 | calibration (conformal intervals) |
| B5 | 2023-11-14 .. 2023-11-20 | **test: scored once, last** |

* Each block is processed as its own window with its own config (`configs/research_2023_blocks/B*.yaml`), so that
  window-edge censoring is correct.
* Configs differ from `configs/research.yaml` only in data paths and the pilot block. A test enforces this.
* If a daily file cannot be obtained, the block runs with the days it has; the missing days are reported, not
  replaced.

### 10.2 Per-block descriptive outputs

The same outputs as the pilot (§8), for every block:
* the cross-tabulation of the two tiers;
* polygon-vs-cluster agreement;
* cross-year stability of the frozen 2024 clusters;
* proxy measurements per tier;
* E&C aggregate context.

### 10.3 Modelling population

Visits in the **`government_supported_container`** tier (ICST 310) that meet every primary eligibility rule of the
frozen detector **except the strict vessel-status rule**:
* entry observed, and crossing the seaward entry line;
* terminal arrival detected, with its start observed;
* entry and arrival intervals each ≤ 30 min.

Visit IDs are prefixed with the block name. **This is not the strict validated cohort.** `real_modeling_gate()` is not
opened or bypassed: this experiment is reported separately, under the proxy-track label.

### 10.4 Target, prediction time and features

* **Target:** `pre_terminal_elapsed_hours` (AIS-inferred).
* **Prediction time:** `entry_latest_utc`, as in the strict pipeline.
* **Features** are built by `portpulse.features.build.compute_features`. Every one must pass its availability audit.
  * AIS-declared length (self-declared static data, available at entry).
  * Local hour of day (sin/cos) and day of week.
  * Arrivals in the last 3/6/12/24 h and the interval since the last arrival, counting OTHER vessels that declare AIS
    type 70–79 and length ≥ 150 m. That population is knowable in real time. The government tier is not, because it
    uses filings dated after t0.
  * Traffic state as of t0 for the same population: anchorage count, in-harbour-not-at-berth count, berth-confirmed
    total and per terminal.
* **Excluded:**
  * terminal (an oracle; no destination-known experiment is run);
  * month and season (the test month does not occur in fitting);
  * weather (no 2023 source acquired);
  * TEU, beam and draft (no verified source).

### 10.5 Models (`portpulse.modeling.models`, log1p target as there)

| Model | Specification |
|---|---|
| A | global median |
| B | median by AIS length band (<250, 250–<300, 300–<350, ≥350 m) |
| C | ridge; alpha in {0.1, 1, 10, 100} chosen on 3 expanding temporal folds within fit (B1–B3) |
| D | HistGradientBoosting, defaults |
| E | LightGBM: defaults plus 19 draws of `sample_lgbm_params` (seed 20310101), chosen on the same folds |

* Final models are fitted on fit (B1–B3) only.
* 90 % split-conformal intervals are calibrated on B4 (log residuals primary, hours residuals sensitivity).
* B5 is predicted and scored once, after everything else is fixed.

### 10.6 Metrics and decision rule

* **Primary metric:** test MAE (hours). Also reported: RMSE, median absolute error, MAE against the target's lower and
  upper bounds, and interval coverage and width.
* **Uncertainty:** vessel-cluster bootstrap (1,000 resamples) for each MAE and each MAE difference.
* **Decision rule:** a model "beats the median baseline" only if the 95 % CI of MAE[A] − MAE[model] lies above 0.

### 10.7 Gate (checked before any model is fitted)

* fit ≥ 80 visits;
* calibration ≥ 20 visits;
* test ≥ 30 visits from ≥ 15 distinct vessels.

If the gate fails, only counts are reported and no model is fitted or scored.

### 10.8 Interpretation fixed in advance

* The outcome is AIS-inferred elapsed time, not verified event time and not berth waiting.
* A model that predicts it shows only predictability of a public proxy.
* Nothing here makes a vessel `verified_container`, and nothing opens the strict modelling gate.

### 10.9 Addendum: one pre-declared sensitivity (2026-11-12, after B1's first day was downloaded, before any block was processed)

Building the modelling table on the **pilot** data, used only to debug code (no model was fitted), turned up an
impossible visit: a 0.3-minute elapsed time.
* Cause: two transmitters share one MMSI. One sits at the Howland Hook berth; one is stationary about 50 km offshore.
* The quality step flags the 560–870 kn jumps as `implied_speed` but does not exclude them, so the detector saw a
  seaward crossing.

The frozen rules stay; the primary analysis (§10.3–10.6) is unchanged. One sensitivity analysis is added:
* **S1:** refit and rescore every model with visits removed (from fit, calibration and test alike) that have any
  AIS observation flagged `implied_speed` between `entry_earliest_utc` and `terminal_arrival_latest_utc`.
* Both results are reported. Neither replaces the other.

## 11. Pre-registration: terminal dwell as an outcome, and anchorage occupancy (2026-11-13, BEFORE any listed new day was downloaded)

Written after the §10 results and before any day of the new evaluation window was downloaded. All frozen parameters
are unchanged: geofence, detector, stop and cluster settings, tier rules and E&C rule. The §10 test block B5
(14–20 Nov) is **not** used in this study at all, and none of its outputs is re-scored. October is not used.

### 11.1 Outcome and population

* **Outcome: terminal dwell.** For each visit's first terminal call, `berth_departure_utc − terminal_arrival_utc` from
  the frozen polygon detector, in hours, **capped at 120 h**. A stay longer than 120 h is scored as 120 h; BTS
  likewise excludes container calls over 120 h.
* **Population:** `government_supported_container` visits (USACE E&C, ICST 310) that meet all of these:
  * a terminal arrival with its start observed, and an arrival interval ≤ 30 min;
  * the visit is not `left_censored` and not `long_gap`;
  * when a departure is observed, a departure interval ≤ 30 min.
* **Start-time eligibility:** the arrival falls at least 48 h after the processing window's first day begins. That
  48 h is lookback for the traffic features and for vessels already at berth.

### 11.2 Censoring, handled explicitly

* **Training rows (B1–B4, the existing 7-day blocks).** Each arrival has a follow-up `F = window end − arrival`.
  * A stay is complete if its departure is observed. Complete stays are weighted by inverse probability of
    censoring: `w = 1 / Ĝ(min(d, 120 h))`, where `Ĝ(t)` is the share of all eligible training arrivals with `F ≥ t`.
  * Stays whose departure is not observed are not used as outcomes; they enter only through `Ĝ`.
  * Without these weights, short stays would be over-represented, because short stays are more likely to finish
    inside a window.
* **Evaluation rows.** Only arrivals with `F ≥ 120 h`. Every such stay is then either complete or known to exceed
  120 h, so the evaluation is free of censoring bias. No weights are used.

### 11.3 New evaluation period (never used before)

The window is the continuous span **2023-11-27 … 2023-12-24** (28 MarineCadastre days). Memory limits a detector run
to about 14 days, so the span is processed as three overlapping 14-day windows. Each arrival date is assigned to
exactly one window, where it has ≥ 48 h lookback and ≥ 120 h follow-up.

| Window | Processed days | Arrival dates scored |
|---|---|---|
| E1 | 11-27 … 12-10 | 11-29 … 12-05 |
| E2 | 12-04 … 12-17 | 12-06 … 12-12 |
| E3 | 12-11 … 12-24 | 12-13 … 12-19 |

Configs are `configs/research_2023_dwell/E*.yaml`. They differ from `configs/research.yaml` only in paths and the
pilot block.

### 11.4 Prediction time and features

**Prediction time:** `terminal_arrival_available_utc`, the moment the arrival is confirmed. Every feature must be
knowable by then. Vessel attributes and traffic classifications are taken **as of the prediction time** from AIS
received up to then (cumulative maxima of declared type and length), not from the whole window.

Features:
* terminal (known at arrival);
* AIS-declared length as of t0;
* local hour (sin/cos) and day of week of the arrival;
* this visit's pre-terminal elapsed time and anchorage hours (known at arrival);
* among OTHER vessels classed as AIS cargo 70–79 and ≥ 150 m as of t0:
  * berth-confirmed count at the same terminal and in total;
  * arrivals at the same terminal in the last 24 h;
  * vessels in anchorage.

### 11.5 Models and folds

* **Models**, all with the IPCW weights, log1p target where applicable:

  | Model | Specification |
  |---|---|
  | A | weighted global median |
  | B | weighted median by terminal |
  | C | ridge; alpha in {0.1, 1, 10, 100} |
  | E | LightGBM: defaults plus 19 draws of `sample_lgbm_params`, seed 20310101 |

* **Selection** uses block-wise expanding folds: B1→B2, B1–2→B3, B1–3→B4. Validation scoring in the folds uses the
  IPCW-weighted MAE.
* **Final fit:** B1–B4.
* **Evaluation:** E1–E3, scored once.

### 11.6 Metrics, rule and gate

* **Primary metric:** MAE in hours on the capped outcome.
* **Uncertainty:** vessel-cluster bootstrap with 1,000 resamples.
* **Decision rule:** as in §10.6.
* **Gate:** ≥ 80 complete training stays; ≥ 60 evaluation stays from ≥ 30 vessels. If the gate fails, only counts are
  reported.

### 11.7 Descriptive outcomes, with no predictive claim

* **Dwell.** Kaplan–Meier survival of dwell per block, with right-censoring at window end, beside the naive
  complete-stay summaries.
* **Anchorage occupancy.** Hourly counts of vessels in the ANCHORAGE_CONFIRMED state, by AIS category: government
  container, other cargo ≥ 150 m, tanker (80–89), other. Covers B1–B4 and E1–E3, using each window's days after its
  48 h lookback, de-duplicated across overlapping windows.

No predictive anchorage experiment is run. Container anchorage was too rare in §10: 4 of 228 visits.

### 11.8 Interpretation fixed in advance

* Dwell is AIS-inferred stationary time in a 250 m charted-berth zone. It is not berth occupancy from operational
  records, and not verified.
* Anchorage occupancy is a count of AIS states, not congestion.
* Nothing here changes the strict gate or any evidence tier.

### 11.9 Outcome record (2026-11-13, after the run)

* **The gate stayed closed:** 67 complete training stays against the required 80. The evaluation side had 110 stays
  from 108 vessels. As registered, no model was fitted and nothing was scored.
* **E1–E3 have now been described** (Kaplan–Meier, occupancy), so their outcome distribution is no longer unseen. A
  later dwell experiment must evaluate on another unused period, and may use E1–E3 for training.
* **One exploratory analysis was not pre-registered:** offshore stationary time before entry, by window. It is
  labelled exploratory in the report.
* **One implementation fix before the first complete run:** categories absent from a window's hourly occupancy are
  filled with 0. The first run had stopped on that before reaching the gate.
