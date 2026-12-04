# Reproducibility guide (v1.0)

All inputs are public. Raw data are not in Git (`data/` is ignored). Download them, check them against the recorded
SHA-256 values, and run the steps below in order. Python ≥ 3.11 and `uv` are required; versions are pinned in
`uv.lock`.

```bash
uv sync
uv run pytest                      # full suite; expect all tests to pass (see RELEASE_CHECKLIST_v1.0.md)
uv run portpulse run all           # synthetic demo (configs/demo.yaml), ~1 min
uv run streamlit run app/Home.py   # dashboard
```

The synthetic demo is deterministic (seed 20310101). Re-running it leaves `reports/tables`, `reports/figures` and
`reports/generated_results.md` byte-identical.

## 1. Public inputs

| Input | Where | Check |
|---|---|---|
| MarineCadastre daily AIS 2023 | `https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/AIS_2023_MM_DD.zip` | sha256: `reports/research/expansion_2023/MANIFEST.sha256` (§10 blocks), `reports/research/dwell_2023/MANIFEST.sha256` (§11 window), `configs/data_sources.yml` (pilot) |
| MarineCadastre daily AIS 2024 (proxy track) | see `configs/data_sources.yml` | as recorded there |
| USACE Vessel Entrances & Clearances 2023 | `https://ndclibrary.sec.usace.army.mil/api/download?id=5c8077e4-23a6-4cb2-e9a5-86272e6fd2ca&filename=Entrances_Clearances_2023.xlsx&token=` → `data/raw/usace_ec/` | sha256 `1605e49d6730245e8f525e58f92c4f88afe4a302902568c3572b4b3db6bee2cc` |
| BTS Port Data / container dwell | `https://data.bts.gov/api/views/5rpz-kgm9/rows.csv?accessType=DOWNLOAD`, `https://data.bts.gov/api/views/nfsh-p62e/rows.csv?accessType=DOWNLOAD` → `data/raw/bts/` (file names in `configs/data_sources.yml`) | sha256 in `configs/data_sources.yml` |

Each daily AIS file is clipped to the study box with a recorded provenance file (row counts and any malformed rows):

```bash
uv run portpulse clip data/raw/ais/original_2023/AIS_2023_06_13.zip data/raw/ais/clipped_2023/ais-2023-06-13.csv
```

## 2. Where each day goes

| Study | Days | Clipped files go to | Config |
|---|---|---|---|
| 2023 pilot (§8) | 2023-06-13..15 | `data/raw/ais/clipped_2023/` | `configs/research_2023.yaml` |
| §10 blocks | B1 01-17..23, B2 03-14..20, B3 05-09..15, B4 08-15..21, B5 11-14..20 | `data/raw/ais/clipped_2023_blocks/B*/` | `configs/research_2023_blocks/B*.yaml` |
| §11 dwell window | 2023-11-27..12-24 | `data/raw/ais/clipped_2023_dwell/days/`, symlinked into `E1/` (11-27..12-10), `E2/` (12-04..12-17) and `E3/` (12-11..12-24) | `configs/research_2023_dwell/E*.yaml` |

## 3. Pipeline per window, then the analyses

```bash
# frozen detector on each window (ingest -> quality -> cohort -> events), then tiers and descriptive outputs
for c in configs/research_2023.yaml configs/research_2023_blocks/B{1,2,3,4,5}.yaml configs/research_2023_dwell/E{1,2,3}.yaml; do
  for s in ingest quality cohort events; do uv run portpulse run $s --config $c; done
  uv run python scripts/run_pilot_2023.py --config $c
done

uv run python scripts/run_expansion_model_2023.py      # Outcome B: §10 holdout (test week scored once)
uv run python scripts/audit_feature_leakage_2023.py    # Outcome B: time-truncated leakage audit (~1 h)
uv run python scripts/analyse_target_feasibility.py    # why the target is ~2.3 h
uv run python scripts/run_dwell_2023.py                # Outcome C: dwell (KM/IPCW), occupancy, gate
uv run python scripts/bts_benchmark.py                 # aggregate context
uv run python scripts/run_proxy_track.py               # 2024 proxy track (needs the 2024 windows)
```

**Memory.** A detector run needs about 2 GB per week of NY/NJ AIS. That is why §11 uses 14-day processing windows.

## 4. Integrity checks built in

* **Frozen artifacts.** Geofence versions match `geofences/MANIFEST.sha256`, and the 2024 stop clusters are checked
  against their recorded hash before reuse. `tests/unit/test_frozen_artifacts.py` checks that every real-data config
  changes only paths and the pilot block.
* **Lineage.** Each pipeline step writes `lineage_<step>.json` (input, config, code and output hashes). The strict
  modelling gate fails closed on any mismatch.
* **Pre-registrations.** `docs/public_proxy_protocol.md` §8–§11. Their commits precede the downloads:
  `c4d0a3d` (§8), `4543b5f` and `6f07b35` (§10), `7109bf0` (§11).
