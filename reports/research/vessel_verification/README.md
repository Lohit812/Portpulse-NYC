# Vessel verification packet (real data)

`lookup_packet.csv` lists 118 MMSIs observed in the three real AIS windows
(2024-06-11..13, 2024-06-25..27, 2024-10-15..17) that are worth a manual registry look-up.
Built 2026-11-12 with `portpulse vessel-packet` from MarineCadastre AIS (CC0) and geofence v0.4.0-enc.

* Every `declared_*` column is AIS self-declaration. **Not evidence of vessel type or identity.**
* `link_must_cover_utc` is the period the MMSI↔IMO link must be shown valid for.
* The human columns (`type_source` … `reviewer_notes`) are blank: **no look-up has been performed.**
  Fill them only from your own look-ups; the procedure is `docs/vessel_lookup_procedure.md`.
* Captures and the ledger live in `data/raw/` (git-ignored; registry terms forbid redistribution).

Status at build: 0 verified, 0 looked up, 118 not looked up.

## Added 2026-11-12 (round 6)
* `priority_verification_worklist.csv`: the 15 highest-priority vessels, with exact search steps
  (GISIS/Equasis for type, MARS for the link, Equasis history where an identity change is suspected),
  the required link period, pre-screen hints, and blank human fields. `verification_status` = `pending_manual_lookup`.
* `prescreen_public_sources_2026-11-12.csv`: an AI-assisted public-web pre-screen of the same 15. **Not evidence,
  and never entered in the ledger.** Outcomes: 9 `likely_container_pending_registry`, 5
  `identity_history_needed`, 1 `likely_not_container` (NOWOWIEJSKI). The URLs are the pages whose search
  snippets were read on 2026-11-12. The pages were not opened or captured.
