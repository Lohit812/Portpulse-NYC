# 2023 expansion and chronological holdout: results (protocol §10)

**Run 2026-11-12.** The plan was registered in commit `4543b5f` before any of these days was downloaded. Sensitivity S1
was added in `6f07b35`, after the first block day was downloaded but before any block was processed. Frozen geofence
v0.4.0-enc, frozen detector, frozen 2024 stop clusters (sha256 checked), frozen tier rules and the frozen E&C rule
were all used as they were. No October date was used, and the pilot window (13–15 June) was excluded.

**Nothing here is verified.**
* Rows are visits that the USACE inventory supports as **container ships (ICST 310)**.
* The target is the **AIS-inferred** pre-terminal elapsed time. It is not a verified event time and not berth
  waiting.
* No vessel became `verified_container`, and the strict `real_modeling_gate()` was not touched.

## 1. Data

* 35 MarineCadastre 2023 daily files: five blocks of 7 days. Their sha256 are in `MANIFEST.sha256`.
* 290.1 M nationwide rows; 8.60 M inside the bounding box.
* Four files contained an unescaped quote. The counted fallback rejected 3 malformed rows in total.
* No day was missing.

| Block | Days | Role | Polygon visits | Terminal visits | Government container visits (measured) | Modelling rows (= vessels) |
|---|---|---|---|---|---|---|
| B1 | 17–23 Jan | fit | 1,985 | 131 | 45 | 36 |
| B2 | 14–20 Mar | fit | 1,911 | 126 | 46 | 33 |
| B3 | 9–15 May | fit | 2,831 | 131 | 45 | 31 |
| B4 | 15–21 Aug | calibration | 2,985 | 141 | 49 | 36 |
| B5 | 14–20 Nov | **test** | 2,314 | 139 | 43 | 33 |

Government-container visits that failed eligibility, per block:
* entry not observed: 3–10;
* no terminal arrival: 2–6;
* interval wider than 30 min: B2 only, 5 visits.

In total there are 169 modelling rows from 143 vessels. Only 7 of the 33 test vessels also appear in fit.

## 2. Descriptive results per block (§10.2)

| Block | Both tiers | Government only | Proxy only | Cross-year stability (within 250 m / same label / container episodes in frozen container cluster) | First-call arrivals matched within 30 min by both detectors | Government-tier elapsed median (n) | Complete dwell median (n) | Anchorage visits |
|---|---|---|---|---|---|---|---|---|
| B1 | 37 | 1 | 7 | 59 % / 92 % / 76 % | 37 / 37 | 2.24 h (36) | 30.2 h (31) | 0 |
| B2 | 40 | 2 | 2 | 67 % / 90 % / 84 % | 39 / 42 | 2.30 h (38) | 22.8 h (27) | 3 |
| B3 | 37 | 2 | 8 | 59 % / 88 % / 87 % | 38 / 39 | 2.31 h (31) | 27.0 h (24) | 0 |
| B4 | 40 | 3 | 4 | 61 % / 93 % / 84 % | 42 / 43 | 2.30 h (36) | 21.3 h (28) | 0 |
| B5 | 38 | 1 | 3 | 69 % / 92 % / 90 % | 39 / 39 | 2.28 h (33) | 22.3 h (29) | 1 |

"Both tiers" and the next two columns count terminal visits. The dwell column covers complete stays in the 4–120 h
range.

* **Tiers.** Across 35 days the AIS proxy rule and the government type agree on 192 terminal visits. The proxy admits
  24 visits the government lists as other types, and misses 9 government container visits.
* **Cross-year stability, including season.** It is lower over seven-day winter–autumn blocks than in the June pilot.
  * The share of all clusters near a 2024 cluster is 59–69 %, against 72 % in June 2023 and 81 % within 2024.
  * Labels still agree 88–93 % of the time.
  * 76–90 % of container-terminal episodes fall in a frozen container cluster.
* **Detector agreement.** At each visit's first terminal call, 195 of 200 arrivals agree within 30 min.
  * The per-arrival \|p90\| in the block summaries is larger: 2.8 min in B5, but 386–409 min in B2/B4.
  * That figure includes later calls of multi-call visits, which the loose matching window pairs with stop episodes
    that started hours earlier or later.
  * This is a consistency check, not accuracy.
* **Elapsed time.** The government-tier median stays at 2.24–2.31 h in every season. Three of the 169 modelling rows
  (4 of 228 government-tier visits) had an anchorage episode. Elapsed time is still almost entirely transit.
* **E&C aggregate context.**
  * 201 ICST-310 entrances were filed at port 398 on the block days. 196 of their IMOs were broadcast in the clipped
    AIS; 191 are on a government-tier visit.
  * The E&C day and the AIS terminal day can differ, and entrances made shortly before a block are matched into it
    through the ±3-day window.

## 3. Chronological holdout (§10.3–10.8)

**Gate (§10.7): open.** Fit has 100 rows (≥80), calibration 36 (≥20), and test 33 rows from 33 vessels (≥30 / ≥15).
Only the frozen terminal oracle failed the availability audit, and it was excluded as declared. The 17 features used
are:
* AIS length;
* hour sin/cos and day of week;
* arrivals in the last 3/6/12/24 h;
* the interval since the last arrival;
* anchorage, in-harbour and berth counts (total and per terminal).

**Selection on fit only.** The three expanding folds have 25/50/75 training rows. Ridge chose alpha 100. LightGBM chose
`num_leaves 6, learning_rate 0.0187, n_estimators 500, min_child_samples 30`.

**Target.** The test median is 2.28 h, against 2.28 h in fit. Spread differs: fit and calibration have tails up to
7.7 h and 6.1 h, while the test tail stops at 2.98 h.

**Test, scored once (B5, 14–20 Nov 2023, n = 33):**

| Model | MAE (h) | Median AE | RMSE | p90 AE | MAE − MAE[A], 95 % CI (vessel bootstrap) | Beats median? |
|---|---|---|---|---|---|---|
| A global median | **0.246** | 0.189 | 0.321 | 0.585 | — | — |
| B length-band median | 0.243 | 0.207 | 0.313 | 0.572 | −0.003 [−0.032, +0.025] | no |
| C ridge | 0.265 | 0.222 | 0.322 | 0.545 | +0.019 [−0.024, +0.062] | no |
| D HistGradientBoosting | 0.406 | 0.324 | 0.511 | 0.820 | +0.160 [+0.041, +0.279] | no (significantly worse) |
| E LightGBM | 0.297 | 0.276 | 0.373 | 0.605 | +0.051 [−0.038, +0.134] | no |

* MAE against the target's lower and upper bounds differs from MAE against the point estimate by at most 0.01 h.
  Event-time interval width does not drive these results.
* **90 % conformal intervals, calibrated on B4:**

  | Model | Log residuals (primary) | Hours residuals |
  |---|---|---|
  | E LightGBM | coverage 97 %, median width 1.70 h | coverage 91 %, width 1.35 h |
  | A global median | coverage 94 %, width 1.41 h | coverage 88 %, width 1.26 h |

  The calibration block has a longer tail than the test block, so the intervals are conservative here.
* **Sensitivity S1** (visits with implied-speed flags removed): 0 rows were flagged. The results are therefore
  identical.

**Conclusion under the pre-registered rule.** No model beats the global median. LightGBM and ridge are no better than
the median, and gradient boosting is worse. With the features knowable at entry, the AIS-inferred transit time from
the COLREGS line to a container terminal is about 2.3 h. The data show no predictable structure beyond that. The test
MAE is about 15 minutes.

This is a statement about a public proxy over 35 days. It says nothing about berth waiting, which almost never
occurred, or about operational delay.

## 4. Files

| What | Where |
|---|---|
| Block outputs | `B1..B5/proxy/`: tier membership, cross-tabs, measurements per tier, stop episodes, summaries |
| Block pipeline tables | `B*/tables/` |
| Modelling | `model/`: modelling table, feature audit, `primary/` and `S1_no_implied_speed_flags/` (predictions, metrics, bootstrap, coverage, cv), `expansion_model_summary.json` |
