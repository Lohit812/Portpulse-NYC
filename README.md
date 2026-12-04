# PortPulse NYC

**v1.0 (2026-11-13). Complete.** A reproducible research pipeline that uses public AIS data to study container
vessels in the Port of New York and New Jersey. It covers AIS ingestion and quality control, vessel-evidence tiers,
geofenced event reconstruction with explicit timestamp uncertainty, leakage-audited features, chronologically
evaluated models, censoring-aware dwell analysis, an exploratory SimPy berth-queue simulation and a Streamlit
dashboard.

> **What v1.0 does and does not claim.** Every real-data measurement is **AIS-inferred**.
> * No event time has been independently corroborated by an operational record.
> * No vessel meets the strict evidence rule for a fully verified identity (0 `verified_container`).
> * Vessel *type* is government-supported for 2023 (USACE Entrances & Clearances, ICST 310). That is a separate,
>   weaker tier: see [`docs/evidence_tiers.md`](docs/evidence_tiers.md).
> * The simulation is exploratory and demonstrates no real operational improvement.
> * Synthetic demo results (`reports/research_report.md`, `reports/generated_results.md`, `reports/tables`,
>   `reports/figures`) show that the software works on generated data. They are not findings about the port.

## Three research outcomes

| | Outcome | Main result | Read |
|---|---|---|---|
| **A** | **AIS reconstruction of container-vessel movements** | Events carry ~1.15-min plausible intervals. Two independent detectors agree on 195/200 first terminal calls within 30 min. Container-terminal stop locations are stable across years (76–96 %). The government type and the AIS proxy agree on 215 visits. | [final report §2](reports/final_research_report.md#2-outcome-a-ais-reconstruction-of-container-vessel-movements) |
| **B** | **Chronological prediction of pre-terminal elapsed time: negative result** | The target is ~2.28 h of pilotage transit (IQR 0.45 h). On a pre-registered November 2023 test week, no learned model beat the global median (MAE 0.246 h). A time-truncated leakage audit found 0 of 2,873 feature values differ. | [final report §3](reports/final_research_report.md#3-outcome-b-chronological-prediction-of-pre-terminal-elapsed-time-negative-result), [leakage audit](reports/research/expansion_2023/leakage_audit/leakage_audit_report.md), [why ~2.3 h](reports/research/target_feasibility/target_feasibility_report.md) |
| **C** | **Terminal dwell and anchorage activity, censoring-aware** | Kaplan–Meier median dwell is 23–29 h, with strong differences between terminals. Naive complete-stay medians are biased low. Dwell prediction was **not** performed (sample-size gate closed, 67 < 80). Container ships rarely use harbour anchorages; 5–9 % stop offshore before entry (exploratory). | [dwell and occupancy report](reports/research/dwell_2023/dwell_and_occupancy_report.md) |

Further reading:
* Full report: [`reports/final_research_report.md`](reports/final_research_report.md).
* Research-validity review and recommendation:
  [`reports/research/feasibility/research_validity_review_2026-11-13.md`](reports/research/feasibility/research_validity_review_2026-11-13.md).
* Pre-registrations: [`docs/public_proxy_protocol.md`](docs/public_proxy_protocol.md).
* Portfolio pack: [`docs/portfolio/`](docs/portfolio/README.md), with overview, reproducibility guide, results
  summary, limitations and future research, slide outline, and v1.0 release checklist.

**Simulation.** The SimPy experiments (`portpulse run simulate`, dashboard "Simulation lab") use synthetic, simplified
service assumptions. They explore how arrival patterns and modelled capacity interact, and do **not** establish
actual operational improvements.

**Interactive explorer (no install).** [`reports/html_view/portpulse_nyc_explorer.html`](reports/html_view/portpulse_nyc_explorer.html)
is one self-contained page: a harbour chart with four real 2023 voyages to play back, the pipeline, and the findings,
with a glossary for non-specialists. Rebuild it with `uv run python scripts/build_html_view.py`.

**Colab notebook.** [`notebooks/PortPulse_NYC_end_to_end.ipynb`](notebooks/PortPulse_NYC_end_to_end.ipynb) runs the whole project in
Google Colab (*Runtime → Run all*, about 3–6 minutes). It downloads one real AIS day and turns pings into events, then
covers EDA, the five models and their metrics, the leakage audit, censoring-aware dwell, waiting, and predictions. Its
data and the `portpulse` code are embedded, with vessel identifiers pseudonymised. Rebuild it with
`uv run --with nbformat python scripts/build_colab_notebook.py`.

**Dashboard.** `uv run streamlit run app/Home.py`. Pages 1–6 show the selected configuration's outputs, labelled
SYNTHETIC in demo mode. Pages 7–8 ("Evidence tiers", "Empirical findings") read the saved real-AIS reports, labelled
AIS-inferred.

## The transit outcome, precisely

```
pre_terminal_elapsed_hours = inferred_terminal_arrival_utc - inferred_harbor_entry_utc
```

An operational, AIS-inferred elapsed time from the COLREGS entry line to the terminal zone. It is **not** berth
waiting, congestion delay, anchorage waiting caused by berth unavailability, economic loss or avoidable delay.

## Quick start (synthetic demo)

```bash
uv sync                                   # environment (Python >= 3.11, pinned in uv.lock)
uv run portpulse run all                  # full pipeline, about 40 seconds
uv run pytest                             # full test suite, about 30 seconds
uv run streamlit run app/Home.py          # dashboard
```

Individual steps (`uv run portpulse run <step> [--config configs/demo.yaml]`):

| Step | What it does | Main outputs |
|---|---|---|
| `generate` | Deterministic synthetic AIS, registry, weather, hidden ground truth | `data/synthetic/` |
| `ingest` | Source adapter → canonical AIS schema | `data/interim/demo/ais_canonical.parquet` |
| `quality` | Ten quality checks, flags, exclusion decisions | `ais_quality.parquet`, `reports/tables/quality_*.csv` |
| `cohort` | Registry linkage, vessel classification, cohort flow | `ais_cohort.parquet`, `cohort_flow.csv` |
| `events` | State-machine event detection, visits, target | `data/processed/demo/{events,visits,ais_states}.parquet` |
| `validate-events` | Review pack; accuracy vs ground truth (synthetic only) | `reports/review/`, `event_validation_*.csv` |
| `features` | Features at harbour entry + availability audit | `modeling_table.parquet`, `feature_audit.csv` |
| `train` | Models A–E, temporal CV, conformal calibration, SHAP | `model_predictions.parquet`, `model_cv_results.csv` |
| `evaluate` | One-off scoring of the held-out test period | `model_metrics_test.csv`, `interval_coverage.csv` |
| `simulate` | SimPy scenarios A–E with paired comparisons | `simulation_*.csv` |
| `report` | Figures and `reports/generated_results.md` | `reports/figures/` |

`make demo`, `make test`, `make lint`, `make dashboard` wrap the same commands.

## Real-data pilot

To reproduce the v1.0 real-data results (2023 pilot, expansion, leakage audit, dwell), follow
[`docs/portfolio/reproducibility.md`](docs/portfolio/reproducibility.md). The section below describes the strict
verification track, which v1.0 leaves with 0 verified vessels.

Status and runbook: [`docs/real_data_pilot.md`](docs/real_data_pilot.md); latest report:
[`reports/research/feasibility/real_data_feasibility_report.md`](reports/research/feasibility/real_data_feasibility_report.md).
Three windows of real MarineCadastre AIS (2024-06-11..13 reserved for human review, 2024-06-25..27
geofence diagnosis, 2024-10-15..17 pre-registered final evaluation) have been run end to end.
**No vessel is independently verified and no human review has been done**, so there is no
real-world accuracy figure and no real-data model performance (the modelling gate is closed).

```bash
uv run portpulse inspect <file> --out reports/research/pilot/schema_inspection.json
uv run portpulse clip <file> data/raw/ais/clipped/<name>.csv
uv run portpulse run pilot --config configs/research.yaml
uv run portpulse vessel-packet --config configs/research.yaml --out <packet.csv>   # what to look up (manual)
uv run portpulse register-evidence ...    # record one human look-up (docs/vessel_lookup_procedure.md)
uv run portpulse check-registry --config configs/research.yaml
uv run portpulse review-check --labels reports/research/pilot_r4/review/human_review_labels.csv
uv run portpulse event-review-check --labels <exported event_review_labels.csv>
uv run python scripts/build_validated_visit_dataset.py   # eligible records only; 0 today
uv run portpulse add-registry-row ...                    # registry row citing two ledger records
uv run python scripts/process_vessel_evidence.py         # all real windows through the fail-closed cohort
```

`portpulse run all` records one execution state per step (`completed`, `skipped_insufficient_evidence`,
`blocked_missing_input`, `failed`) in `run_status.json`. In real mode, features, training, evaluation and
simulation are skipped while no verified cohort exists (no tables are written for them) and
`run_feasibility_report.md` explains why.

## Real-data mode

`configs/research.yaml` is a template. It needs, under `data/raw/`: AIS files readable by an
adapter (a MarineCadastre-layout adapter is included, tested on a hand-written fixture only),
a vessel registry CSV with the columns in `docs/data_dictionary.md`, and a weather table.
Then `uv run portpulse run all --config configs/research.yaml`. In real mode the pipeline
skips generation, classifies vessels only through the evidence rule (`build_real_cohort`: no
registry or no evidence ledger means no verified vessel), warns about unreviewed geofences,
writes to `reports/research/`, does **not** compute event accuracy (no reference labels), and
skips `train`/`evaluate` while the real-data modelling gate is closed (`modeling_status.json`). The gate
recomputes the validated-visit dataset from the registry/evidence ledger, the detector outputs and the
human review labels every time. It needs distinct verified vessels, validated visits, accepting reviewers,
double review and independent confirmation, and no stored file can open it
(`portpulse.datasets.validation_state`).

## Layout

```
configs/      demo.yaml, research.yaml (template), data_sources.yml (provenance register)
geofences/    versioned GeoJSON + MANIFEST: v0.1.0-provisional (demo) ... v0.4.0-enc (frozen for all real-data results)
src/portpulse ingestion · quality · vessels · geography · events · features · modeling ·
              simulation · evaluation · reporting · synthetic · pipeline.py · cli.py
app/          Streamlit dashboard (8 pages): pages 1-6 read pipeline outputs, pages 7-8 read saved real-AIS reports
tests/        unit + integration (the integration suite runs the real pipeline on a 45-day window)
docs/         methodology, event definitions, evidence tiers, pre-registrations (public_proxy_protocol.md),
              limitations, real-data requirements, portfolio/ (v1.0 overview, reproducibility, results, slides, checklist)
reports/      final_research_report.md (v1.0, real AIS); research_report.md, generated_results.md, tables/,
              figures/ (SYNTHETIC demo); research/ (all real-AIS outputs)
scripts/      real-data analyses: run_proxy_track, run_pilot_2023, run_expansion_model_2023,
              audit_feature_leakage_2023, analyse_target_feasibility, run_dwell_2023, bts_benchmark
```

## Scientific safeguards built into the code

- Ground truth lives in its own directory; a test fails if reconstruction code references it.
- Suspicious AIS rows are flagged, not deleted; exclusions are counted by reason.
- Only `verified_container` vessels enter the primary cohort; unknowns are never promoted.
- Events carry earliest/latest plausible times; wide intervals remove a visit from the primary analysis.
- Features pass a declared-and-empirical availability audit, and a test rebuilds the pipeline
  from AIS truncated at prediction time to confirm features do not change.
- Splits are chronological with purging; the test period is scored once.
- Every table, figure and dashboard chart produced in demo mode is labelled synthetic.
- The simulation checks its invariants on every run and is labelled exploratory.
- Each upstream step records the hashes of its inputs, configuration, code and outputs (`portpulse.datasets.lineage`).
  The real-data modelling gate fails closed if any of them changed afterwards.
- Real-data experiments are pre-registered before their AIS is downloaded, and each test period is scored once.

## What the demo run shows (synthetic)

See `reports/research_report.md` for the discussion and `reports/generated_results.md` for
every table. Two results worth knowing before you read further: with the destination unknown,
the tuned models do **not** beat the median baseline on test MAE, and the 90 % prediction
intervals cover only 64 % of the later test period. Both are reported as they came out.

## Deployment note

The dashboard is a plain Streamlit app. To host it, run the pipeline in the build step and
start `streamlit run app/Home.py`; set `PORTPULSE_CONFIG` to choose the configuration. Do not
deploy real-data outputs publicly without checking the data licence.
