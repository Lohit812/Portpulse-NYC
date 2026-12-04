# Manual vessel look-up procedure

This is how a **person** establishes that an AIS MMSI belongs to a container ship. Software
prepares the list and checks the record; it never performs a look-up, and nothing in this
repository is a substitute for one. As of 2026-11-12 **no registry look-up has been performed**: the
registry and evidence ledger do not exist, so every real vessel is `unknown`.

**Start here:** `reports/research/vessel_verification/first_five_lookup_sheets.md`. It gives step-by-step searches,
capture file names and ready-to-fill commands for the first five vessels (WAN HAI A10, APL QINGDAO, ONE FALCON,
NOWOWIEJSKI, MAERSK SHAMS). The full priority list is `priority_verification_worklist.csv` (15 vessels).
Record captures with `portpulse register-evidence` and registry rows with `portpulse add-registry-row` (it refuses
rows whose evidence ids are missing or belong to another IMO/MMSI). Then run
`uv run python scripts/process_vessel_evidence.py`. It applies the fail-closed rule in all three windows and rebuilds
the validated dataset.
Each row gives the exact GISIS / Equasis / MARS searches, the period the link must cover, a history
step where an identity change is suspected, and blank fields for your results.

### What was attempted on 2026-11-12 (and why it does not count)
* **ITU MARS** (public): the ship-station search is an interactive form (fields Ship Name, MMSI, Call
  Sign, Ship (Vessel) Identification Number, …; results show an *Update Date*, i.e. the current record).
  No automated query was attempted.
* **IMO GISIS, Equasis**: require a personal account; not accessed.
* **Public pre-screen** (`prescreen_public_sources_2026-11-12.csv`): an AI-assisted web search of 15
  priority vessels, reading search-result snippets from aggregator and news pages. It is **not evidence**
  (not an accepted source, no capture, not a named reviewer, current-state pages). It is a hint for the
  reviewer: NOWOWIEJSKI (MMSI 212715000) is described as a general-cargo/multipurpose ship, not a container
  ship; YM WARMTH and ZIM RUBY later moved to Singapore MMSIs; APL QINGDAO, NELE MAERSK and CCNI ANDES show
  signs of earlier assignments; CSCL CALLAO was later renamed. These are exactly the cases the
  interval-aware MMSI rule handles: the 2024 MMSI must be shown valid **for 2024**.

## What you need

* The packet: `reports/research/vessel_verification/lookup_packet.csv` (118 MMSIs from the three
  real windows; built by `portpulse vessel-packet`). Work in `packet_rank` order. Tier A = declared
  AIS cargo type and stationary inside a v0.4.0 terminal zone; tier B = stationary at a terminal,
  other declared type; tier C = declared cargo type ≥150 m, never stationary at a terminal.
  The `declared_*` columns are what the ship transmits. They tell you **what to search for**; they
  are never evidence.
* Your own free accounts on the sources below, used under their terms (read and keep the terms
  you accepted). Do not use scripts, browser automation or bulk export against them.

| Evidence | Accepted sources (exact `source_name`) | URL must be on |
|---|---|---|
| Ship type for an IMO number | `IMO GISIS`, `Equasis` | gisis.imo.org, equasis.org |
| MMSI ↔ IMO link and its validity period | `ITU MARS`, `Equasis`, `IMO GISIS` — a **different** source from the type evidence | itu.int, equasis.org, gisis.imo.org |

## Steps for one packet row

1. Search the type source by the declared IMO. Confirm the name/call sign are plausible for the
   AIS declaration; if not, note it, record outcome `identity_mismatch`, and stop for that row.
2. Save the result page as PDF or PNG (browser print-to-PDF is fine). Do not edit it.
3. Record it:
   ```bash
   uv run portpulse register-evidence --config configs/research.yaml \
     --capture ~/Downloads/gisis_9461893.pdf --kind vessel_type --source-name "IMO GISIS" \
     --source-record "<the record's https URL>" --retrieved-date 2026-11-20 --imo 9461893 \
     --observed-value "<ship type exactly as shown>" --reviewer "<your full name>"
   ```
   The command copies the capture into `data/raw/vessel_evidence/` (git-ignored: these pages may not
   be redistributed), stores its SHA-256, gives it an id (`EV0001`, …) and prints any rule problem.
   It refuses an unnamed or automated reviewer and a capture that does not exist.
4. Search a *different* source for the MMSI. Record what it shows as
   `--kind identifier_link --observed-value "MMSI=<mmsi>;IMO=<imo>"`, with `--valid-from` /
   `--valid-to` **only as the source itself states them**.
5. Add one row to `data/raw/vessel_registry.csv` (columns in `configs/vessel_registry_template.csv`)
   citing the two evidence ids, with `source_confidence=high` only if both rows printed no problem.
6. Run `uv run portpulse check-registry --config configs/research.yaml`. The pipeline applies the same
   check (`build_real_cohort`) in `step_cohort` and in the pilot; a failing row is demoted, never verified.

Record negative outcomes too (`not_container`, `record_not_found`, `source_unavailable`,
`inconclusive`) in the packet's `lookup_outcome` column. Absence from MARS is not evidence of anything.

## Successive MMSIs (flag changes)

Record each MMSI period as its own `identifier_link` row with the start and end **as the source states
them**, and give the registry one row per MMSI period. The rule accepts successive, non-overlapping,
fully evidenced assignments, rejects overlapping ones, and treats missing dates or invalid identifiers as
unresolved conflicts.

## Open policy question (needs the research lead)

The rule requires the link's validity period to cover the AIS observations (June and October 2024).
Registries mostly show the **current** assignment. If a source does not state when the MMSI
assignment began, leave `--valid-from` blank: the row will then fail, which is the intended
fail-closed behaviour. Whether a current-state link plus an unchanged ship history (name, flag,
call sign) since the AIS date should be accepted is a methodological decision that has **not** been
made; the code does not make it.
