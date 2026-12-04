# Results summary (v1.0)

Every real-data number here is **AIS-inferred**. "Container" means **government-supported type** (USACE E&C 2023,
ICST 310), not a fully verified identity: 0 vessels meet that rule. No event time is independently corroborated.

## A. Reconstruction (real AIS 2023–2024)

| Measure | Value | Tier / status |
|---|---|---|
| Plausible-interval width of entry and arrival events | median ≈ 1.15 min | AIS-reconstructed event (sampling only) |
| Polygon vs stop-cluster detector, first terminal calls (2023) | 195 / 200 within 30 min | consistency check, not accuracy |
| Container-terminal stops falling in clusters frozen on June 2024 | 76–96 % per window | consistency check |
| AIS proxy tier vs government type (38 days of 2023) | 215 visits in both; 13 missed; 27 non-container admitted | type agreement, not accuracy |
| BTS 2023 NY/NJ container calls reproduced from the E&C file | 2,253.5 = 2,253.5 | aggregate check of the inventory reading |

## B. Pre-terminal elapsed time (harbour entry → terminal)

| Measure | Value |
|---|---|
| Median (IQR) | **2.28 h** (2.04–2.49) over 188 eligible container visits |
| Along-track distance, mean speed | 17.6 nm, 7.7 kn: pilotage transit |
| Container visits with an in-harbour anchorage | 4 / 257 (1.6 %) |
| Pre-registered holdout test (14–20 Nov 2023, 33 visits) | Median baseline MAE **0.246 h**; LightGBM 0.297; ridge 0.265; length-band median 0.243; HistGB 0.406 |
| Decision | **No learned model beats the median** (95 % vessel-bootstrap CI) |
| Leakage audit (truncated rebuild) | 0 / 2,873 feature values differ |

## C. Terminal dwell and anchorage activity

| Measure | Value |
|---|---|
| Kaplan–Meier median dwell, 7 windows | 22.8–29.1 h |
| Bias of the naive complete-stay median in 7-day blocks | up to −6 h (e.g. 17.6 h vs KM 23.4 h) |
| New evaluation window (2023-11-29..12-19 arrivals), 110 complete stays | median 26.2 h, IQR 16.3–37.9 h |
| Median dwell by terminal (same window) | Newark/Elizabeth 28.5 h; Howland Hook 12.2 h; Red Hook 20.8 h; Bayonne 67.8 h (n = 5) |
| Dwell prediction | **not performed**: pre-registered gate closed (67 < 80 complete training stays) |
| Container ships in a harbour anchorage | 0–18.5 % of hours per window (highest mid-December) |
| Offshore stops ≥ 6 h before entry (exploratory) | 4.7 % of entries (Jan–Aug blocks), 9.2 % (late Nov–Dec) |

## Simulation

Exploratory, on synthetic assumptions. It establishes no actual operational improvement.
