# PortPulse NYC: public-data proxy track, feasibility report (2026-11-12, revised after the 2023 pilot and expansion)

**Scope.** This is a second research track built only from public data. It sits beside the strict verification track
and never feeds it.
* The protocol was pre-declared before any result was computed (`docs/public_proxy_protocol.md`, commit `5ee6d5d`).
  The 2023 pilot window was registered in §8 before its AIS was downloaded.
* §9 records the implementation notes and one bug correction found while running it.
* Frozen synthetic results are unchanged. The October 2024 window was not used.
* Every grid cell is preserved: 2024 in `reports/research/proxy_track/`, 2023 in `reports/research/pilot_2023/`.

**Update: the 2023 expansion is done** (protocol §10: five pre-registered 7-day blocks, 35 days; results in
`reports/research/expansion_2023/expansion_2023_report.md`). It is summarised in §5 and §6 below.

**Update 2026-11-13:** see `research_validity_review_2026-11-13.md` in this folder. It covers the leakage audit,
lineage, target feasibility, and terminal dwell with a new evaluation period. The recommendation there supersedes §7
below.

**No vessel was promoted to `verified_container`.** The strict cohort for 2023 has 0 verified vessels, as for 2024.

## 1. Sources (all four hosts reachable since the user allowed them)

| Source | Obtained | What was confirmed | Used for |
|---|---|---|---|
| USACE Vessel Entrances & Clearances 2023 (NDC library 5c8077e4-…; data dictionary c939a53a-…) | `Entrances_Clearances_2023.xlsx`, sha256 `1605e49d…`; dictionary PDF | Sheets: "2023 Inbound" (TYPEDOC 0, 82,343 rows) and "2023 Outbound" (TYPEDOC 1, 83,340 rows). `ECDATE` is mmydd (day only, single-digit year). Port **398** = Port Authority of NY & NJ. **ICST 310** container: 2,199 entrances / 2,204 clearances. **338** Ro/Ro container: 52 / 52. IMO present on every port-398 row. **No 2024 release exists** (1997–2023 listed). | Government vessel-type tier (2023) |
| MarineCadastre 2023 daily AIS (coast.noaa.gov) | AIS_2023_06_13/14/15.zip (sha256 in `configs/data_sources.yml`) | Legacy CamelCase layout, CRLF line endings. 06-13 has one unescaped quote: parsed with a counted fallback, 0 rows rejected. 781,242 rows in the bounding box. | 2023 pilot |
| BTS PPFS technical documentation | read | Dwell = first to last stationary AIS report in a terminal geofence. Container calls 4–120 h, ≥2 h per call. USACE inventory matched by IMO; ICST codes. | Method basis |
| BTS data portal: nfsh-p62e (monthly top-25 container dwell, 2019 – Jun 2023) | CSV, 54 rows | National mean only, no port column. June 2023 = **27 h**. | Context |
| BTS data portal: 5rpz-kgm9 (Port Data) | CSV, 8,386 rows | Port 398, 2023, container vessel calls = **2,253.5** | Compatible check of the E&C reading |
| BTS "Vessel Berthing Times" (data.transportation.gov 4kd6-2t87 → data.bts.gov) | metadata only | A non-tabular *story*: row requests are refused, and its embedded views have no public metadata | Not usable: no per-port value without transcribing a chart |
| CBP CF-1400/1401 | not attempted | — | Only remaining public route to 2024 government type evidence |

## 2. What was built or changed this round

* **USACE E&C adapter, now on the real schema.** It reads both sheets and takes their kind from TYPEDOC. It parses
  mmydd with an explicitly supplied year, checking the year digit on every row. It refuses mixed date formats and
  sheets that mix TYPEDOC values. The default port is 398. Provenance is the file sha256 plus sheet and row.
  13 tests use fabricated rows laid out like the real file.
* **2023 configuration and pilot script.** The script uses `configs/research_2023.yaml` and
  `scripts/run_pilot_2023.py`. It checks the frozen 2024 clusters against their recorded sha256 before using them.
* **Clip robustness.** A strict CSV parse is tried first. If it fails, the clip re-reads the file with quoting
  disabled. Rows with the wrong field count are rejected, counted, and recorded in provenance; they are never
  truncated.
* **Observation reader.** It now accepts both the legacy CamelCase and the snake_case MarineCadastre layouts.
* **Bug fix with re-run (protocol §9).** Multi-call visits had been duplicated in the 2024 proxy track. Corrected 2024
  figures are below; the superseded ones remain in git history.
* **BTS benchmark.** It now reads the downloaded BTS files and checks the E&C reading against BTS's call count.

## 3. Results

### 3.1 2023 pilot (2023-06-13..15; everything frozen)

**Polygon visits.** There are 1,542 polygon visits; 87 reached a terminal zone. Of those 87, 76 broadcast a single
valid IMO, 10 broadcast none, and 1 broadcast an invalid or second value.

**E&C match, for the 87 terminal visits:**
* 31 matched on IMO + port 398 + date;
* 44 have an IMO absent from the 2023 E&C file (mostly tugs, barges and domestic traffic);
* 11 have no reliable identifier;
* 1 is in the inventory but had no NY/NJ call within ±3 days, so it is not promoted.

**Tier membership, terminal visits** (`crosstab_tiers_terminal_visits.csv`):

| USACE type ↓ / AIS proxy tier → | probable_container_terminal_caller | not in proxy tier | total |
|---|---|---|---|
| government_supported_container (ICST 310) | **23** | 4 | 27 |
| government_supported_roro_container (338) | 1 | 0 | 1 |
| government_supported_non_container | 1 | 2 | 3 |
| not government supported | 1 | 55 | 56 |
| total | 26 | 61 | 87 |

By vessel: 22 vessels are in both tiers, 4 only in the government tier and 3 only in the proxy tier.

**Why the tiers disagree.** All 7 disagreements were inspected:
* 3 proxy-tier visits are government-listed as other types: one bulk carrier (ICST 229, inventory only, no call in
  the window), one "other Ro/Ro cargo" (333) and one Ro/Ro container (338). All declared AIS type 70–71 at
  Newark/Elizabeth.
* 4 government container visits miss the proxy tier:
  * one declared AIS type 0;
  * one is 120 m long;
  * one had no seaward crossing in the window;
  * one stopped under 2 h.

So, against the government type, the proxy rule admits about 1 non-310 visit in 9 (3/26) and misses about 1 in 7
(4/27). This is **type agreement on one three-day window, not an accuracy estimate.**

**Cross-year stability.** Frozen 2024 clusters were applied to 2023, and 2023 was clustered independently:
* 72 % of the 182 independent 2023 clusters lie within 250 m of a 2024 cluster (2024 → 2024: 81 %);
* the nearest cluster has the same label in 95 % of cases;
* 84 % of 2023 episodes fall in a frozen cluster;
* **96 % of 2023 container-terminal episodes** fall in a frozen container-terminal cluster.

**Polygon vs stop-cluster detector** (same AIS, so a consistency check, not accuracy):

| Population | Polygon arrivals | Matched | Polygon only | Cluster only | Start difference median; \|p90\| |
|---|---|---|---|---|---|
| government_supported_container | 29 | 29 | 0 | 11 | 0.0 min; 1.7 min |
| probable_container_terminal_caller | 28 | 28 | 0 | 11 | 0.0 min; 1.7 min |
| all cargo ≥150 m | 30 | 30 | 0 | 13 | 0.0 min; 1.7 min |

**Proxy measurements by tier** (AIS-inferred; separate samples; event times not verified):

| Tier (2023) | Vessels / visits | Seaward-entry elapsed: n, median (IQR) | Complete dwell 4–120 h: n, median (mean) | With anchorage |
|---|---|---|---|---|
| government_supported_container | 28 / 29 | 20, 2.26 h (1.95–2.49) | 12, 19.4 h (22.2) | 0 |
| probable_container_terminal_caller | 25 / 26 | 19, 2.32 h (1.95–2.62) | 13, 19.2 h (21.8) | 0 |
| government_supported_roro_container | 1 / 1 | 1, 13.6 h | 1, 17.0 h | 0 |
| government_supported_non_container | 21 / 24 | 2, 2.67 h | 2, 11.3 h | 7 |

The two container tiers give practically the same elapsed time and dwell. That is expected, since they share 23
visits. The elapsed time is again **transit**, from the COLREGS line to the berth: no container-tier vessel anchored.
Event intervals are narrow at ~1-min sampling (entry and arrival median width 1.15 min). One entry interval is 99 min
wide because of an AIS gap; it is carried as an interval, not hidden.

**Aggregate context from E&C (not event accuracy).** On 2023-06-13..15, port 398 recorded:
* **19 ICST-310 entrances**: all 19 IMOs were broadcast in the clipped AIS and appear on a polygon visit; 16 are on a
  proxy-tier visit and 19 on a government-tier visit;
* 20 ICST-310 clearances: likewise 20 / 20, with 17 on a proxy-tier visit.

AIS shows 27 government-tier terminal arrivals in the same days. The counts differ because a CBP entrance is a
port-level filing: one call can visit several terminals, and calls that entered before 13 June still arrive at terminals
inside the window.

### 3.2 2024 proxy track (corrected re-run)

**Unchanged by the fix:**
* 178 frozen clusters (sha256 unchanged);
* within-2024 stability: 81 % / 95 % / 88 % / 90 %;
* all development-window figures.

**Corrected** (development / stability; earlier stability values in brackets):
* proxy tier: 22 vessels / 22 visits; 25 vessels / **25** visits [34];
* detector agreement in the tier: 22/22 matched, \|p90\| 2.6 min; **28/28**, **2.8 min** [34/34, 4.2 min];
* elapsed median: 2.39 h (IQR 2.28–2.57, n = 17); 2.38 h (2.21–2.62, n = 21);
* complete-stay dwell, 4–120 h: median 21.1 h (n = 8); 27.9 h (n = 10);
* observed simultaneous occupancy at arrival, mean: 3.4; 4.1 [6.4].

**Sensitivity, corrected.**
* The elapsed median stays within **2.30–2.44 h** in every polygon-grid cell of both windows: geofence version,
  speed, minimum dwell, interval limit, entry definition and downsampling.
* Terminal dwell is **more stable than first reported**: 17–24 h across the polygon grid, and 11–20 h for the
  cluster detector's dwell. The earlier "6.8 h / 1.2 h under geofence v0.3.0" and "≈1 h with a 30-min minimum"
  findings were mostly duplicated rows of split stays.
* Stricter cluster settings still lose matches (minimum dwell 240 min: 17/22 and 20/28; eps 150 m with min_samples
  3: 15/22 and 14/28).
* 10-min downsampling widens start differences (\|p90\| 8.7 / 9.8 min).

### 3.3 BTS comparisons (`reports/research/proxy_track/bts_benchmark.json`)

| Benchmark | Compatibility | Result |
|---|---|---|
| NY/NJ container vessel calls 2023 (BTS 5rpz-kgm9) vs (entrances + clearances)/2 of ICST 310 + 338 in the E&C file | **compatible** on all four dimensions | **exact: 2,253.5 = 2,253.5.** This confirms the government-inventory reading. It is not an AIS check. |
| Same, scaled to 3 days (18.5) vs 27 AIS government-tier terminal arrivals | context only: definition and period differ | — |
| Top-25 national container dwell, June 2023 (27 h) vs 2023 government-tier dwell (median 19.4 h, mean 22.2 h, n = 12) | context only: national, three days of the month | — |
| Top-25 national dwell 2019 (28.2 h) vs 2024 proxy dwell | context only | — |
| NY/NJ berthing time 2024 | not available: published only as a non-tabular story | — |

Our dwell is lower than the national figures. That is the expected direction: three-day windows truncate long stays,
and the samples are small. Pre-terminal elapsed time was never compared with any berth or dwell statistic.

## 4. Evidence categories reached

| Category | Status |
|---|---|
| synthetic_ground_truth_validated | yes, synthetic only (frozen demo) |
| ais_method_agreement_checked | **yes**: 2024 (two windows) and 2023 |
| government_inventory_type_supported | **yes, 2023 only**: 28 vessels / 29 visits in the pilot; supports vessel type, not event times |
| externally_aggregate_benchmarked | **partly**: the E&C reading reproduces BTS's NY/NJ 2023 call count exactly; no compatible dwell or elapsed-time benchmark |
| ais_manually_reviewed | no: 0 human reviews |
| independently_event_time_corroborated | no: 0 operational records |
| verified_container (strict two-source rule) | no: 0 vessels |

## 5. ML and simulation

**Strict track.** No model was trained: the gate is closed (0 verified vessels, 0 reviewed visits).

**Proxy experiment (protocol §10).** The population is `government_supported_container` visits.
* Splits: fit 100 rows (Jan, Mar, May), calibration 36 (Aug), test 33 visits from 33 vessels (14–20 Nov), scored once.
  The pre-declared gate opened.
* No model beat the global median under the pre-registered rule (95 % vessel-bootstrap CI of the MAE difference
  below 0).

| Model | Test MAE (h) | MAE − MAE[A], 95 % CI |
|---|---|---|
| A global median | 0.246 | — |
| B length-band median | 0.243 | −0.003 [−0.032, +0.025] |
| C ridge | 0.265 | +0.019 [−0.024, +0.062] |
| E LightGBM | 0.297 | +0.051 [−0.038, +0.134] |
| D HistGradientBoosting | 0.406 | significantly worse |

* 90 % conformal intervals: LightGBM 97 % coverage, median width 1.7 h; median baseline 94 %, width 1.4 h.
* The pre-declared sensitivity S1 removed 0 rows.

**Simulation.** It stays exploratory and synthetic.

## 6. Answer: what can PortPulse reliably estimate from publicly available data?

### Supported (with stated uncertainty)

* **Event timing from AIS.** Each AIS-tracked vessel's crossing of the documented harbour-entry line, its arrival in
  a charted container-terminal area, and its departure, each as an explicit interval (about 1 min wide at
  MarineCadastre sampling; wider across gaps, and flagged).
* **Detector consistency.** Two independent detectors reproduce those arrivals within about 2–3 min (\|p90\|), in
  2024 and in 2023.
* **Geographic stability.** Stop locations, and especially container-terminal stops (90–96 %), are stable between
  periods and across years.
* **Vessel type, for 2023.** For vessels that broadcast a valid IMO, the government inventory supports that a vessel
  is a container ship (ICST 310), as BTS does. Over 38 days (pilot plus expansion), the AIS self-declared proxy
  agrees on 215 government-container terminal visits. It misses 13, and admits 27 visits the government lists as
  other types.
* **The transit component of pre-terminal elapsed time.** About 2.2–2.4 h. That holds:
  * in every 2023 season block (2.24–2.31 h) and in June 2024;
  * under every pre-declared analysis choice tested;
  * in both container tiers.

  A global median predicts a held-out November week with MAE about 15 min. Ridge, gradient boosting and LightGBM add
  nothing, so there is no evidence of predictable structure beyond the median from features known at entry.
* **Descriptive counts.** Arrivals per terminal and observed simultaneous occupancy are reproducible from AIS.
* **Government call counts.** BTS's NY/NJ container call count can be reproduced exactly from the USACE file.

### Unsupported without independent operational records or further evidence

* **Accuracy of any event time.** No berth logs, pilot or VTS records exist here. **No accuracy figure is claimed.**
  Detector agreement and government type support are not accuracy.
* **Container-ship status for 2024**, or for any vessel without a valid AIS IMO. No 2024 E&C release exists, and the
  strict two-source rule is still unmet: 0 `verified_container` vessels.
* **Terminal dwell as measured berth occupancy.** It is AIS stationary time in 250 m zones, truncated by three-day
  windows, with no compatible NY/NJ benchmark.
* **Waiting or congestion.** No container-tier vessel anchored in nine days. Elapsed time here is transit, and
  causality would need operational data.
* **Predictive skill beyond a median** for the proxy target, and any **real-data predictive performance** on verified
  events. The holdout shows no model beating the median.
* Any simulated operational improvement.

## 7. What would move this forward

1. **Operational records** (berth logs, pilot boarding, VTS) and human review. These are the only route to an accuracy
   statement, and to the strict track's verified cohort.
2. **A target with variance worth predicting.** Waiting episodes (anchorage) occurred in 4 of 228 government-tier
   visits. A study of waiting would need periods with congestion (e.g. 2021–22, if a government type source exists
   for them; E&C lists 1997–2023), selected by a pre-registered rule.
3. **2024 government type evidence** (CBP CF-1400/1401), and a compatible NY/NJ dwell benchmark.
