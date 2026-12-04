# PortPulse NYC — research readiness report

## Round 7 update (2026-11-12)

**Evidence status is unchanged. Verified vessels: 0. Completed human reviews: 0 of 20 visits. Eligible validated
real visits: 0. Independent operational records: 0.** No reviewer field was filled and no evidence was generated.

**Completed this round (software, tested):**
* **Independent confirmation is no longer automatic.** A record confirms a detection only if all of these hold:
  * the reviewer states it is the same event;
  * its type matches the detector's definition (entry: COLREGS-line crossing record; arrival: all fast, first line
    ashore or berthed);
  * it names the same vessel and terminal;
  * its time lies within the detected interval ±30 min plus the record's own resolution. 30 min is the detector's
    accepted interval limit and the AIS gap threshold.

  Otherwise the visit gets an unresolved `independent_record_disagreement` (or incompatible-definition, not-same-event,
  vessel- or terminal-mismatch) status and is excluded. Reviewers who disagree give `review_conflict`. Reference
  timestamps are retained, and the detector's outputs override any detection values copied into a label file.
* **The modelling gate is wired to validated visits.** `real_modeling_gate()` recomputes the cohort from the registry
  and ledger and the validated table from visits and labels on every call. It requires:
  * ≥30 distinct verified vessels with validated visits;
  * ≥100 validated visits;
  * an accepting reviewer on each visit;
  * ≥20 % of visits double-reviewed;
  * ≥20 independently confirmed visits, and ≥20 % of all validated visits;
  * ≤10 % unresolved independent records.

  Stale outputs or changed inputs keep the gate closed. Forged CSV or status files are ignored. Every change between
  runs is appended to `validation_history.jsonl`.
* **Look-up support.** Look-up sheets for the first five vessels, an `add-registry-row` command, and
  `scripts/process_vessel_evidence.py` to push genuine evidence through the fail-closed cohort in all windows.
* **Review interface.** The 20-visit offline form and packet were rebuilt **blank** with the independent-record fields.

**Tests:** 352 passed, 0 failed, 0 skipped (298 at the start of the round). Ruff is clean.
**Still blocked on people:**
1. Registry look-ups, starting with `vessel_verification/first_five_lookup_sheets.md`.
2. The historical-link policy decision.
3. The 20 event reviews in `event_review/index.html`, with at least 20 % double-reviewed.
4. Independent operational records for entry and arrival (terminal berth logs, port movement records).
5. Terminal-boundary review.

---

## Round 6 (2026-11-12)

**Bottom line.** Both code issues are fixed and tested. Everything that software can prepare for a
validated real-visit dataset is now in place: verification worklist, review packets, boundary packet,
dataset builder and pipeline execution states. **The dataset is still empty: 0 independently verified
vessels and 0 human-reviewed visits.** These are not software gaps. They need a person with registry
access and people to review events. No real-data predictive model is trained or reported.

## 1. Three kinds of result (do not mix)

| Kind | Count today | Status |
|---|---:|---|
| Synthetic experiments | 2031 demo window | Frozen and re-run byte-identical this round. LightGBM does not beat the median baseline on test MAE, nominal 90 % intervals cover 64 %, and simulation smoothing results are exploratory. Not evidence about the port. |
| Real AIS candidate visits (unverified vessels, unreviewed events) | 131 visits of 118 packet vessels in 3 windows | Accounting only (`validated_dataset/candidate_visit_accounting.csv`) |
| Validated real container-vessel visits | **0** | `validated_visits.csv` not written |

## 2. Completed (software, tested)

| Item | Where | Tests |
|---|---|---|
| Historical MMSI conflicts are interval-aware. Successive, dated, evidenced, non-overlapping assignments are accepted. Overlaps are conflicts. Missing dates, invalid identifiers or an unsupported competing record are unresolved conflicts (fail closed). The registry also flags two MMSIs of one IMO in overlapping periods. | `vessels/verification.py::_conflicts`, `vessels/registry.py::registry_conflicts` | 13 new cases in `tests/unit/test_evidence_rule.py` |
| Execution states in `run all`: `completed`, `skipped_insufficient_evidence`, `blocked_missing_input`, `failed`. Real mode skips features, training, evaluation and simulation while the verified cohort is empty, writes no tables for them, writes `run_feasibility_report.md`, and records failures and blocks downstream steps. | `pipeline.py::run_all` | `tests/integration/test_execution_states.py` (4), synthetic status test |
| Structured event review: 20 visits × 6 items, an offline form with CSV export, and a validator. Manual AIS review counts as agreement; only independent records give timestamp errors. | `reporting/event_review.py`, `reports/research/event_review/` | `tests/unit/test_event_review.py` (15) |
| Validated-dataset builder with the gates vessel → detector → human review, required columns and provenance | `datasets/validated_visits.py`, `scripts/build_validated_visit_dataset.py` | `tests/integration/test_validated_dataset.py` (6) |
| Boundary-by-boundary geofence packet (geography only; v0.4.0 unchanged) | `scripts/build_boundary_review_packet.py`, `geofence_review/boundary_review_packet.csv` | frozen-manifest test |

## 3. Attempted and documented, but not verified

* **Vessel verification (Phase 2).** I checked ITU MARS: its search is an interactive form, so no automated
  query was made. GISIS and Equasis need a personal account. A public web pre-screen of the 15 highest-priority
  vessels is recorded **as not evidence** (`vessel_verification/prescreen_public_sources_2026-11-12.csv`):
  * 9 are likely container ships pending a registry look-up.
  * 5 need identity history:
    * YM WARMTH and ZIM RUBY later moved to Singapore MMSIs.
    * APL QINGDAO shows an earlier Singapore registration.
    * NELE MAERSK has an earlier MMSI.
    * CSCL CALLAO was later renamed.
  * 1 is **likely not a container ship**: NOWOWIEJSKI, a general cargo/multipurpose ship that stopped in the
    Newark/Elizabeth zone.
* **Event review (Phase 3).** The packet is ready and **not reviewed**. No labels were generated.
* **Geofence review (Phase 4).** The packet is ready and **not reviewed**. One finding for the reviewer: zone
  `other_0QFR` is May Shipyard Repair, with 11 non-container facilities inside it.

## 4. Phase 5 report (validated dataset, all three windows)

| Quantity | Value |
|---|---|
| Vessels independently verified | 0 |
| Candidate visits (visits of the 118 look-up-packet vessels) | 131 (46 in 06-11..13, 45 in 06-25..27, 40 in 10-15..17) |
| Human-reviewed visits | 0 |
| Eligible validated visits | **0** |
| Excluded, and why | 131, all `vessel_not_verified` (the first failing gate) |
| Elapsed-time distribution | not reported (0 eligible) |
| Event uncertainty / unresolved cases | not reported (0 eligible); no review conflicts yet |
| Predictive modelling | **not justified.** The gate requires ≥30 verified vessels and ≥100 validated visits. |

## 5. Blocked: actions that require you

1. **Registry look-ups (15 vessels first).** Work through `vessel_verification/priority_verification_worklist.csv`.
   Use your own IMO GISIS and Equasis accounts, plus ITU MARS. Save each result page as PDF, then record it with
   `uv run portpulse register-evidence …` under your name and fill the registry rows. Do the history step
   for the 5 flagged vessels.
2. **Decide the historical-link policy.** Registries mostly show *current* MMSIs. Decide whether a current link
   plus an unchanged, dated ship history is acceptable for 2024. The code currently requires a stated period
   covering the AIS dates.
3. **Event review (20 visits, ideally two reviewers).** Open `event_review/index.html`, export the CSV, and save it
   as `event_review/event_review_labels_<initials>.csv`. Then check it with `uv run portpulse event-review-check`.
4. **Independent operational records**, if you can get them. Terminal berth logs or vessel schedules
   (APM, Maher, PNCT, GCT Bayonne, GCT New York, Red Hook) or Sandy Hook Pilots boarding times are the only
   route to timestamp *accuracy*.
5. **Terminal-boundary review** against Port Authority or terminal berth plans: `geofence_review/boundary_review_packet.csv`.
   Decide about zone 0QFR and the uncovered charted berths (Elizabeth 72/74, Port Newark 32–36/63). Any change
   becomes v0.5.0 and needs a new, unused window.
6. **Weather data**, only once a validated cohort exists. Until then `features` is
   `skipped_insufficient_evidence`, or `blocked_missing_input` once vessels are verified.

After steps 1 and 3, run `uv run python scripts/build_validated_visit_dataset.py`. It writes
`validated_visits.csv` only for visits that pass every gate.

## 6. Integrity checks this round

* Synthetic demo re-run: every tracked synthetic output is byte-identical (`reports/tables`, `reports/figures`,
  `reports/generated_results.md`).
* Geofence versions match `geofences/MANIFEST.sha256`. October 2024 tracks were not used for any boundary work.
* The terminal stays an outcome or diagnostic, not an ordinary arrival-time feature (the feature audit is unchanged).
* Elapsed time is described everywhere as AIS-inferred, not congestion delay.

## 7. Tests

`uv run pytest`: **298 passed, 0 failed, 0 skipped** (259 at the start of the round; +39). `uv run ruff check .`: clean.
No missing dependencies: `uv sync` from `uv.lock`; GDAL S57 support comes with pyogrio's wheel.
