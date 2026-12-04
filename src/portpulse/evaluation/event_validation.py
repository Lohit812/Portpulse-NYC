"""Compare reconstructed events with SYNTHETIC ground truth.

Only used in synthetic mode. For real data there is no ground truth; see
docs/validation_protocol.md for what can and cannot be claimed there.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

EVENT_COLUMNS = {
    "harbor_entry": "entry_utc", "anchorage_start": "anchor_start_utc", "anchorage_end": "anchor_end_utc",
    "terminal_arrival": "terminal_arrival_utc", "berth_departure": "berth_departure_utc",
    "harbor_exit": "exit_utc",
}


def truth_events(truth: pd.DataFrame) -> pd.DataFrame:
    """Long table of true events that fall inside the observation window."""
    parts = []
    for etype, col in EVENT_COLUMNS.items():
        part = truth[["truth_visit_id", "imo", "terminal_id", col, "window_start_utc", "window_end_utc",
                      "gap_injected"]].rename(columns={col: "true_timestamp_utc"})
        part["event_type"] = etype
        parts.append(part)
    ev = pd.concat(parts, ignore_index=True).dropna(subset=["true_timestamp_utc"])
    ev = ev[(ev["true_timestamp_utc"] >= ev["window_start_utc"]) & (ev["true_timestamp_utc"] <= ev["window_end_utc"])]
    ev["vessel_identifier"] = "IMO" + ev["imo"].astype(str)
    return ev.drop(columns=["window_start_utc", "window_end_utc"]).reset_index(drop=True)


def match_events(detected: pd.DataFrame, truth: pd.DataFrame, tolerance_minutes: float) -> pd.DataFrame:
    """Greedy one-to-one nearest-in-time matching within vessel and event type.

    Returns one row per truth event and per unmatched detected event, with
    ``outcome`` in {TP, FN, FP}.
    """
    rows = []
    det_groups = {k: g.sort_values("estimated_timestamp_utc") for k, g in
                  detected.groupby(["vessel_identifier", "event_type"])}
    truth_groups = {k: g.sort_values("true_timestamp_utc") for k, g in
                    truth.groupby(["vessel_identifier", "event_type"])}
    for key in sorted(set(det_groups) | set(truth_groups)):
        d = det_groups.get(key)
        t = truth_groups.get(key)
        d_rows = [] if d is None else d.to_dict("records")
        t_rows = [] if t is None else t.to_dict("records")
        pairs = sorted(
            ((abs((dr["estimated_timestamp_utc"] - tr["true_timestamp_utc"]).total_seconds()) / 60.0, i, j)
             for i, tr in enumerate(t_rows) for j, dr in enumerate(d_rows)), key=lambda x: x[0])
        used_t, used_d = set(), set()
        for err, i, j in pairs:
            if err > tolerance_minutes:
                break
            if i in used_t or j in used_d:
                continue
            used_t.add(i)
            used_d.add(j)
            tr, dr = t_rows[i], d_rows[j]
            slack = pd.Timedelta(seconds=90)   # truth sits between samples; allow a sampling interval
            rows.append({**_det_fields(dr), "truth_visit_id": tr["truth_visit_id"],
                         "true_timestamp_utc": tr["true_timestamp_utc"], "outcome": "TP",
                         "abs_error_minutes": err, "gap_injected": tr["gap_injected"],
                         "truth_in_interval": bool(dr["earliest_plausible_timestamp_utc"] - slack
                                                   <= tr["true_timestamp_utc"]
                                                   <= dr["latest_plausible_timestamp_utc"] + slack),
                         "true_terminal_id": tr["terminal_id"]})
        for i, tr in enumerate(t_rows):
            if i not in used_t:
                rows.append({"vessel_identifier": key[0], "event_type": key[1], "truth_visit_id": tr["truth_visit_id"],
                             "true_timestamp_utc": tr["true_timestamp_utc"], "outcome": "FN",
                             "gap_injected": tr["gap_injected"], "true_terminal_id": tr["terminal_id"]})
        for j, dr in enumerate(d_rows):
            if j not in used_d:
                rows.append({**_det_fields(dr), "outcome": "FP"})
    return pd.DataFrame(rows)


def _det_fields(dr: dict) -> dict:
    keep = ("vessel_identifier", "visit_id", "event_type", "estimated_timestamp_utc",
            "earliest_plausible_timestamp_utc", "latest_plausible_timestamp_utc", "interval_minutes",
            "quality_status", "confidence_category", "terminal_id")
    return {k: dr[k] for k in keep}


def summarise(matches: pd.DataFrame, by: str) -> pd.DataFrame:
    """Precision/recall and timestamp-error statistics grouped by ``by``."""
    rows = []
    for key, g in matches.groupby(by, dropna=False):
        tp, fp, fn = (int((g["outcome"] == o).sum()) for o in ("TP", "FP", "FN"))
        err = g.loc[g["outcome"] == "TP", "abs_error_minutes"]
        cov = g.loc[g["outcome"] == "TP", "truth_in_interval"]
        rows.append({
            by: key, "true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "precision": tp / (tp + fp) if tp + fp else np.nan,
            "recall": tp / (tp + fn) if tp + fn else np.nan,
            "abs_error_min_mean": err.mean(), "abs_error_min_median": err.median(),
            "abs_error_min_p90": err.quantile(0.9) if len(err) else np.nan,
            "abs_error_min_max": err.max(),
            "truth_within_plausible_interval": cov.mean() if len(cov) else np.nan,
        })
    return pd.DataFrame(rows)


def validate_targets(visits: pd.DataFrame, matches: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    """Per-visit comparison of the reconstructed target with the true synthetic value."""
    link = (matches[(matches["event_type"] == "harbor_entry") & (matches["outcome"] == "TP")]
            [["visit_id", "truth_visit_id"]].drop_duplicates("visit_id"))
    out = visits.merge(link, on="visit_id", how="left").merge(
        truth[["truth_visit_id", "true_pre_terminal_elapsed_hours", "terminal_id", "anchorage_name",
               "approach_hold", "gap_injected"]].rename(columns={"terminal_id": "true_terminal_id"}),
        on="truth_visit_id", how="left")
    out["target_abs_error_hours"] = (out["pre_terminal_elapsed_hours"] - out["true_pre_terminal_elapsed_hours"]).abs()
    out["true_within_target_bounds"] = (
        (out["true_pre_terminal_elapsed_hours"] >= out["elapsed_lower_hours"] - 0.05)
        & (out["true_pre_terminal_elapsed_hours"] <= out["elapsed_upper_hours"] + 0.05))
    out["terminal_correct"] = out["terminal_id"] == out["true_terminal_id"]
    return out
