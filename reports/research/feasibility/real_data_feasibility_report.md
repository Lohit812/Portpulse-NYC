# PortPulse NYC — real-data feasibility report

> **Round 6 update (2026-11-12).** The status is unchanged on the evidence that matters: **0 verified vessels,
> 0 human-reviewed visits, 0 validated visits**. New this round:
>
> * Historical MMSI conflicts are now interval-aware.
> * `run all` records explicit execution states and skips evidence-dependent steps while the cohort is empty.
> * A public pre-screen of 15 priority vessels (not evidence) found 1 likely non-container ship and 5 identity changes.
> * A priority look-up worklist, a structured 20-visit event-review packet, a boundary-by-boundary geofence
>   packet and a validated-dataset builder were added. Its first run found 131 candidate visits, all excluded as
>   `vessel_not_verified`.
>
> Completed and remaining work, plus the actions that need you, are in `research_readiness_report.md`.
> Round 5 follows unchanged.

## Round 5 (2026-11-12)

**Bottom line.** The software now refuses to call any real vessel a verified container ship without
attributable evidence, in the main pipeline as well as the pilot. Across nine days of real AIS
(three windows), **no vessel is verified, no visit is primary-eligible, no human has reviewed any
visit, and no independent timestamp reference exists.** A pre-registered final evaluation on a
fresh window (2024-10-15..17) confirms that the detector runs end to end on unseen data. It can
report data completeness, but not accuracy. Real-data predictive performance is **not reported**:
the modelling gate is closed.

Synthetic-demo numbers elsewhere in this repository describe fictional data and say nothing about
the Port of NY/NJ.

---

## 1. Software changes in this round (not evidence about the port)

| Change | Where | Test evidence |
|---|---|---|
| `step_cohort()` in real mode runs `check_manual_registry()` → `apply_evidence_rule()` → `classify_vessels()` through one function, `build_real_cohort`. Link validity is checked against each MMSI's actual AIS span. | `src/portpulse/vessels/cohort.py`, `pipeline.py` | `tests/integration/test_real_pipeline_evidence.py` (9 tests, main pipeline ingest→quality→cohort) |
| Fail closed: no registry → all `unknown`; no ledger → every claim fails; one failing row of an IMO demotes every row of that IMO; an invariant guard raises `EvidenceRuleViolation` if `verified_container` ever appears without passing evidence. | same | missing ledger, free-text link, link period not covering AIS, automated reviewer, second MMSI without evidence, injected classifier regression |
| The pilot uses the same function (no second code path). | `pilot.py` | existing pilot tests still pass |
| Real-data modelling gate: `train`/`evaluate` write `modeling_status.json` and output nothing until ≥30 evidence-verified vessels **and** ≥100 independently validated visits. | `pipeline.py` | gate test (even with one verified vessel) |
| Manual look-up support: `portpulse vessel-packet`, `register-evidence` (copies a human-saved capture, records SHA-256, refuses unnamed/automated reviewers and missing captures), `check-registry`. No source is contacted. | `vessels/lookup.py`, `cli.py` | `tests/unit/test_vessel_lookup.py` (10 tests) |
| Bug fix: worklist `first_seen_utc`/`last_seen_utc` were blank because static MMSIs are text. Earlier worklists (pilot, r2, r3_eval, r4) are preserved as they were. | `verification.py` | new unit test |
| Human-review support: zoomed detail figures + read-only index page; `portpulse review-check`. | `scripts/build_review_detail_pack.py` | consistency check 20/20 + CLI test |
| Geofence v0.4.0 frozen: `geofences/MANIFEST.sha256` (all 4 versions + construction log); atlas from geography only. | `scripts/build_geofence_review_atlas.py` | `tests/unit/test_frozen_artifacts.py` |
| Final evaluation pre-registered before download; config differs from the eval config only in paths/pilot block. | `docs/final_evaluation_protocol.md`, `configs/research_final.yaml` | `test_frozen_artifacts.py` |

## 2. Real data used

All AIS is from MarineCadastre 2024 daily GeoParquet (NOAA OCM / BOEM, USCG NAIS, CC0). Each file's MD5 matched the server's Content-MD5. The files were clipped to the pilot box (−74.35..−73.55, 40.30..40.80).

| Window (UTC) | Role | AIS rows in box | MMSIs | Rows excluded by QC | All visits | Candidate visits* |
|---|---|---:|---:|---:|---:|---:|
| 2024-06-11..13 | reserved: 20 visits for human review (pilot_r4) | 806,717 | 791 | 47 | 1,555 | 40 |
| 2024-06-25..27 | geofence diagnosis (pilot_r3_eval) | 831,871 | 808 | 31 | 1,602 | 39 |
| **2024-10-15..17** | **pre-registered final evaluation** | 797,846 | 721 | 92 | 1,447 | 35 |

\*Candidate = AIS-**declared** cargo type 70–79 and length ≥150 m. This is a self-declaration, not evidence of a container ship.

## 3. Verified observations

| Item | Count |
|---|---:|
| Vessels whose container identity passed the evidence rule | **0** (all windows) |
| Registry rows / evidence-ledger rows | 0 / 0 (files do not exist) |
| Primary-eligible visits (`verified_container`, seaward entry, arrival, intervals ≤30 min) | **0** |
| Visits with an independent timestamp reference | **0** |

The facts verified are about the data, not the port: file integrity (MD5), schema conformance, QC
exclusions, and the reproducibility of the detector on re-run (20/20 reserved visits re-detected
with identical timestamps).

## 4. Unverified candidates

| | 06-11..13 | 06-25..27 | 10-15..17 |
|---|---:|---:|---:|
| Candidate visits | 40 | 39 | 35 |
| … with seaward (COLREGS-line) entry | 27 | 26 | 21 |
| … with terminal arrival (v0.4.0) | 26 | 23 | 23 |
| … with both | 21 | 17 | 16 |
| Arrivals: Newark/Elizabeth · Howland Hook · Bayonne · Red Hook | 21·2·2·1 | 19·2·1·1 | 17·3·2·1 |

**Look-up packet** (`reports/research/vessel_verification/lookup_packet.csv`): 118 MMSIs across the
three windows. Tier A = 76 (declared cargo type and stationary inside a terminal zone), tier B = 5
(stationary at a terminal, other declared type), tier C = 37 (declared cargo type, never stationary
at a terminal). 117 of 118 declare an IMO number with a valid check digit; all 118 have a
ship-station MID. **0 looked up.** All human columns are blank.

## 5. Human review results

| Sample | Visits | Rows with a reviewer | Valid reviewed rows | Agreement | Reference accuracy |
|---|---:|---:|---:|---|---|
| Reserved (`pilot_r4/review/human_review_labels.csv`) | 20 | **0** | 0 | not available | not computed |
| Final evaluation (`final_eval_2024-10/pilot/review/human_review_labels.csv`) | 20 | **0** | 0 | not available | not computed |

No labels were generated. The AI first-pass review from run 1 (`pilot/review/review_labels_first_pass_ai.csv`)
remains a separate, clearly labelled file. It is not counted as human review or as accuracy. Reviewers now
have zoomed detail figures (`…/review/detail/index.html`) that show the approach from outside the
harbour, the documented seaward line, berth zones with charted berth numbers, and AIS gaps.

## 6. Final independent evaluation (pre-registered; `final_eval_2024-10/final_evaluation_summary.json`)

The system was frozen at commit `6b96822`: detector sha256 `6a157331…`, geofence v0.4.0-enc sha256 `e51aad09…`, and `seaward_entry_line`.

1. **Verified-container eligibility:** 0 verified vessels; 0 primary-eligible visits; 35 unverified candidate visits.
2. **Event-review agreement:** not available (0 human labels).
3. **Independent timestamp errors:** not computed (0 independent references).
4. **Exclusions:** all 35 candidate visits are excluded as `vessel_status_unknown`. To describe data completeness only, the same frozen detector was re-run with the vessel status overridden. On that basis, 16 visits would be eligible, 14 have no observed entry crossing (the vessel was already inside the harbour when the window or its AIS track began), 4 are right-censored before arrival, and 1 has no terminal arrival detected. The override is not a claim about vessel type. 92 AIS rows were excluded by QC.
5. **Predictive model performance:** not reported (gate closed: 0 < 30 verified vessels; 0 < 100 validated visits).

Deviations from the protocol: the features step was not run, because there are no weather inputs and the gate is closed. The main pipeline's `validate-events` step also wrote an all-vessel review pack (`final_eval_2024-10/review/`). The evaluation sample is `pilot/review`.

## 7. Geofences

v0.4.0-enc is frozen and **unreviewed**. Its 14 berth zones are built from USACE container records
matched to NOAA ENC charted berths. `reports/research/geofence_review/` holds six terminal maps, a
zone review table (reviewer columns blank), and 102 ambiguous facilities near container zones:
78 USACE records whose purpose is not marked "containerized" and 24 charted berths left unmatched. Known gaps
include Elizabeth berths 72–76 and Port Newark berths 22–36. No AIS was used to build the atlas, and
no boundary was changed.

## 8. Unavailable operational evidence

| Evidence | Status | What it would unlock |
|---|---|---|
| IMO GISIS / Equasis ship-type records | need a person with an account; no automated access permitted | vessel type (type half of the evidence rule) |
| ITU MARS / Equasis MMSI↔IMO link **with dates** | public look-up is manual; registries mostly show the *current* assignment | identity link valid for June/October 2024 |
| Terminal berth logs / vessel schedules (APM, Maher, PNCT, GCT Bayonne, GCT New York, Red Hook) | not obtained | independent arrival references; berth inventory |
| Sandy Hook Pilots dispatch / boarding times | not obtained | independent entry references |
| PANYNJ berth/terminal maps and current berth assignments | not obtained | geofence review |
| Weather/ocean inputs for the windows | not acquired | features (not needed while the gate is closed) |

## 9. Blockers and decisions needed

1. **People:** someone has to do the manual registry look-ups (118 vessels; tier A first) and the visit
   reviews (40 visits). Software cannot do either.
2. **Policy decision (research lead):** whether a link confirmed as *current* at look-up time, together
   with an unchanged ship history since the AIS date, is acceptable evidence for a past period. Under the
   current rule it is not, so many otherwise good look-ups may still fail. The code does not decide this.
3. **Operational references:** without terminal or pilot records, event accuracy cannot be measured;
   only reviewer agreement can.
4. **Geofence review:** the ambiguous facilities need an independent reviewer before any v0.5.0. Any new
   version must be evaluated on another unused window, because October has now been used.

## 10. Tests and preservation

* `uv run pytest`: **259 passed, 0 failed, 0 skipped** (236 before this round; +23 new). `ruff check .`: clean.
* Preserved artifacts: 208/208 tracked files under `reports/` and `geofences/` byte-identical to the
  snapshot taken at the start of the round (frozen synthetic results, pilot runs 1–4, geofence versions).
* Synthetic demo re-run (`portpulse run all --config configs/demo.yaml`): all tracked outputs reproduced
  byte-for-byte.
