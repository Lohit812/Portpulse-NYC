# Research limitations (all tracks), 2026-11-12

## Evidence and identity
* **0 independently verified container vessels.** The strict track needs registry captures and a named reviewer.
* The proxy tier `probable_container_terminal_caller` rests on **AIS self-declaration** (type 70–79, length) and
  behaviour. AIS type 70–79 covers all cargo ships. A pre-screen found a general-cargo ship declaring 70 that
  stopped in a "container" zone.
* `government_supported_container` (USACE E&C, ICST 310) exists for **2023 only** (no 2024 release). It is computed
  for the three-day 2023 pilot (28 vessels, 29 visits). The MMSI→IMO link still comes from the vessel's own AIS
  broadcast. E&C covers foreign-trade calls only, so domestic and Jones Act container services can be missing. Its
  dates are calendar days of a CBP filing, so the ±3-day window cannot tell two calls a few days apart apart. It
  supports the vessel **type**, not any event time.
* The two tiers disagree on 7 of 87 2023 terminal visits. The proxy tier admits ships the government lists as bulk,
  Ro/Ro or general cargo, and it misses government-listed container ships that declare AIS type 0, are under 150 m,
  had no seaward crossing, or stopped under 2 h.
* Historical identity: several vessels changed MMSI, flag or name around 2024. Current-state sources do not prove a
  past link.

## Events and geography
* Geofence v0.4.0 is unreviewed. Its berth zones are 250 m buffers around charted berths or quay lines, not surveyed
  berth polygons. Zone `other_0QFR` is a ship-repair facility. Some charted berths are uncovered (Elizabeth 72/74,
  Port Newark 32–36/63).
* Terminal dwell is not a measured berth time. After the duplicate-row correction (protocol §9), its median moves
  within about 17–24 h across the polygon grid and 11–20 h across the cluster grid. The first report of "highly
  sensitive" was largely an artefact. Split stays in multi-call visits still shorten the first-call dwell.
* Detector agreement is a consistency check. Both detectors read the same AIS with similar thresholds.
* Event intervals reflect AIS sampling only. They do not cover positional error, receiver gaps longer than the AIS
  record shows, or the difference between "stopped in zone" and "all fast".
* Only the COLREGS-line entry definition (and an any-edge alternative) was analysed. No other documented boundary was
  added, because a boundary is not drawn from memory.

## Sampling and periods
* Nine days of 2024 AIS in three three-day windows, plus 38 days of 2023: the pilot and five 7-day blocks (§10). Stays longer than the remaining window are truncated, so dwell is
  biased low. Recent-arrival counts in the first 24 h of a window are left-censored and flagged.
* No anchorage call by a proxy-tier or government-container vessel occurred in the nine proxy-track days (2024 and
  2023). Waiting is therefore not observed at all.
* 2024 June windows are summer weekdays only. Seasonality and weekly patterns are unknown.
* The 2023 data are five weeks plus the pilot, one per season, not a sample of the year.
  * The test is one November week (33 visits, 33 vessels), so bootstrap CIs are wide.
  * Cross-year cluster stability is lower over these blocks (59–69 % of clusters near a 2024 cluster) than in June.

## Leakage and lineage
* The §10 features were rebuilt from AIS truncated at each prediction time: 0 of 2,873 values differ. The
  whole-window static path in the §10 code is a latent risk, shown inactive for these data. New work uses
  `static_as_of`.
* Gate staleness is detected only for artifacts covered by the lineage records (ingest, quality, cohort, events). Files
  produced outside the pipeline (e.g. proxy-track reports) are not part of the strict gate and carry no evidence status.

## Target and outcomes
* Pre-terminal elapsed time measures pilotage transit (~17.6 nm at ~7.7 kn). Waiting, where it occurs, is mostly
  seaward of the COLREGS entry line, before the target starts. See `reports/research/target_feasibility/`.
* Terminal dwell needs long continuous windows. The detector's memory use (~2 GB per week of NY/NJ AIS) caps one run at
  about 14 days, and the pre-registered dwell experiment's gate closed on training size (67 < 80 complete stays).
* The E1–E3 dwell evaluation period (2023-11-27..12-24) has been described, so it is no longer unseen.

## Validation
* No independent operational records (berth logs, pilot boarding, VTS). **No accuracy figure exists or is claimed.**
* One compatible official comparison, and it concerns the government inventory, not AIS events: BTS's 2023 NY/NJ
  container-vessel calls (2,253.5) equal the value computed here from the E&C file. The NY/NJ berthing-time page
  is a non-tabular story and could not be read. Every dwell comparison is national or period-mismatched (context
  only).
* 0 human reviews.

## Modelling and simulation
* The proxy holdout (§10) models the AIS-inferred elapsed time of government-type-supported container visits, not
  verified events. No model beat the global median.
  * The target is almost pure transit: test IQR about 0.4 h, and only 3 of 169 rows had an anchorage episode.
  * Weather, schedules, pilot availability and tidal windows were not available as features.
  * A null result here does not show that waiting is unpredictable; waiting was barely observed.
* No real-data model was trained. The gate requires ≥30 verified vessels, ≥100 validated visits, double review and
  independent confirmation. The proxy tier is too small for a chronological holdout in any case.
* Synthetic results (LightGBM not beating the median baseline on test MAE; 90 % intervals covering 64 %; exploratory
  smoothing and capacity scenarios) describe fictional data only.
* The SimPy model is exploratory. Service times and berth counts have no independent support, so simulated reductions
  are not observed improvements.

## Interpretation
* Pre-terminal elapsed time is an AIS-inferred interval from a defined line to a defined zone. It is not berth waiting,
  not congestion and not delay. Observed simultaneous occupancy and arrival counts are descriptive.
* The terminal is an outcome or diagnostic and is not used as an ordinary prediction feature.
