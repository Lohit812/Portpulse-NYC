# Terminal dwell and anchorage occupancy as outcomes (Task 4, protocol §11)

The plan was registered in commit `7109bf0` before any day of the new window was downloaded. All definitions are
frozen. The §10 test block B5 was not used, and no §10 output was re-scored.

**Labels for every number below:**
* Rows are `government_supported_container` visits (USACE ICST 310).
* Dwell is AIS-inferred stationary time in a 250 m charted-berth zone, from the frozen detector's first terminal call.
  It is not berth occupancy from operational records, and no stay is independently corroborated.

## 1. Data

* **Training:** the existing §10 blocks B1–B4 (7 days each, 48 h lookback).
* **New evaluation period:** 28 continuous days, 2023-11-27 … 12-24 (sha256 in `MANIFEST.sha256`; 0 malformed rows).
  * Memory limits a detector run to about 14 days, so the span was processed as three overlapping 14-day windows,
    E1–E3.
  * Each window scores 7 arrival dates (11-29 … 12-19 in total). Every scored arrival has ≥ 48 h lookback and
    ≥ 120 h follow-up.

| Window | Eligible arrivals | Complete | Censored at window end | Main exclusions |
|---|---|---|---|---|
| B1 | 23 | 18 | 5 | 13 in lookback; 2 arrival start unobserved |
| B2 | 29 | 18 | 11 | 7 lookback; 4 start unobserved; 2 interval > 30 min |
| B3 | 22 | 15 | 7 | 9 lookback; 8 start unobserved |
| B4 | 24 | 16 | 8 | 12 lookback; 7 start unobserved |
| E1 | 42 | 42 | 0 | 24 dated in another window; 8 lookback; 7 start unobserved; 3 other |
| E2 | 30 | 30 | 0 | 32 other window; 13 lookback; 8 start unobserved; 2 other |
| E3 | 38 | 38 | 0 | 25 other window; 5 lookback; 2 left-censored; 2 start unobserved |

## 2. Dwell is a far more variable outcome than transit, and censoring matters

**Kaplan–Meier median dwell, censored at window end:**
* B1–B4: 26.4, 22.8, 29.1 and 23.4 h.
* E1–E3: 23.3, 24.5 and 29.1 h. With full follow-up, nothing is censored in E1–E3.
* P(dwell > 24 h) is 0.44–0.63, and P(dwell > 48 h) is 0.00–0.24.

**The naive complete-stay median is biased low in the 7-day blocks.** In B4 it is 17.6 h against a Kaplan–Meier
median of 23.4 h. In B2 it is 19.9 h against 22.8 h. Long stays run past the window end, so they drop out of a naive
summary. That is why the training rows carry IPCW weights, and why a 3-day window (the June pilot, 19 h) understates
dwell.

**Evaluation stays (E1–E3, n = 110, all complete):**

| Measure | Value |
|---|---|
| median | 26.2 h |
| IQR | 16.3–37.9 h |
| SD | 17.8 h |
| range | 1.1–86.2 h |
| over 48 h | 16 |
| under 4 h | 3 |

By terminal: Newark/Elizabeth 28.5 h (90), Howland Hook 12.2 h (10), Red Hook 20.8 h (5), Bayonne 67.8 h (5).

**Comparison with the transit target.** Spread relative to the median is IQR/median ≈ 0.83 for dwell, against
≈ 0.20 for transit. Dwell differs sharply between terminals. It is the AIS quantity in this study that carries
operational variation.

## 3. Predictive dwell experiment: the gate stayed closed, so nothing was fitted or scored

**Pre-declared gate (§11.6):** ≥ 80 complete training stays; ≥ 60 evaluation stays from ≥ 30 vessels.

| Requirement | Count | Met? |
|---|---|---|
| complete training stays | **67** (of 98 eligible arrivals; IPCW weights 1.0–2.2) | **no** |
| evaluation stays | 110 | yes |
| evaluation vessels | 108 | yes |

**Result:** gate closed. As registered, no model was fitted and nothing was scored. The training side failed: 7-day
blocks with a 48 h lookback leave only about 5 arrival days per block, and a third of those stays are censored.
Feature-availability violations: 0.

Two consequences:
* A dwell predictor needs **long continuous training windows**. That in turn needs chunked detector processing
  (memory caps one run at about 14 days), or a larger machine.
* The **E1–E3 outcome distribution has now been seen** in the pre-registered description (§11.7). A future dwell
  experiment should therefore treat E1–E3 as viewed and evaluate on a further unused period. E1–E3 can serve as
  training.

## 4. Anchorage and berth occupancy (hourly; descriptive; §11.7)

Each cell is the mean number of vessels per hour in the state, after the 48 h lookback. The maximum is in brackets.

| Series | B1 Jan | B2 Mar | B3 May | B4 Aug | E1 late Nov | E2 early Dec | E3 mid Dec |
|---|---|---|---|---|---|---|---|
| government containers at berth | 6.4 (9) | 6.3 (11) | 5.3 (8) | 5.5 (10) | 7.4 (11) | 5.6 (13) | 6.4 (10) |
| government containers in a harbour anchorage | 0 | 0.03 (1) | 0 | 0 | 0.10 (1) | 0.04 (1) | 0.19 (2) |
| …share of hours with ≥ 1 | 0 % | 2.5 % | 0 % | 0 % | 10.1 % | 3.6 % | 18.5 % |
| other cargo ≥ 150 m anchored | 0.76 | 1.07 | 0.02 | 0.07 | 0.70 | 1.76 | 0.00 |
| tankers anchored | 1.46 | 1.87 | 1.14 | 1.78 | 1.04 | 1.09 | 2.76 |
| other or unknown types anchored | 6.8 | 6.1 | 5.4 | 6.5 | 6.4 | 5.6 | 5.2 |

* **Inside the harbour, anchorage occupancy is dominated by service craft, tankers and non-container cargo.** Container
  ships are almost never there.
* **December shows the only noticeable container anchorage.** At least one container ship was anchored in 10–18 % of
  hours in E1 and E3.

**Exploratory, not pre-registered** (`pre_entry_offshore_waiting_exploratory.csv`): government-container ships that
were stationary for ≥ 6 h seaward of the entry line in the 24 h before entering the harbour.

| Period | Waited ≥ 6 h offshore | Share |
|---|---|---|
| B1–B4 | 6 of 128 entries | 4.7 % |
| E1–E3 | 11 of 119 entries | 9.2 % |

Waiting at the port therefore shows up, if anywhere, as **offshore pre-entry stops and occasional harbour
anchorage**, not in the transit time.

## 5. What this supports

* **Supported.** Terminal dwell is reproducible from public AIS as a distribution, with explicit censoring handling.
  It is clearly more variable and terminal-specific than transit, and it agrees in magnitude with BTS's national
  figures (context only).
* **Not supported.**
  * Any dwell prediction skill: the gate closed.
  * Any claim that dwell equals berth occupancy, or reflects congestion: there are no operational records.
  * Event-time accuracy.
