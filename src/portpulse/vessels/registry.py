"""Vessel registry: identity resolution and verified vessel-type classification.

The registry is an *independent* metadata table (not the AIS static fields). Each row
states which source classified the vessel, how it was matched, when it was verified and
with what confidence, plus the period for which the MMSI<->IMO link is valid.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from portpulse.quality.checks import imo_checksum_ok

STATUSES = ("verified_container", "probable_container", "ambiguous", "verified_non_container", "unknown")
REQUIRED = ["imo", "mmsi", "vessel_name", "vessel_category", "length_overall_m", "beam_m", "capacity_teu",
            "draft_m", "classification_source", "matching_method", "verification_date",
            "source_confidence", "valid_from_utc", "valid_to_utc"]
NON_CONTAINER = {"tanker", "bulk_carrier", "passenger", "ro_ro", "tug", "fishing", "other"}


def load_registry(path) -> pd.DataFrame:
    reg = pd.read_csv(path)
    missing = [c for c in REQUIRED if c not in reg.columns]
    if missing:
        raise ValueError(f"registry lacks required columns: {missing}")
    reg["imo"] = pd.to_numeric(reg["imo"], errors="coerce").astype("Int64")
    reg["mmsi"] = pd.to_numeric(reg["mmsi"], errors="coerce").astype("Int64")
    for col in ("valid_from_utc", "valid_to_utc"):
        reg[col] = pd.to_datetime(reg[col], utc=True)
    reg["vessel_category"] = reg["vessel_category"].str.strip().str.lower()
    reg["imo_checksum_ok"] = imo_checksum_ok(reg["imo"]) & reg["imo"].notna()
    return reg


def registry_conflicts(reg: pd.DataFrame) -> pd.DataFrame:
    """List identity/type conflicts: MMSI shared by IMOs with overlapping validity, one IMO with
    two MMSIs in overlapping periods, and IMOs given different categories by different sources.
    Successive (non-overlapping) MMSIs of one IMO are not a conflict."""
    rows = []
    pairs = reg.merge(reg, on="mmsi", suffixes=("_a", "_b"))
    clash = pairs[(pairs["imo_a"] < pairs["imo_b"])
                  & (pairs["valid_from_utc_a"] < pairs["valid_to_utc_b"])
                  & (pairs["valid_from_utc_b"] < pairs["valid_to_utc_a"])]
    for r in clash.itertuples():
        for imo in (r.imo_a, r.imo_b):
            rows.append({"imo": imo, "conflict": "mmsi_shared_overlapping_validity", "detail": f"mmsi {r.mmsi}"})
    # One ship cannot transmit two MMSIs at once: successive MMSIs of one IMO must not overlap.
    same = reg.merge(reg, on="imo", suffixes=("_a", "_b"))
    double = same[(same["mmsi_a"] < same["mmsi_b"])
                  & (same["valid_from_utc_a"] < same["valid_to_utc_b"])
                  & (same["valid_from_utc_b"] < same["valid_to_utc_a"])]
    for r in double.itertuples():
        rows.append({"imo": r.imo, "conflict": "imo_two_mmsi_overlapping_validity",
                     "detail": f"mmsi {r.mmsi_a} and {r.mmsi_b}"})
    cats = reg.groupby("imo")["vessel_category"].agg(lambda s: sorted(set(s.dropna())))
    for imo, c in cats.items():
        if len(c) > 1:
            rows.append({"imo": imo, "conflict": "category_disagreement", "detail": "/".join(c)})
    ok = reg["imo_checksum_ok"] if "imo_checksum_ok" in reg else (
        imo_checksum_ok(reg["imo"].astype("Int64")) & reg["imo"].notna())
    for imo in reg.loc[~ok, "imo"].dropna().unique():
        rows.append({"imo": imo, "conflict": "imo_checksum_invalid", "detail": ""})
    return pd.DataFrame(rows, columns=["imo", "conflict", "detail"]).drop_duplicates()


def classify_vessels(reg: pd.DataFrame) -> pd.DataFrame:
    """One row per IMO with a classification status and the explicit basis for it.

    Rules (first match wins):
      1. any registry conflict                                    -> ambiguous
      2. category 'container', high confidence, exact IMO match   -> verified_container
      3. category 'container' otherwise                           -> probable_container
      4. recognised non-container category, high confidence       -> verified_non_container
      5. anything else (missing/unspecific category)              -> ambiguous
    Vessels absent from the registry are 'unknown' (assigned in :func:`resolve_identity`).
    """
    conflicts = registry_conflicts(reg).groupby("imo")["conflict"].agg("|".join)
    out = []
    for imo, g in reg.groupby("imo"):
        r = g.sort_values("verification_date").iloc[-1]
        cat = r["vessel_category"]
        if imo in conflicts.index:
            status, basis = "ambiguous", f"registry conflict: {conflicts[imo]}"
        elif cat == "container" and r["source_confidence"] == "high" and r["matching_method"] == "imo_exact":
            status, basis = "verified_container", "container; high-confidence source; exact IMO match"
        elif cat == "container":
            status, basis = "probable_container", (
                f"container; confidence={r['source_confidence']}; match={r['matching_method']}")
        elif cat in NON_CONTAINER and r["source_confidence"] == "high":
            status, basis = "verified_non_container", f"{cat}; high-confidence source"
        else:
            status, basis = "ambiguous", f"category {cat!r} not decisive"
        out.append({
            "imo": int(imo), "vessel_identifier": f"IMO{int(imo)}", "vessel_name": r["vessel_name"],
            "classification_status": status, "classification_basis": basis,
            "classification_source": "|".join(sorted(set(g["classification_source"]))),
            "matching_method": r["matching_method"], "verification_date": r["verification_date"],
            "source_confidence": r["source_confidence"],
            "length_overall_m": r["length_overall_m"], "beam_m": r["beam_m"],
            "capacity_teu": r["capacity_teu"], "draft_m": r["draft_m"],
            "n_mmsi": int(g["mmsi"].nunique()),
        })
    return pd.DataFrame(out)


def resolve_identity(ais: pd.DataFrame, reg: pd.DataFrame, vessels: pd.DataFrame) -> pd.DataFrame:
    """Attach ``vessel_identifier`` and ``classification_status`` to AIS rows.

    A row is linked to an IMO when the registry holds its MMSI with a validity window
    covering the row's timestamp. Unlinked rows keep an MMSI-based identifier and the
    status 'unknown'; they are never promoted to container vessels.
    """
    ais = ais.copy()
    links = reg[["mmsi", "imo", "valid_from_utc", "valid_to_utc"]].drop_duplicates()
    m = ais.reset_index()[["index", "mmsi", "timestamp_utc"]].merge(links, on="mmsi", how="left")
    m = m[(m["timestamp_utc"] >= m["valid_from_utc"]) & (m["timestamp_utc"] < m["valid_to_utc"])]
    n_links = m.groupby("index")["imo"].nunique()
    unique = m[m["index"].isin(n_links.index[n_links == 1])].drop_duplicates("index").set_index("index")["imo"]
    ais["registry_imo"] = unique.reindex(ais.index).astype("Int64")
    ais["identity_match_method"] = np.where(ais["registry_imo"].notna(), "registry_mmsi_validity_window", "unmatched")
    ais["vessel_identifier"] = np.where(ais["registry_imo"].notna(),
                                        "IMO" + ais["registry_imo"].astype(str), "MMSI" + ais["mmsi"].astype(str))
    status = vessels.set_index("imo")["classification_status"]
    ais["classification_status"] = ais["registry_imo"].map(status).fillna("unknown").astype(str)
    # Broadcast IMO that disagrees with the registry link is an identity inconsistency.
    disagree = ais["imo"].notna() & ais["registry_imo"].notna() & (ais["imo"] != ais["registry_imo"])
    if "qf_identifier_inconsistent" in ais:
        ais["qf_identifier_inconsistent"] = ais["qf_identifier_inconsistent"] | disagree
    return ais


def cohort_flow(ais: pd.DataFrame, primary: list[str], sensitivity: list[str]) -> pd.DataFrame:
    """Vessels and observations retained at each cohort-construction stage."""
    def stage(name: str, mask: pd.Series, note: str) -> dict:
        sub = ais[mask]
        key = "mmsi" if name.startswith("1_") else "vessel_identifier"
        return {"stage": name, "vessels": int(sub[key].nunique()),
                "observations": int(len(sub)), "note": note}

    everything = pd.Series(True, index=ais.index)
    usable = ~ais["excluded"]
    rows = [stage("1_all_ais_records", everything, "as delivered; vessels = distinct MMSI"),
            stage("2_usable_after_quality_exclusions", usable, "excluding rows unusable for kinematics"),
            stage("3_linked_to_registry", usable & ais["registry_imo"].notna(), "MMSI valid in registry at timestamp")]
    for s in STATUSES:
        rows.append(stage(f"4_status_{s}", usable & (ais["classification_status"] == s), "classification status"))
    rows.append(stage("5_primary_cohort", usable & ais["classification_status"].isin(primary), "+".join(primary)))
    rows.append(stage("5_sensitivity_cohort", usable & ais["classification_status"].isin(sensitivity),
                      "+".join(sensitivity) + " (analysed separately)"))
    return pd.DataFrame(rows)
