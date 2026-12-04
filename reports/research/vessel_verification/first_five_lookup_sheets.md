# Manual registry look-up sheets: first 5 priority vessels

Prepared 2026-11-12 from `priority_verification_worklist.csv`. **No look-up has been performed.** Nothing on these sheets is evidence until a named person has done the search, saved the page and recorded it.

**Before you start**
* Use your own IMO GISIS and Equasis accounts, under their terms. Search by hand only: no scripts, extensions or bulk export. ITU MARS needs no account.
* Make a private folder, `~/portpulse_captures/`. Captures are copied into `data/raw/vessel_evidence/` (git-ignored) by `register-evidence`. Do not commit or share them, because the registry terms restrict redistribution.
* Do not edit a PDF after saving it. Its SHA-256 is recorded, and any change makes the evidence fail.
* Times are UTC. Each sheet gives the period the MMSI↔IMO link must cover. It is the union of all the windows in which the MMSI was observed.

**After the look-ups**, run `uv run python scripts/process_vessel_evidence.py`. It applies the fail-closed evidence rule in every real window, prints each registry row's status and problems, records the validation manifest and history, and rebuilds the validated-visit dataset.

---
## Rank 1: WAN HAI A10 (AIS-declared IMO 9555125, MMSI 563187400)

| Field | Value |
|---|---|
| MMSI observed in AIS | `563187400` |
| IMO / name / call sign declared in AIS (**not evidence**) | 9555125 / WAN HAI A10 / 9V7410 |
| AIS windows | 2024-06-25..2024-06-27;2024-10-15..2024-10-17 |
| **Link must be shown valid for** | `2024-06-25T11:12:36Z` to `2024-10-17T23:38:21Z` (every AIS observation) |
| Public pre-screen hint (**not evidence**) | likely_container_pending_registry — Built 2023; sources pair IMO 9555125 with MMSI 563187400 (current). |

**A. Ship type (IMO GISIS; Equasis as alternative).**
1. Open https://gisis.imo.org/Public/SHIPS/Default.aspx, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `9555125`.
2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.
3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on (they show the URL and date) and save it as `~/portpulse_captures/rank01_9555125_type_gisis_<YYYYMMDD>.pdf`.
4. Record it (replace the <…> values with what you saw):

```bash
uv run portpulse register-evidence --kind vessel_type --source-name "IMO GISIS" \
  --capture ~/portpulse_captures/rank01_9555125_type_gisis_<YYYYMMDD>.pdf --source-record "<https URL of the GISIS result page>" \
  --retrieved-date <YYYY-MM-DD> --imo 9555125 --observed-value "<ship type exactly as shown>" \
  --reviewer "<your full name>"
```

**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**
1. Open https://www.itu.int/mmsapp/ShipStation/list. In *MMSI* enter `563187400` and press *Submit Query*.
2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as `~/portpulse_captures/rank01_9555125_link_mars_563187400_<YYYYMMDD>.pdf`.
3. Clear the query, enter `9555125` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and save the page as `~/portpulse_captures/rank01_9555125_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: it may be a later assignment, so do step C.
4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start date is stated, leave `--valid-from` blank. The link will then not verify for 2024-06-25; this is intended (policy question in docs/vessel_lookup_procedure.md).

```bash
uv run portpulse register-evidence --kind identifier_link --source-name "ITU MARS" \
  --capture ~/portpulse_captures/rank01_9555125_link_mars_563187400_<YYYYMMDD>.pdf --source-record "<https URL of the MARS result>" \
  --retrieved-date <YYYY-MM-DD> --imo 9555125 --mmsi 563187400 --observed-value "MMSI=563187400;IMO=9555125" \
  --valid-from "<as stated, or leave empty>" --valid-to "<as stated, or leave empty>" --reviewer "<your full name>"
```

**C. Identity history (only if step B3 shows a different MMSI, or no start date is stated).**
In Equasis (https://www.equasis.org) open IMO `9555125` and its ship history (name, flag and call-sign changes with dates). Record when MMSI `563187400` started and ended, as stated. If the source gives a dated period, register a second `identifier_link` row from **Equasis** with those dates. Its capture is `~/portpulse_captures/rank01_9555125_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own link row and its own registry row. The rule accepts successive non-overlapping periods only.

**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row from C. The type and link rows must come from different sources.

```bash
uv run portpulse add-registry-row --imo 9555125 --mmsi 563187400 --vessel-name "<name as in the registry>" \
  --category <container | tanker | bulk_carrier | passenger | ro_ro | tug | fishing | other> --type-evidence EV<nnnn> --link-evidence EV<nnnn> \
  --valid-from <link start as stated> --valid-to <link end as stated> \
  --reviewer "<your full name>" --verification-date <YYYY-MM-DD>
```

**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / `record_not_found` / `source_unavailable` / `inconclusive`.

---

## Rank 2: APL QINGDAO (AIS-declared IMO 9461893, MMSI 215558000)

| Field | Value |
|---|---|
| MMSI observed in AIS | `215558000` |
| IMO / name / call sign declared in AIS (**not evidence**) | 9461893 / APL QINGDAO / 9HA5178 |
| AIS windows | 2024-06-11..2024-06-13 |
| **Link must be shown valid for** | `2024-06-11T16:22:16Z` to `2024-06-13T23:56:12Z` (every AIS observation) |
| Public pre-screen hint (**not evidence**) | identity_history_needed — flag change indicated: a 2014 spotter page lists call sign 9V9376, flag Singapore; current call sign 9HA5178, Malta; Earlier Singapore registration implies an earlier MMSI; date of change to Malta (MMSI 215558000) unknown. AIS was observed 2024-06; check that 215558000 was assigned by then. |

**A. Ship type (IMO GISIS; Equasis as alternative).**
1. Open https://gisis.imo.org/Public/SHIPS/Default.aspx, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `9461893`.
2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.
3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on (they show the URL and date) and save it as `~/portpulse_captures/rank02_9461893_type_gisis_<YYYYMMDD>.pdf`.
4. Record it (replace the <…> values with what you saw):

```bash
uv run portpulse register-evidence --kind vessel_type --source-name "IMO GISIS" \
  --capture ~/portpulse_captures/rank02_9461893_type_gisis_<YYYYMMDD>.pdf --source-record "<https URL of the GISIS result page>" \
  --retrieved-date <YYYY-MM-DD> --imo 9461893 --observed-value "<ship type exactly as shown>" \
  --reviewer "<your full name>"
```

**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**
1. Open https://www.itu.int/mmsapp/ShipStation/list. In *MMSI* enter `215558000` and press *Submit Query*.
2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as `~/portpulse_captures/rank02_9461893_link_mars_215558000_<YYYYMMDD>.pdf`.
3. Clear the query, enter `9461893` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and save the page as `~/portpulse_captures/rank02_9461893_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: it may be a later assignment, so do step C.
4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start date is stated, leave `--valid-from` blank. The link will then not verify for 2024-06-11; this is intended (policy question in docs/vessel_lookup_procedure.md).

```bash
uv run portpulse register-evidence --kind identifier_link --source-name "ITU MARS" \
  --capture ~/portpulse_captures/rank02_9461893_link_mars_215558000_<YYYYMMDD>.pdf --source-record "<https URL of the MARS result>" \
  --retrieved-date <YYYY-MM-DD> --imo 9461893 --mmsi 215558000 --observed-value "MMSI=215558000;IMO=9461893" \
  --valid-from "<as stated, or leave empty>" --valid-to "<as stated, or leave empty>" --reviewer "<your full name>"
```

**C. Identity history (required for this vessel).**
In Equasis (https://www.equasis.org) open IMO `9461893` and its ship history (name, flag and call-sign changes with dates). Record when MMSI `215558000` started and ended, as stated. If the source gives a dated period, register a second `identifier_link` row from **Equasis** with those dates. Its capture is `~/portpulse_captures/rank02_9461893_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own link row and its own registry row. The rule accepts successive non-overlapping periods only.

**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row from C. The type and link rows must come from different sources.

```bash
uv run portpulse add-registry-row --imo 9461893 --mmsi 215558000 --vessel-name "<name as in the registry>" \
  --category <container | tanker | bulk_carrier | passenger | ro_ro | tug | fishing | other> --type-evidence EV<nnnn> --link-evidence EV<nnnn> \
  --valid-from <link start as stated> --valid-to <link end as stated> \
  --reviewer "<your full name>" --verification-date <YYYY-MM-DD>
```

**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / `record_not_found` / `source_unavailable` / `inconclusive`.

---

## Rank 3: ONE FALCON (AIS-declared IMO 9741425, MMSI 431792000)

| Field | Value |
|---|---|
| MMSI observed in AIS | `431792000` |
| IMO / name / call sign declared in AIS (**not evidence**) | 9741425 / ONE FALCON / 7KGU |
| AIS windows | 2024-06-11..2024-06-13;2024-06-25..2024-06-27 |
| **Link must be shown valid for** | `2024-06-11T14:33:56Z` to `2024-06-27T22:24:12Z` (every AIS observation) |
| Public pre-screen hint (**not evidence**) | likely_container_pending_registry — renamed from NYK FALCON (2020 per one aggregator); Name change does not by itself imply an MMSI change; confirm. |

**A. Ship type (IMO GISIS; Equasis as alternative).**
1. Open https://gisis.imo.org/Public/SHIPS/Default.aspx, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `9741425`.
2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.
3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on (they show the URL and date) and save it as `~/portpulse_captures/rank03_9741425_type_gisis_<YYYYMMDD>.pdf`.
4. Record it (replace the <…> values with what you saw):

```bash
uv run portpulse register-evidence --kind vessel_type --source-name "IMO GISIS" \
  --capture ~/portpulse_captures/rank03_9741425_type_gisis_<YYYYMMDD>.pdf --source-record "<https URL of the GISIS result page>" \
  --retrieved-date <YYYY-MM-DD> --imo 9741425 --observed-value "<ship type exactly as shown>" \
  --reviewer "<your full name>"
```

**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**
1. Open https://www.itu.int/mmsapp/ShipStation/list. In *MMSI* enter `431792000` and press *Submit Query*.
2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as `~/portpulse_captures/rank03_9741425_link_mars_431792000_<YYYYMMDD>.pdf`.
3. Clear the query, enter `9741425` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and save the page as `~/portpulse_captures/rank03_9741425_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: it may be a later assignment, so do step C.
4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start date is stated, leave `--valid-from` blank. The link will then not verify for 2024-06-11; this is intended (policy question in docs/vessel_lookup_procedure.md).

```bash
uv run portpulse register-evidence --kind identifier_link --source-name "ITU MARS" \
  --capture ~/portpulse_captures/rank03_9741425_link_mars_431792000_<YYYYMMDD>.pdf --source-record "<https URL of the MARS result>" \
  --retrieved-date <YYYY-MM-DD> --imo 9741425 --mmsi 431792000 --observed-value "MMSI=431792000;IMO=9741425" \
  --valid-from "<as stated, or leave empty>" --valid-to "<as stated, or leave empty>" --reviewer "<your full name>"
```

**C. Identity history (only if step B3 shows a different MMSI, or no start date is stated).**
In Equasis (https://www.equasis.org) open IMO `9741425` and its ship history (name, flag and call-sign changes with dates). Record when MMSI `431792000` started and ended, as stated. If the source gives a dated period, register a second `identifier_link` row from **Equasis** with those dates. Its capture is `~/portpulse_captures/rank03_9741425_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own link row and its own registry row. The rule accepts successive non-overlapping periods only.

**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row from C. The type and link rows must come from different sources.

```bash
uv run portpulse add-registry-row --imo 9741425 --mmsi 431792000 --vessel-name "<name as in the registry>" \
  --category <container | tanker | bulk_carrier | passenger | ro_ro | tug | fishing | other> --type-evidence EV<nnnn> --link-evidence EV<nnnn> \
  --valid-from <link start as stated> --valid-to <link end as stated> \
  --reviewer "<your full name>" --verification-date <YYYY-MM-DD>
```

**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / `record_not_found` / `source_unavailable` / `inconclusive`.

---

## Rank 4: NOWOWIEJSKI (AIS-declared IMO 9710189, MMSI 212715000)

| Field | Value |
|---|---|
| MMSI observed in AIS | `212715000` |
| IMO / name / call sign declared in AIS (**not evidence**) | 9710189 / NOWOWIEJSKI / 5BKW4 |
| AIS windows | 2024-06-11..2024-06-13 |
| **Link must be shown valid for** | `2024-06-11T00:01:04Z` to `2024-06-13T23:59:08Z` (every AIS observation) |
| Public pre-screen hint (**not evidence**) | likely_not_container — public pages list both 212715000 (Cyprus, call sign 5BKW4) and 636023137 (Liberia, call sign 5LMD7); AIS declared type 70 and 189 m and it was stationary in the Newark/Elizabeth terminal zone, but no public source describes it as a container ship. Example of why declared AIS type is not evidence and why berth zones overlap non-container berths. |

**A. Ship type (IMO GISIS; Equasis as alternative).**
1. Open https://gisis.imo.org/Public/SHIPS/Default.aspx, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `9710189`.
2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.
3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on (they show the URL and date) and save it as `~/portpulse_captures/rank04_9710189_type_gisis_<YYYYMMDD>.pdf`.
4. Record it (replace the <…> values with what you saw):

```bash
uv run portpulse register-evidence --kind vessel_type --source-name "IMO GISIS" \
  --capture ~/portpulse_captures/rank04_9710189_type_gisis_<YYYYMMDD>.pdf --source-record "<https URL of the GISIS result page>" \
  --retrieved-date <YYYY-MM-DD> --imo 9710189 --observed-value "<ship type exactly as shown>" \
  --reviewer "<your full name>"
```

**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**
1. Open https://www.itu.int/mmsapp/ShipStation/list. In *MMSI* enter `212715000` and press *Submit Query*.
2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as `~/portpulse_captures/rank04_9710189_link_mars_212715000_<YYYYMMDD>.pdf`.
3. Clear the query, enter `9710189` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and save the page as `~/portpulse_captures/rank04_9710189_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: it may be a later assignment, so do step C.
4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start date is stated, leave `--valid-from` blank. The link will then not verify for 2024-06-11; this is intended (policy question in docs/vessel_lookup_procedure.md).

```bash
uv run portpulse register-evidence --kind identifier_link --source-name "ITU MARS" \
  --capture ~/portpulse_captures/rank04_9710189_link_mars_212715000_<YYYYMMDD>.pdf --source-record "<https URL of the MARS result>" \
  --retrieved-date <YYYY-MM-DD> --imo 9710189 --mmsi 212715000 --observed-value "MMSI=212715000;IMO=9710189" \
  --valid-from "<as stated, or leave empty>" --valid-to "<as stated, or leave empty>" --reviewer "<your full name>"
```

**C. Identity history (required for this vessel).**
In Equasis (https://www.equasis.org) open IMO `9710189` and its ship history (name, flag and call-sign changes with dates). Record when MMSI `212715000` started and ended, as stated. If the source gives a dated period, register a second `identifier_link` row from **Equasis** with those dates. Its capture is `~/portpulse_captures/rank04_9710189_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own link row and its own registry row. The rule accepts successive non-overlapping periods only.

**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row from C. The type and link rows must come from different sources.

```bash
uv run portpulse add-registry-row --imo 9710189 --mmsi 212715000 --vessel-name "<name as in the registry>" \
  --category other --type-evidence EV<nnnn> --link-evidence EV<nnnn> \
  --valid-from <link start as stated> --valid-to <link end as stated> \
  --reviewer "<your full name>" --verification-date <YYYY-MM-DD>
```

> The pre-screen describes this ship as general cargo / multipurpose. If the registry agrees, record that type, with `--category other` (general cargo is not one of the frozen rules' decisive categories; the exact type stays in the type-evidence row). The vessel then becomes `verified_non_container` and is excluded from the cohort, which is useful evidence that the terminal zone also captures non-container ships. Never record it as container unless the registry says so.

**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / `record_not_found` / `source_unavailable` / `inconclusive`.

---

## Rank 5: MAERSK SHAMS (AIS-declared IMO 9726669, MMSI 563006800)

| Field | Value |
|---|---|
| MMSI observed in AIS | `563006800` |
| IMO / name / call sign declared in AIS (**not evidence**) | 9726669 / MAERSK SHAMS / 9V5255 |
| AIS windows | 2024-06-25..2024-06-27 |
| **Link must be shown valid for** | `2024-06-25T00:00:41Z` to `2024-06-27T23:57:42Z` (every AIS observation) |
| Public pre-screen hint (**not evidence**) | likely_container_pending_registry — former name MATISSE (2015, per one aggregator) |

**A. Ship type (IMO GISIS; Equasis as alternative).**
1. Open https://gisis.imo.org/Public/SHIPS/Default.aspx, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `9726669`.
2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.
3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on (they show the URL and date) and save it as `~/portpulse_captures/rank05_9726669_type_gisis_<YYYYMMDD>.pdf`.
4. Record it (replace the <…> values with what you saw):

```bash
uv run portpulse register-evidence --kind vessel_type --source-name "IMO GISIS" \
  --capture ~/portpulse_captures/rank05_9726669_type_gisis_<YYYYMMDD>.pdf --source-record "<https URL of the GISIS result page>" \
  --retrieved-date <YYYY-MM-DD> --imo 9726669 --observed-value "<ship type exactly as shown>" \
  --reviewer "<your full name>"
```

**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**
1. Open https://www.itu.int/mmsapp/ShipStation/list. In *MMSI* enter `563006800` and press *Submit Query*.
2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as `~/portpulse_captures/rank05_9726669_link_mars_563006800_<YYYYMMDD>.pdf`.
3. Clear the query, enter `9726669` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and save the page as `~/portpulse_captures/rank05_9726669_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: it may be a later assignment, so do step C.
4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start date is stated, leave `--valid-from` blank. The link will then not verify for 2024-06-25; this is intended (policy question in docs/vessel_lookup_procedure.md).

```bash
uv run portpulse register-evidence --kind identifier_link --source-name "ITU MARS" \
  --capture ~/portpulse_captures/rank05_9726669_link_mars_563006800_<YYYYMMDD>.pdf --source-record "<https URL of the MARS result>" \
  --retrieved-date <YYYY-MM-DD> --imo 9726669 --mmsi 563006800 --observed-value "MMSI=563006800;IMO=9726669" \
  --valid-from "<as stated, or leave empty>" --valid-to "<as stated, or leave empty>" --reviewer "<your full name>"
```

**C. Identity history (only if step B3 shows a different MMSI, or no start date is stated).**
In Equasis (https://www.equasis.org) open IMO `9726669` and its ship history (name, flag and call-sign changes with dates). Record when MMSI `563006800` started and ended, as stated. If the source gives a dated period, register a second `identifier_link` row from **Equasis** with those dates. Its capture is `~/portpulse_captures/rank05_9726669_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own link row and its own registry row. The rule accepts successive non-overlapping periods only.

**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row from C. The type and link rows must come from different sources.

```bash
uv run portpulse add-registry-row --imo 9726669 --mmsi 563006800 --vessel-name "<name as in the registry>" \
  --category <container | tanker | bulk_carrier | passenger | ro_ro | tug | fishing | other> --type-evidence EV<nnnn> --link-evidence EV<nnnn> \
  --valid-from <link start as stated> --valid-to <link end as stated> \
  --reviewer "<your full name>" --verification-date <YYYY-MM-DD>
```

**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / `record_not_found` / `source_unavailable` / `inconclusive`.

---
