# Remaining requirements for a genuine real-data study

| # | Requirement | Why | Status |
|---|---|---|---|
| 1 | Historical AIS for the harbour and approaches, with licence terms recorded | Core input | **Pilot done:** 9 days in three windows (2024-06-11..13, 06-25..27, 10-15..17; CC0, MD5-verified), ~2.4 M harbour records. A study needs weeks to months |
| 2 | Run and extend `MarineCadastreAdapter` on real files | Adapter is fixture-tested only | **Done** for the 2024 GeoParquet layout; schema differences recorded in docs/real_data_pilot.md §2 |
| 3 | Independent vessel registry (IMO, type, LOA, beam, TEU, MMSI history, verification dates) | Container-vessel verification | Evidence rule enforced in the main pipeline (fail closed), with interval-aware MMSI history (successive assignments accepted only with dated, evidenced, non-overlapping periods). 15 priority vessels pre-screened from public pages (not evidence): 1 likely not a container ship, 5 need identity history. Priority worklist with exact GISIS/Equasis/MARS steps ready. **0 vessels verified: needs a person with registry access** |
| 4 | Reviewed geofences from 33 CFR 110.155, NOAA ENC and port facility maps; second-person review | Event definitions | v0.4.0-enc: CFR entry line and anchorages + 14 USACE container records matched to NOAA ENC charted berths/quays; evaluated on a fresh window; USACE currency and second-person review pending |
| 5 | Decision on the harbour-entry line, with justification | Defines the target | Pending (changes the scientific question: needs the researcher's decision) |
| 6 | Weather observations from stated stations, with timestamps and missingness | Features | Pending — candidate: NDBC ROBN4 plus an airport station |
| 7 | Manual review labels and, if obtainable, operational references | Event validation gate | Structured 20-visit packet (120 item rows, offline form, validator) separating manual AIS review (agreement) from independent records (accuracy); **0 human labels**; no operational references |
| 8 | Pilot window chosen from actual coverage; then at least one further year | Seasonality, shift, and a test period large enough to rank models (the demo's 77 test visits are not) | Pending |
| 9 | Re-tune quality thresholds against the real reporting-interval distribution | Demo thresholds are defaults | Pending |
| 10 | Berth inventory per terminal and any service-time or queue reference | Simulation calibration/validation | Pending — set `berths_by_terminal` with `berth_capacity_basis: verified_inventory` once obtained; until then counts are an inferred lower bound or explicitly hypothetical |
| 11 | Port statistics for aggregate plausibility checks | Context | Pending |
| 12 | Data-management plan: what may be redistributed, what stays private | Reproducibility under licence | Pending |
| 13 | Policy decision on historical MMSI-IMO links | Registries mostly show current assignments; June/October 2024 links need dated history | Pending (research lead) — code requires a stated period covering the AIS observations |
| 14 | Terminal-boundary review against authoritative terminal/berth plans | Assignment and arrival timing | Boundary packet ready (14 zones, provenance, overlaps, limitations); 0 reviewed. May Shipyard zone (0QFR) is a candidate exclusion |
| 15 | Validated visit dataset | Primary research cohort | Builder done (vessel → detector → human review gates); first run: 131 candidate visits, **0 eligible** |
| 16 | Independent operational records for ≥20 % of validated visits (both entry and arrival) | Gate requires independent confirmation | Confirmation rule done (same event, compatible definition, ±30 min); **0 records** |
| 17 | Double review of ≥20 % of validated visits | Gate requires inter-reviewer check | Conflict detection done; **0 reviews** |

Deliverables that are **complete as software and demonstrated on synthetic data**: ingestion and
quality pipeline, cohort construction, event reconstruction, review workflow, leakage-audited
features, models A–E with chronological evaluation and intervals, simulation, dashboard, tests, CI.

Deliverables that are **pending as research**: every empirical result about the port.

Real-data `run all` records one execution state per step (`completed`, `skipped_insufficient_evidence`,
`blocked_missing_input`, `failed`) and writes `run_feasibility_report.md`; features, training, evaluation and
simulation are skipped while the verified cohort is empty and write no tables.
