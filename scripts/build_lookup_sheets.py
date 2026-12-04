"""Printable manual look-up sheets for the first N priority vessels (no source is contacted).

    uv run python scripts/build_lookup_sheets.py --first 5

Writes reports/research/vessel_verification/first_five_lookup_sheets.md from
priority_verification_worklist.csv. Every value on a sheet is either AIS self-declaration (labelled
"not evidence"), the required validity period computed from the AIS, or a blank for the reviewer.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "reports/research/vessel_verification"
GISIS = "https://gisis.imo.org/Public/SHIPS/Default.aspx"
EQUASIS = "https://www.equasis.org"
MARS = "https://www.itu.int/mmsapp/ShipStation/list"


def sheet(r) -> str:
    imo, mmsi, rank = int(r["ais_declared_imo"]), int(r["mmsi"]), int(r["packet_rank"])
    start, end = (x.strip() for x in str(r["link_must_cover_utc"]).split(".."))
    cap = f"~/portpulse_captures/rank{rank:02d}_{imo}"
    history = r["prescreen_outcome"] == "identity_history_needed" or (pd.notna(r["prescreen_identity_flags"]) and str(r["prescreen_identity_flags"]).strip() != "")
    not_container = r["prescreen_outcome"] == "likely_not_container"
    flags = "; ".join(str(r[c]) for c in ("prescreen_identity_flags", "name_change_indications", "prescreen_notes")
                      if pd.notna(r[c]) and str(r[c]).strip())
    out = [f"## Rank {rank}: {r['ais_declared_name']} (AIS-declared IMO {imo}, MMSI {mmsi})", "",
           "| Field | Value |", "|---|---|",
           f"| MMSI observed in AIS | `{mmsi}` |",
           f"| IMO / name / call sign declared in AIS (**not evidence**) | {imo} / {r['ais_declared_name']} / {r['declared_call_sign']} |",
           f"| AIS windows | {r['windows_observed']} |",
           f"| **Link must be shown valid for** | `{start}` to `{end}` (every AIS observation) |",
           f"| Public pre-screen hint (**not evidence**) | {r['prescreen_outcome']}{' — ' + flags if flags else ''} |", "",
           "**A. Ship type (IMO GISIS; Equasis as alternative).**",
           f"1. Open {GISIS}, sign in with your own account, choose *Ship and Company Particulars*, search IMO number `{imo}`.",
           "2. Check that the name/call sign are plausible for the AIS declaration. If not, stop: outcome `identity_mismatch`.",
           "3. Note the ship type exactly as displayed. Print the page to PDF with the browser's *headers and footers* on "
           f"(they show the URL and date) and save it as `{cap}_type_gisis_<YYYYMMDD>.pdf`.",
           "4. Record it (replace the <…> values with what you saw):", "",
           "```bash",
           f"uv run portpulse register-evidence --kind vessel_type --source-name \"IMO GISIS\" \\\n"
           f"  --capture {cap}_type_gisis_<YYYYMMDD>.pdf --source-record \"<https URL of the GISIS result page>\" \\\n"
           f"  --retrieved-date <YYYY-MM-DD> --imo {imo} --observed-value \"<ship type exactly as shown>\" \\\n"
           "  --reviewer \"<your full name>\"",
           "```", "",
           "**B. MMSI ↔ IMO link (ITU MARS; must be a different source from A).**",
           f"1. Open {MARS}. In *MMSI* enter `{mmsi}` and press *Submit Query*.",
           "2. Note *Ship Name*, *Ship (Vessel) Identification Number* and *Update Date*. Print to PDF as "
           f"`{cap}_link_mars_{mmsi}_<YYYYMMDD>.pdf`.",
           f"3. Clear the query, enter `{imo}` in *Ship (Vessel) Identification Number*, and submit. Note any MMSI listed and "
           f"save the page as `{cap}_link_mars_imo_<YYYYMMDD>.pdf`. A different MMSI here is not a contradiction by itself: "
           "it may be a later assignment, so do step C.",
           "4. Record the link with the validity dates **only as the source states them**. If the source shows the assignment as "
           "current, you may enter your retrieval date as `--valid-to`, because the page shows it was valid on that day. If no start "
           f"date is stated, leave `--valid-from` blank. The link will then not verify for {start[:10]}; this is intended "
           "(policy question in docs/vessel_lookup_procedure.md).", "",
           "```bash",
           f"uv run portpulse register-evidence --kind identifier_link --source-name \"ITU MARS\" \\\n"
           f"  --capture {cap}_link_mars_{mmsi}_<YYYYMMDD>.pdf --source-record \"<https URL of the MARS result>\" \\\n"
           f"  --retrieved-date <YYYY-MM-DD> --imo {imo} --mmsi {mmsi} --observed-value \"MMSI={mmsi};IMO={imo}\" \\\n"
           "  --valid-from \"<as stated, or leave empty>\" --valid-to \"<as stated, or leave empty>\" --reviewer \"<your full name>\"",
           "```", ""]
    out += [("**C. Identity history (required for this vessel).**" if history else
             "**C. Identity history (only if step B3 shows a different MMSI, or no start date is stated).**"),
                f"In Equasis ({EQUASIS}) open IMO `{imo}` and its ship history (name, flag and call-sign changes with dates). "
                f"Record when MMSI `{mmsi}` started and ended, as stated. If the source gives a dated period, register a "
                "second `identifier_link` row from **Equasis** with those dates. Its capture is "
                f"`{cap}_history_equasis_<YYYYMMDD>.pdf`. If you register the vessel's other MMSI as well, give it its own "
                "link row and its own registry row. The rule accepts successive non-overlapping periods only.", ""]
    out += ["**D. Registry row** (only after A and B, plus C if required, are recorded). Use the EV ids that were printed. "
            "For `--link-evidence`, cite the link row whose source **states the period**: the MARS row, or the Equasis history row "
            "from C. The type and link rows must come from different sources.", "",
            "```bash",
            f"uv run portpulse add-registry-row --imo {imo} --mmsi {mmsi} --vessel-name \"<name as in the registry>\" \\\n"
            f"  --category {'other' if not_container else '<container | tanker | bulk_carrier | passenger | ro_ro | tug | fishing | other>'} "
            "--type-evidence EV<nnnn> --link-evidence EV<nnnn> \\\n"
            "  --valid-from <link start as stated> --valid-to <link end as stated> \\\n"
            "  --reviewer \"<your full name>\" --verification-date <YYYY-MM-DD>",
            "```", ""]
    if not_container:
        out += ["> The pre-screen describes this ship as general cargo / multipurpose. If the registry agrees, record that "
                "type, with `--category other` (general cargo is not one of the frozen rules' decisive categories; the exact type stays in "
                "the type-evidence row). The vessel then becomes `verified_non_container` and is excluded from the cohort, which is useful "
                "evidence that the terminal zone also captures non-container ships. Never record it as container unless "
                "the registry says so.", ""]
    out += ["**E. Outcome** (also fill the worklist row): `container_confirmed` / `not_container` / `identity_mismatch` / "
            "`record_not_found` / `source_unavailable` / `inconclusive`.", "", "---", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", type=int, default=5)
    args = ap.parse_args()
    w = pd.read_csv(DIR / "priority_verification_worklist.csv").sort_values("packet_rank").head(args.first)
    head = [f"# Manual registry look-up sheets: first {args.first} priority vessels", "",
            "Prepared 2026-11-12 from `priority_verification_worklist.csv`. **No look-up has been performed.** Nothing on "
            "these sheets is evidence until a named person has done the search, saved the page and recorded it.", "",
            "**Before you start**",
            "* Use your own IMO GISIS and Equasis accounts, under their terms. Search by hand only: no scripts, extensions "
            "or bulk export. ITU MARS needs no account.",
            "* Make a private folder, `~/portpulse_captures/`. Captures are copied into `data/raw/vessel_evidence/` (git-ignored) "
            "by `register-evidence`. Do not commit or share them, because the registry terms restrict redistribution.",
            "* Do not edit a PDF after saving it. Its SHA-256 is recorded, and any change makes the evidence fail.",
            "* Times are UTC. Each sheet gives the period the MMSI↔IMO link must cover. It is the union of all the windows in which the "
            "MMSI was observed.", "",
            "**After the look-ups**, run `uv run python scripts/process_vessel_evidence.py`. It applies the fail-closed evidence "
            "rule in every real window, prints each registry row's status and problems, records the validation manifest "
            "and history, and rebuilds the validated-visit dataset.", "", "---", ""]
    text = "\n".join(head) + "\n".join(sheet(r) for _, r in w.iterrows())
    out = DIR / ("first_five_lookup_sheets.md" if args.first == 5 else f"first_{args.first}_lookup_sheets.md")
    out.write_text(text)
    print(f"{len(w)} sheets -> {out}")


if __name__ == "__main__":
    main()
