# Final independent evaluation — pre-registered protocol

Written **before** any data for the evaluation window was downloaded (2026-11-12).
Its purpose is to make the final real-data evaluation independent of every window that
was used to build, diagnose or adjust the event detector and the geofences.

## 1. Frozen system

| Item | Value |
|---|---|
| Code commit at registration | `fce6d54` (P0 evidence rule enforced in the main pipeline) |
| Event detector | `src/portpulse/events/detector.py`, SHA-256 `6a15733184091492518700e46bb05e7fceb00beace5283b40d12268b2cd12155`, detector_version 0.1.0 |
| Geofences | `geofences/versions/v0.4.0-enc.geojson`, SHA-256 `e51aad09da3b322fb3b01133fe42b87f27d89a07007e88c1c25b7c4e8f473a37` (frozen; see `geofences/MANIFEST.sha256`) |
| Entry definition | `seaward_entry_line` |
| Configuration | `configs/research_final.yaml`; every parameter outside `paths` and `pilot` is identical to `configs/research_eval.yaml` (checked by `tests/unit/test_frozen_artifacts.py`) |
| Cohort rule | `verified_container` only through `build_real_cohort` (evidence ledger, fail closed) |

No parameter, polygon, or rule may be changed after the evaluation data are seen. If a
defect is found, it is reported as a finding of this evaluation; any fix is evaluated on a
further, new window.

## 2. Windows already used (excluded)

| Window (UTC) | Used for |
|---|---|
| 2024-06-11 .. 2024-06-13 | pilot runs 1–4: detector debugging, AI first-pass review, v0.2/v0.3 diagnosis; 20 visits reserved for human review |
| 2024-06-25 .. 2024-06-27 | geofence v0.4.0 comparison and stop diagnostic (diagnosis) |
| synthetic 2031 window | software development only |

## 3. Evaluation window

**2024-10-15 00:00 UTC to 2024-10-18 00:00 UTC** (Tuesday–Thursday, three daily MarineCadastre
2024 GeoParquet files). Chosen because it is (a) disjoint from, and ~16 weeks after, every
window above, (b) the same weekday pattern and length as the earlier windows, and (c) outside the
summer period of the earlier windows, so it is a different operating season. The choice was
made without looking at any October data.

Each file's MD5 must match the server's Content-MD5; the clipped CSVs keep provenance sidecars.

## 4. What is reported (and only this)

1. **Verified-container eligibility.** Count of MMSIs and candidate visits whose vessel passed the
   evidence rule. Expected: 0, because no independent look-up has been recorded yet. Candidate
   visits are reported as *unverified*.
2. **Event-review agreement.** Agreement between independent human reviewers on the review
   sample (`human_review.summarise`), only if at least one real human label exists; otherwise
   "not available".
3. **Independent timestamp errors.** Only for visits with a reference from
   `INDEPENDENT_REFERENCE_TYPES` (e.g. terminal berth logs, pilot dispatch records). Otherwise
   "not computed". Human judgements of plausibility are agreement, not accuracy.
4. **Exclusions.** Visit eligibility flow with exclusion reasons; AIS quality exclusions;
   entry-crossing classes.
5. **No predictive model performance.** The real-data modelling gate stays closed.

## 5. Deviations

Any deviation from this protocol is listed in the evaluation report with its reason.
