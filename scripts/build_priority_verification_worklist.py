"""Priority verification worklist for MANUAL look-ups (no source is contacted).

Joins the look-up packet with the AI-assisted public pre-screen and writes, per vessel, the
exact searches a person must run, the period the MMSI-IMO link must cover, what the pre-screen
flagged, and blank fields for the person's results. Pre-screen content is a hint for the
reviewer, never evidence.

    uv run python scripts/build_priority_verification_worklist.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from portpulse.vessels.lookup import LOOKUP_OUTCOMES, PACKET_HUMAN_FIELDS

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "reports/research/vessel_verification"
GISIS = "https://gisis.imo.org/Public/SHIPS/Default.aspx"
EQUASIS = "https://www.equasis.org"
MARS = "https://www.itu.int/mmsapp/ShipStation/list"
EXTRA_HUMAN_FIELDS = ["history_source", "history_source_record_url", "history_capture_file",
                      "mmsi_assignment_start_utc_as_stated", "mmsi_assignment_end_utc_as_stated"]


def instructions(r) -> tuple[str, str, str]:
    imo, mmsi = int(r["ais_declared_imo"]), int(r["mmsi"])
    type_step = (f"TYPE: log in to IMO GISIS ({GISIS}) > Ship and Company Particulars > search IMO number {imo}; "
                 f"record the ship type exactly as shown; print the result page to PDF. "
                 f"Alternative: Equasis ({EQUASIS}) > Search ship > IMO {imo} > 'Type of ship'.")
    link_step = (f"LINK: ITU MARS ({MARS}) > enter {mmsi} in 'MMSI'; record Ship Name, 'Ship (Vessel) Identification "
                 f"Number' and 'Update Date'; print to PDF. Then clear, search 'Ship (Vessel) Identification Number' = "
                 f"{imo} and record any MMSI listed. Use a source different from the TYPE step.")
    history_step = ""
    if r.get("prescreen_outcome") == "identity_history_needed" or "changed" in str(r.get("mmsi_imo_pairing_in_public_sources", "")):
        history_step = (f"HISTORY (required here): the pre-screen suggests an identity change for IMO {imo}. In Equasis "
                        f"open the ship's history (flag / name / call-sign changes with dates) and record when MMSI {mmsi} "
                        f"started and ended, as stated by the source. Without a stated start before "
                        f"{str(r['link_must_cover_utc'])[:10]} the link cannot verify.")
    return type_step, link_step, history_step


def main() -> None:
    packet = pd.read_csv(DIR / "lookup_packet.csv")
    pre = pd.read_csv(DIR / "prescreen_public_sources_2026-11-12.csv")
    w = pre.merge(packet[["mmsi", "tier", "link_must_cover_utc", "windows_observed", "terminals_seen_stationary",
                          "declared_type", "declared_length_m", "declared_call_sign"]],
                  left_on="mmsi_observed", right_on="mmsi", how="left").drop(columns=["mmsi_observed"])
    steps = w.apply(instructions, axis=1, result_type="expand")
    w["step_1_type"], w["step_2_link"], w["step_3_history"] = steps[0], steps[1], steps[2]
    w = w.rename(columns={"public_type_indication": "prescreen_type_hint",
                          "identity_change_indications": "prescreen_identity_flags",
                          "notes": "prescreen_notes"})
    keep = ["packet_rank", "tier", "mmsi", "ais_declared_imo", "ais_declared_name", "declared_call_sign",
            "declared_type", "declared_length_m", "windows_observed", "link_must_cover_utc",
            "terminals_seen_stationary", "prescreen_outcome", "prescreen_type_hint", "prescreen_identity_flags",
            "name_change_indications", "prescreen_notes", "step_1_type", "step_2_link", "step_3_history"]
    out = w[keep].copy()
    for c in PACKET_HUMAN_FIELDS + EXTRA_HUMAN_FIELDS:
        out[c] = ""
    out["verification_status"] = "pending_manual_lookup"
    out.to_csv(DIR / "priority_verification_worklist.csv", index=False)
    print(out["prescreen_outcome"].value_counts().to_dict(), "allowed lookup_outcome values:", LOOKUP_OUTCOMES)


if __name__ == "__main__":
    main()
