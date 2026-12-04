# Real-data feasibility pilot — report (2026-11-12)

## Bottom line

Three days of real MarineCadastre AIS for the Port of New York and New Jersey (11–13 June 2024)
went through the pipeline end to end: real file format, real tracks, real events.

The pilot shows that the method runs on real tracks and produces visits that can be reviewed.
The main error found comes from the **provisional terminal geometry**, not the state machine.
The pilot **does not** establish real-world event accuracy, and it **does not** contain any
independently verified container vessel.

| Requested result | Value |
|---|---|
| Real AIS records ingested | **806,717** (harbour clip of 29,517,329 national rows; 0 rejected; 47 excluded by quality checks) |
| Independently verified container vessels | **0** (sources identified; look-ups need registered accounts and are manual-only by their terms) |
| Candidate visits | **40** by 40 *unverified* vessels that self-declare AIS cargo type 70–79 and length ≥ 150 m; 19 complete (entry and arrival) |
| Human manual review | **0 visits** (label file ready: `reports/research/pilot/review/review_labels.csv`) |
| AI-assisted first-pass review | **20 visits**, kept separately; *not* a human or reference review (see §5) |
| Real-world event-detection accuracy | **Not computed.** The synthetic scores do not transfer. |

## 1. AIS sample

- **Files.** MarineCadastre 2024 daily GeoParquet for 11, 12 and 13 June 2024 (Tue–Thu).
  - Licence: CC0, per the publisher.
  - Each download's MD5 matched the server's `Content-MD5`.
  - Sizes, checksums and row counts are in `configs/data_sources.yml` and `reports/research/pilot/clip_provenance.json`.
- **Why three days.** With one day, every visit spanning midnight is censored. Even with three
  days, 12 of 40 candidate visits are left-censored and 19 right-censored.
- **Clip.** `portpulse clip` kept 806,717 rows inside lon −74.35…−73.55, lat 40.30…40.80 (791 MMSIs).
  Raw and clipped files stay git-ignored and can be rebuilt from the URLs and checksums.

## 2. Adapter on the real format

`portpulse inspect` on the downloaded file (`reports/research/pilot/schema_inspection.json`):

| Expected before the download | Found in the real 2024 file | Consequence |
|---|---|---|
| Field names unpublished; snake_case assumed | snake_case confirmed: `mmsi, base_date_time, sog, cog, heading, vessel_name, imo, call_sign, vessel_type, status, length, width, draft, cargo, transceiver, geometry` | Mapping worked unchanged |
| Position might only be in geometry | No lat/lon columns; `geometry` is WKB Point (geoarrow.wkb, WGS 84) | Decoded with shapely (already implemented) |
| Text columns | **Typed** columns: `mmsi` int32, `base_date_time` tz-naive `timestamp[ms]`, floats as float32 | Read as text and parsed; the naive timestamp is treated as UTC per the documentation |
| — | `status` and `draft` contain nulls; `imo` keeps the `IMO` prefix | Handled |
| "Downsampled to the minute" | Timestamps keep seconds; about one point per minute | Median reporting interval 1.17 min |
| — | Clipping removes the GeoParquet layout from view | **Fixed:** `clip` now writes a provenance sidecar with the source layout and MD5 |

## 3. Data quality on real tracks (`quality_summary.csv`)

| Flag | Rows flagged (of 806,717) | Note |
|---|---|---|
| duplicate | 41 | Excluded |
| position_spike | 6 | Excluded |
| implied_speed | 50 | Flag only |
| gap_before (>30 min) | 1,191 | Flag only |
| identifier_inconsistent | 27,236 (3.4 %) | Broadcast IMO fails its check digit or disagrees with the MMSI's usual IMO |
| invalid_sog | 671 | Value nulled |
| invalid_heading | 353,162 (44 %) | Heading/COG "not available" is common; value nulled |
| out_of_order | 393,184 (49 %) | **Not informative for this source.** MarineCadastre files are archive extracts whose row order is not time order. Flag-only, so nothing was excluded, but this check should be disabled for archive sources. |

## 4. Events and visits

With the v0.2.0-cfr geofences, 1,555 visits were reconstructed for all vessels; most are tugs,
ferries and other small craft. For the 40 candidate visits:

- **Entries.** 28 harbour entries were observed.
  - 27 crossed the 33 CFR 80.165 COLREGS line.
  - 1 crossed the Hudson River closure edge: the vessel came down-river, not in from sea.
- **Arrivals.** 27 terminal arrivals: Newark–Elizabeth 22, Bayonne 3, Howland Hook 2.
- **Complete visits.** 19 have both a sea entry and an arrival.
  - Both events are rated `high` confidence; the widest plausible interval is 1.2 min for
    entries and 3.0 min for arrivals.
  - Pre-terminal elapsed time ranged 2.04–3.04 h (median 2.38 h).
  - These figures describe **unverified** vessels over three days. They are not a port statistic.
- **Anchorage.** 3 anchorage episodes were detected in the 33 CFR 110.155 polygons.

Every crossing is classified by the boundary edge it used (`boundary_crossings.csv`). The COLREGS
line is edge 0; the others are land or river closures. In the all-vessel data, closure-edge
crossings are frequent (East River, Hudson, Jamaica Bay, Shrewsbury), almost all by small craft.

## 5. Review

The review pack has 20 stratified visits, each with a figure, the review queue, and a label
template. The **human** label file is empty. A first pass by the AI assistant, which inspected
each figure, the trace and the boundary-edge check, is stored in `review_labels_first_pass_ai.csv`.
It is *not* independent, is *not* a human review, and uses no external operational reference.

| Question | yes | no | unsure | not applicable |
|---|---|---|---|---|
| Harbour entry correct | 13 | 1 | 0 | 6 (left-censored; correctly no entry invented) |
| Terminal arrival correct | 13 | 1 | 1 | 5 (already berthed when data start; correctly flagged `start_unobserved`) |
| Terminal identity correct | 0 | 1 | 18 | 1 |
| Anchorage episodes correct | 20 | 0 | 0 | 0 |

Findings, from most to least consequential:

1. **Missed arrival (ZIM OPAL).** The vessel was stationary for about 34 h just east of the
   provisional Newark–Elizabeth berth box, inside the approach box, so no arrival was detected.
   The cause is the terminal geometry, not the state machine.
2. **Entry through a river cut-off (CHANNEL PEARL).** The detector's entry is geometrically
   correct but is not an arrival from sea. The reviewer first misread the direction; the
   boundary-edge check corrected it.
3. **Berth shifts recorded as departure plus new arrival (CSCL CALLAO, GILLILAND).** The vessels
   moved about 273 m and 180 m along the quay. The primary target is unaffected because it uses
   the first arrival, but inferred berth occupancy, which feeds the simulation, comes out too short.
4. **Terminal identity cannot be judged.** The provisional boxes cover mixed-use waterfront, and
   no berth reference was available.
5. **Stop outside every terminal zone (JAY, Kill Van Kull).** Whether this was a container berth
   is undecidable without references.

**Not changed in response:** the detector and the geofences were *not* tuned on this sample.
Tuning on the same visits used for review would leave the review unable to validate anything.
Proposed changes, to be tested on a fresh sample:
- terminal polygons from authoritative berth data;
- a "berth shift" event for moves under ~500 m within one terminal;
- restricting `harbor_entry` to edge 0, or flagging it there;
- disabling the out-of-order check for archive sources.

## 6. Vessel verification

There were 791 MMSIs in the sample. 50 self-declare a cargo type, and 42 of those are ≥ 150 m.
The worklist (`vessel_verification_worklist.csv`) orders them for look-up. The look-ups were
not done:
- **IMO GISIS and Equasis** need registered accounts. Equasis prohibits automated retrieval.
- **ITU MARS** has no GET query interface, so it cannot be queried by the read-only fetch tool.

The candidate list shows why verification is required: self-declared "cargo ≥ 150 m" is
clearly a mix of vessel types. No vessel was classified from its name or from the assistant's
memory.

## 7. Simulation fixes (done earlier in this pilot)

- **Sparse arrivals.** The fitted-arrival scenario is skipped (and the skip recorded) below 20
  arrivals over 2 days.
- **Terminology.** The capacity is renamed *service positions*, with basis
  `observed_peak_concurrent_occupancy`: not a berth count, and a lower bound if detection is complete.
- **Smoothing sensitivity.** The α grid is bounded to [0, 1] and covered by tests.
- **Frozen synthetic numbers** are unchanged: 34 of 36 files are byte-identical, and 2 differ
  only by the renamed label.

## 8. Reproduce

```bash
for d in 11 12 13; do
  curl -o data/raw/ais/original/ais-2024-06-$d.parquet \
    https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/ais2024/ais-2024-06-$d.parquet
  uv run portpulse clip data/raw/ais/original/ais-2024-06-$d.parquet data/raw/ais/clipped/ais-2024-06-$d.csv
done
uv run portpulse inspect data/raw/ais/original/ais-2024-06-12.parquet --out reports/research/pilot/schema_inspection.json
uv run portpulse run pilot --config configs/research.yaml
```

## Unresolved research blockers

1. **No independently verified container vessel.** Someone with GISIS/Equasis accounts has to do
   manual look-ups for the 42 candidates, with MARS for the MMSI–IMO link.
2. **No human review and no operational reference times.** Real-world event accuracy is unknown.
3. **Terminal berth and approach zones are provisional.** They caused the one missed arrival and
   make terminal identity undecidable. They need port-authority terminal maps or NOAA ENC berth
   features, and the Bayonne/anchorage overlap must be removed.
4. **Regulatory geofences are not reviewed:** eCFR comparison, Anchorage 20-B, the datum of the
   grounds that state none, and a second-person check.
5. **Harbour-entry definition:** entries through river or land closures must be excluded or
   flagged. The choice of entry line (COLREGS vs pilot station vs Narrows) is a scientific decision.
6. **Berth shifts are not modelled.** They shorten inferred berth occupancy, a simulation input.
7. **Quality checks need source-specific tuning:** out-of-order is meaningless for archive files,
   and the gap thresholds need re-checking against the 1-minute product.
8. **Sample size and censoring:** 19 complete candidate visits in three days. A study needs weeks
   to months and a censoring-aware treatment.
9. **No berth inventory and no weather inputs yet.**

---

# Run 2 (2026-11-12): evidence rule, sea-arrival definition, USACE terminals

Outputs: `reports/research/pilot_r2/`. The first run (`reports/research/pilot/`, including the
AI-assisted first pass) is preserved unchanged. Same three days of AIS, same 20 reserved review visits.

## What changed in the software
| Area | Change |
|---|---|
| Vessel verification | Evidence ledger. `verified_container` needs separately documented type evidence and MMSI–IMO link evidence from two different accepted sources, with source-domain URLs, captures matching their SHA-256, named human reviewers, valid dates covering the AIS observations, valid IMO/MMSI and no conflicting evidence. Failing rows are demoted and reported (`registry_problems.csv`). |
| Harbour entry | Detector classifies every crossing (`seaward` / `closure` / `ambiguous`). `entry_definition: seaward_entry_line` excludes non-seaward entries from the sea-arrival target; events are kept. |
| Human review | `human_review_labels.csv` created once with detector context only; protocol in `docs/human_review_protocol.md`; validator; accuracy only against independent references. |
| Terminal geography | Geofence v0.3.0-usace: berth and approach zones from 13 USACE container dock records (see `geofences/README.md`). |
| Quality | Out-of-order check marked not applicable for MarineCadastre archive files (0 rows flagged, against 393,184 in run 1). |

## Real-world evidence obtained in run 2
- USACE dock records for the Port of New York and New Jersey: 14 retrieved, 13 used. Attributes and
  geometry were retrieved separately and agree.
- No new AIS, registry, human-review or operational evidence.

## Results (40 candidate visits by UNVERIFIED large cargo-type vessels)
| | Run 1 (v0.2.0, any boundary) | Run 2 (v0.3.0, seaward line) |
|---|---|---|
| Harbour entries observed | 28 | 28 |
| … of which seaward / closure | 27 / 1 (classified afterwards) | 27 / 1 (classified by the detector) |
| Terminal arrivals | 27 (NE 22, Bayonne 3, Howland Hook 2) | 22 (NE 17, Howland Hook 2, Bayonne 2, Red Hook 1) |
| Sea entry and arrival | 19 | 17 |
| Independently verified container vessels | 0 | 0 |
| Human-reviewed visits | 0 | 0 |
| Reference accuracy | not computed | not computed (no independent references) |

The arrival differences, measured on the reserved window and **not** used to adjust anything,
are in `pilot_r2/geofence_definition_comparison.csv` and `pilot_r2/v030_stop_distance_diagnostic.csv`.
- **Lost arrivals.** Four were stops 300–600 m from a USACE container dock point, outside its disc.
  A fifth was 602 m away. A sixth stopped 1.4 km from any container dock, probably at a
  non-container facility.
- **Gained.** One arrival at Red Hook.
- **Still missed.** ZIM OPAL, 511 m from a disc of radius 480 m.

Conclusion: authoritative points with discs identify the right facilities but miss quay extent.
Quay-line geometry (NOAA ENC) is needed.

## Remaining research blockers (run 2)
1. **Vessel verification.** 0 vessels verified. Manual GISIS/Equasis + MARS look-ups with saved
   captures, by a named person, are still needed for the 42 candidates.
2. **Human review.** 0 of 20 visits reviewed; no independent operational reference times; accuracy unknown.
3. **Quay geometry.** NOAA ENC berth/shoreline features are needed, and `charts.noaa.gov` is not
   reachable from the workspace. Any new terminal geometry must be evaluated on a fresh,
   non-reserved window.
4. **USACE record currency.** Operator and service fields are outdated; current terminal layouts
   are unchecked. v0.3.0 is unreviewed.
5. **Regulatory geofences.** Review still pending (eCFR comparison, Anchorage 20-B, datum,
   second-person check).
6. **Entry-line choice.** The COLREGS line is documented, but it is a navigation-rules boundary.
   The scientific choice is yours.
7. **Berth shifts** are not modelled. **Sample:** 3 days, 17 complete sea-arrival candidate
   visits. **Not yet acquired:** berth inventory and weather.

---

# Runs 3–4 (2026-11-12): NOAA ENC and machine-downloaded USACE records → geofence v0.4.0

After `services7.arcgis.com` and `charts.noaa.gov` were allowed:

- **USACE.** All 523 PORT=398 records were downloaded by machine. They confirm the earlier transcription
  exactly for the 13 records used, and reveal one error caused by truncation (0QFR wrongly excluded
  from v0.3.0).
- **NOAA ENC.** Eight harbour cells (1:12,000) were downloaded: 87 charted berths and 1,934
  shoreline-construction features in the terminal area.
- **Geofence v0.4.0-enc.** Every berth number named in a USACE Newark–Elizabeth container record
  matched a charted ENC berth. The rule was fixed in code before any AIS comparison, and the build
  is deterministic.
- **Fresh evaluation window** (`pilot_r3_eval`, 2024-06-25..27, MD5-verified, never used for
  construction). 831,871 records, 39 candidate visits by unverified vessels, 17 complete sea
  arrivals, 23 terminal arrivals. The version comparison is in `geofences/README.md`; v0.4.0 sits
  between the v0.2.0 boxes (which wrongly included non-container Bayonne stops) and the v0.3.0
  discs (which missed quay extent).
- **Reserved window with v0.4.0** (`pilot_r4`): 26 terminal arrivals and 21 complete sea arrivals.
  The human-review label file for the 20 reserved visits is `pilot_r4/review/human_review_labels.csv`.

Still unresolved:
1. 0 verified vessels.
2. 0 human labels and no independent reference times.
3. USACE record currency (berths 72–76 and others listed only as "mooring vessels").
4. Geofences unreviewed.
5. Entry-line choice.
6. Berth shifts.
7. Sample size.
8. Berth inventory and weather.

## Round 5 (2026-11-12): evidence rule enforced everywhere; final evaluation

* The main pipeline's `step_cohort` now classifies real vessels only through `build_real_cohort`
  (evidence rule, fail closed); a modelling gate keeps real-data performance unreported.
* Pre-registered final evaluation on 2024-10-15..17 (`docs/final_evaluation_protocol.md`):
  0 verified vessels, 35 unverified candidate visits, 0 human labels, 0 independent references.
* Look-up packet (118 MMSIs), geofence review atlas, and human-review detail packs prepared.
* Full write-up: `reports/research/feasibility/real_data_feasibility_report.md`.
