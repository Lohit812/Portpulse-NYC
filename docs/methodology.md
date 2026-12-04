# Methodology

Plain-language summary of each stage. Definitions of events are in `event_definitions.md`.

## 1. Ingestion
Source adapters (`portpulse.ingestion.adapters`) only rename, parse and type. Unparseable values
become null; no row is dropped. Every row keeps a `source_record_id` pointing at the raw record.

## 2. Quality checks and thresholds
Ten checks add boolean flags (`portpulse.quality.checks`). Three policies:
*exclude* (row cannot be used for kinematics), *value_nulled* (sentinel replaced by null, row
kept) and *flag_only*.

| Threshold (config key) | Demo value | Rationale |
|---|---|---|
| `max_implied_speed_knots` | 40 | Large container ships service at roughly 20–25 kn; 40 leaves room for timestamp and GPS noise. Flag only. |
| `gap_minutes` | 30 | Class A transponders report every few seconds under way and every few minutes at anchor (ITU-R M.1371), so 30 minutes of silence is missing coverage, not normal spacing. |
| `events.long_gap_minutes` | 360 | Longer than any in-harbour leg; after this the detector stops assuming it knows the state. |
| `spike_min_km`, `spike_neighbour_ratio` | 5 km, 5 | A point is a spike only if it is far from *both* neighbours while the neighbours are close to each other; a real course change fails the second condition. |
| `conflict_min_m` | 200 | Same MMSI and second, positions further apart than a hull length. Both rows are excluded because neither can be trusted. |
| `sog_not_available`, `heading_not_available` | 102.3, 511 | "Not available" sentinels defined in ITU-R M.1371. |

These are defaults for a first pass. A real study should revisit them against the observed
reporting-interval distribution of the chosen AIS product. Distances are geodesic on WGS84
(`pyproj.Geod`); no planar arithmetic on degrees is used for distance or speed.

## 3. Cohort
The registry is an independent table. A row is linked to a vessel only if its MMSI is valid in
the registry at the row's timestamp. Classification rules are in
`portpulse.vessels.registry.classify_vessels`; only `verified_container` enters the primary
analysis. `probable_container` is kept apart for sensitivity work. Unknown vessels stay unknown.

**Real data.** Classification goes only through `portpulse.vessels.cohort.build_real_cohort`
(used by `step_cohort` and the pilot): every high-confidence container claim must be backed by the
evidence ledger (`portpulse.vessels.verification`: type and identifier-link evidence from different
accepted registries, saved captures with SHA-256, named human reviewer, validity covering the actual
AIS observations). Failure demotes the claim; no registry or no ledger means no verified vessel.
**MMSI history.** One ship can use successive MMSIs (flag change). A competing ledger link for the
same IMO (or the same MMSI) is accepted only if both periods are stated, valid and non-overlapping,
the identifiers are valid, and the competing link is itself fully evidenced; overlapping periods are a
conflict and anything that cannot be checked is an unresolved conflict (fail closed). The registry
may hold one row per MMSI period; two MMSIs of one IMO in overlapping periods make the vessel ambiguous.

**Validated visit dataset** (`portpulse.datasets.validated_visits`). A visit is eligible only if
(1) its vessel is `verified_container`, (2) the frozen detector marks it primary-eligible, and (3) a
named person has reviewed every event item with `accepted` (anchorage may be `not_applicable`). Manual
review of the AIS track is reported as agreement; only independent operational records give timestamp
errors. Pre-terminal elapsed time is an AIS-inferred interval, not a measured congestion delay.

**Independent confirmation** (`portpulse.reporting.event_review.independent_status`). An operational record
confirms a detected event only if the reviewer states it is the same event, its event type matches the
detector's definition (entry: COLREGS-line crossing record; arrival: all fast / first line ashore / berthed),
it names the same vessel and terminal, and its time lies within the detected plausible interval ±30 min
plus the record's stated resolution. The 30 min equals the detector's own maximum accepted event interval
and the AIS gap threshold. Anything else is an unresolved `independent_record_*` status that excludes the
visit; disagreeing reviewers give `review_conflict`. Reference timestamps are retained in the dataset.

**Real-data modelling gate** (`portpulse.datasets.validation_state.gate`, called by `real_modeling_gate`).
Recomputed from evidence on every call: cohort from the current registry and ledger (stored outputs that
disagree are stale and keep the gate closed), validated visits from current visits and labels. Defaults:
≥30 distinct verified vessels with validated visits, ≥100 validated visits, ≥1 accepting reviewer per
visit, ≥20 % double-reviewed, ≥20 and ≥20 % independently confirmed visits, ≤10 % unresolved independent
records. No stored CSV or status file is trusted; `validate-events` writes a fingerprinted manifest and
appends every promotion/demotion to `validation_history.jsonl`.

## 4. Events, visits, target
See `event_definitions.md`.

## 5. Features and leakage control
Prediction time is the first observation inside the harbour. Each feature has a declared
availability class and a per-row availability timestamp; the audit (`feature_audit.csv`)
rejects anything declared post-prediction or with any row whose timestamp is later than its
prediction time. On top of the audit, an integration test deletes every AIS row and weather
record after a visit's prediction time, re-runs reconstruction from scratch, and requires
identical feature values.

Traffic counts use verified container vessels only, read from the detector's causal state
trace. Retrospective caveat: the features assume AIS and weather were available with no delay
beyond the stated publication lag. An operational system would need measured latencies.

Two experiments are kept apart: **destination unknown** (primary) and **destination known
(oracle)**, which uses the terminal of the eventual berth and is reported only as an upper
bound for a setting where a pre-arrival schedule supplies the destination.

## 6. Models and evaluation
A global median, a grouped median (vessel-size group, or terminal in the oracle experiment),
Ridge, histogram gradient boosting and LightGBM. C–E are fitted on `log1p(hours)` because the
target is non-negative and right-skewed, and always scored in hours; a log-target model is
closer to a conditional median, which helps MAE more than RMSE.

Split by prediction time into train / validation / calibration / test (55/15/12/18 %), fixed
before modelling. A visit whose label was confirmed after the next split began is purged from
the earlier split. Hyper-parameters are chosen on three expanding-window folds inside
train+validation; the search is 20 seeded random draws. The test period is predicted once and
scored once (`portpulse run evaluate`).

Uncertainty of test metrics: cluster bootstrap resampling whole calendar weeks (and, as a
second view, whole vessels), 1,000 replicates. With only a handful of weeks in the test period
these intervals are coarse and should be read as such.

Prediction intervals: split conformal on the calibration period, using log-scale residuals
(primary, chosen before seeing test results because the model is fitted on that scale) and
hour-scale residuals (sensitivity). Coverage is *measured* on the later test period. Because
visits are time-ordered and the process drifts, the exchangeability assumption behind the
finite-sample guarantee does not hold, and no guarantee is claimed.

Explanations: exact TreeSHAP contributions from LightGBM (`pred_contrib`), on the log1p scale,
with a stability check between the early and late halves of the development period. They
describe the fitted model, not the port.

## 7. Simulation
A SimPy first-come-first-served queue with one berth pool per terminal
(`portpulse.simulation`). Inputs: reconstructed harbour-entry times of verified container
vessels (replayed), a lognormal fitted to AIS-inferred berth occupancy, and a number of
*service positions* per terminal (one vessel served at a time per position). By default this
is the observed peak concurrent occupancy, `capacity_basis = observed_peak_concurrent_occupancy`:
the most verified container vessels ever seen berthed at once at that terminal. It is not a
berth count and not terminal capacity (quay length, cranes, labour). If detection is complete
it is a lower bound on the service positions actually available, so the simulation tends to
overstate queueing. An explicit mapping must state `verified_inventory` or `hypothetical`.
The fitted stochastic arrival scenario (A2) runs only when the arrival check had enough data
(20 or more arrivals over 2 or more days); otherwise it is skipped and the skip is recorded. Input fits refuse samples below
fixed minimums (20 arrivals, 10 durations) and the step then stops with a recorded reason.
Arrivals are tested against a homogeneous Poisson process before any stochastic
arrival model is used. Scenarios share one uniform draw per vessel per replication (common
random numbers) and are compared by paired differences with t-intervals; vessels still queued
at the horizon stay in the wait statistics with their wait so far. A 72-hour warm-up is
excluded because the simulated system starts empty and the real one does not.

The model is classified **exploratory**: there is no independent measurement of berth queueing
or service time to calibrate or validate it against.

## References
- ITU-R Recommendation M.1371, *Technical characteristics for an automatic identification system using time division multiple access in the VHF maritime mobile frequency band*.
- Ke, G. et al. (2017). LightGBM: A Highly Efficient Gradient Boosting Decision Tree. *NeurIPS*.
- Lundberg, S. M. & Lee, S.-I. (2017). A Unified Approach to Interpreting Model Predictions. *NeurIPS*.
- Lundberg, S. M. et al. (2020). From local explanations to global understanding with explainable AI for trees. *Nature Machine Intelligence*.
- Vovk, V., Gammerman, A. & Shafer, G. (2005). *Algorithmic Learning in a Random World*. Springer.
- Lei, J. et al. (2018). Distribution-Free Predictive Inference for Regression. *Journal of the American Statistical Association*.
- Barber, R. F., Candès, E. J., Ramdas, A. & Tibshirani, R. J. (2023). Conformal prediction beyond exchangeability. *Annals of Statistics*.
- Künsch, H. R. (1989). The jackknife and the bootstrap for general stationary observations. *Annals of Statistics*.
- Law, A. M. *Simulation Modeling and Analysis*. McGraw-Hill.
