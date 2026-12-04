# Why AIS-inferred pre-terminal elapsed time is ~2.3 h, and what it can and cannot support (Task 3)

**Scope.** This analysis is descriptive. Nothing was fitted, tuned or re-scored, and all definitions are frozen
(geofence v0.4.0-enc, detector, tier and E&C rules).
* Data: the 2023 pilot (13–15 June) and the five §10 blocks (35 days).
* Population: every visit in the `government_supported_container` tier (USACE E&C, ICST 310): **257 visits**.
* Script and files: `scripts/analyse_target_feasibility.py`; per-visit table, eligibility flow, long-tail list and
  `target_feasibility_summary.json` in this folder.

## 1. Who is in the target, and who is excluded

The frozen eligibility rules were applied with the strict vessel-status rule set aside.

| Outcome of eligibility | Visits | Share |
|---|---|---|
| eligible (seaward entry, arrival observed, both intervals ≤ 30 min) | 188 | 73.2 % |
| entry not observed (already inside at window start, or entry not seen) | 44 | 17.1 % |
| no terminal arrival detected | 19 | 7.4 % |
| entry interval too wide (> 30 min) | 4 | 1.6 % |
| arrival interval too wide | 2 | 0.8 % |
| arrival censored at window end, arrival start not observed, closure-edge entry | 0 | 0 % |

The 188 eligible visits come from 151 vessels. Exclusion is mostly about **observation**, not behaviour: 17 % of
visits had no observed entry, largely because the ship was already in the harbour when the window began.

Two of the 188 eligible visits are artefacts. Both are pilot visits of one MMSI that two transmitters share (see
§10.9). One of them has the 0-hour elapsed time. The §10 modelling rows contain no such visit, and S1 removed 0 rows.

## 2. The target is tight because it measures transit

| Quantity (188 eligible visits) | Value |
|---|---|
| median | **2.28 h** |
| IQR | 2.04–2.49 h (0.45 h wide) |
| p10 / p90 | 1.85 / 2.73 h |
| mean (SD) | 2.33 (0.67) h |
| maximum | 7.73 h |
| visits over 3 h / 4 h / 6 h | 6 / 3 / 2 (3.2 % / 1.6 % / 1.1 %) |

**Transit decomposition** (along-track AIS distance between the entry crossing and the terminal arrival):
* Distance: median **17.6 nm** (IQR 17.0–18.5). The maximum is 19.4 nm, so no visit wandered.
* Mean speed: median **7.7 kn** (IQR 7.1–8.3). That is pilotage and channel speed.
* Elapsed time is therefore essentially distance ÷ harbour speed.
* Track length alone explains R² = 0.21 of the variance, and terminal alone R² = 0.16.
* Median elapsed time by terminal:

  | Terminal | Median elapsed | Visits |
  |---|---|---|
  | Newark/Elizabeth | 2.38 h | 151 |
  | Howland Hook | 2.14 h | 17 |
  | Bayonne | 1.69 h | 12 |
  | Red Hook | 1.48 h | 8 |

The remaining spread is ±15–20 minutes of speed variation inside a compulsory-pilotage channel.

**The long tail** (6 visits over 3 h) was explained case by case (`long_tail_visits.csv`):

| Explanation | Visits | Elapsed |
|---|---|---|
| in-harbour anchorage episode | 2 | 5.65 h, 7.73 h (both B2) |
| stationary outside the anchorage polygons | 1 | 6.09 h (B4) |
| slow but continuous transit | 3 | 3.0–3.5 h |

## 3. Anchorage inside the harbour is rare for container ships

* **4 of 257** government-container visits (1.6 %) entered a harbour anchorage state. Three of them are eligible,
  with elapsed times of 2.47 h, 5.65 h and 7.73 h.
* The detector's anchorage states are held overwhelmingly by other traffic:

  | Category | Vessels in an anchorage state |
  |---|---|
  | other or unknown AIS types (tugs, barges, service craft) | 381 |
  | tankers (AIS 80–89) | 109 |
  | other cargo ≥ 150 m | 14 |
  | government-container | 4 |

## 4. Waiting that the target cannot see: seaward of the entry line

The target starts at the COLREGS line (Sandy Hook–Rockaway Point). The 24 hours before each eligible entry were
examined in the part of the clip box that lies seaward of that line.

* **8 of the 186 genuine eligible visits (4.3 %)** were stationary there for **9.6–21.7 h**:
  * all in B1–B4 (none in the test block B5);
  * all at 40.48–40.51 N, 73.59–73.71 W, offshore of the harbour entrance;
  * no implied-speed flags (S1), so not MMSI artefacts.
* Each of these ships then needed an ordinary **1.96–2.42 h** to reach its berth.

This is an undercount. The clip box ends at 73.55 W, only a few miles east of these positions, and the look-back
is 24 h, so longer or further-offshore waiting is not seen.

**Conclusion.** Where container ships waited in these weeks, they waited **before** the target begins. The
elapsed-time target is blind to waiting by construction.

## 5. Event uncertainty is not what limits variation

| Interval (eligible visits) | Median | p90 | Maximum |
|---|---|---|---|
| entry | 1.15 min | 1.18 min | 6.2 min |
| arrival | 1.17 min | 1.18 min | 3.2 min |
| elapsed-time bounds width | 2.3 min | — | 7.3 min |

The median bounds width is 5.8 % of the target's SD. AIS sampling resolution therefore neither creates nor hides
the variation.

These intervals describe sampling only. Whether "stopped in a 250 m berth zone" coincides with "all fast" has not
been checked against any operational record. No accuracy figure exists.

## 6. Does the study support claims about congestion?

**No.**
* The target measures pilotage transit from the entry line to the berth.
* In-harbour anchorage by container ships occurred in 1.6 % of visits.
* The waiting that does occur happens seaward of the line, where the target cannot see it.
* There are no operational records (berth schedules, pilot orders, terminal congestion reports) to identify why any
  ship waited, and nothing here identifies a cause.
* The null result of the §10 holdout (no model beats the median) fits this picture: a tightly controlled transit
  has little predictable variation from the features knowable at entry. **It is not evidence that congestion is
  unpredictable**, because congestion is essentially absent from the target.

### What would be needed to study waiting

* A pre-registered **approach-area start**: for example, the first stationary report in the offshore anchorage
  grounds, or the first report within a fixed radius of the entrance. This would be a new event-definition version,
  evaluated on unused data.
* A clip box extending further offshore.
* Periods with known queues, selected by a pre-registered rule.
* Independent records before any claim about delay or its causes.
