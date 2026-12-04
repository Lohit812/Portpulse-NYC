"""AIS data-quality checks.

Every check adds a boolean ``qf_*`` column. Nothing is deleted: rows that cannot be
used for kinematics get ``excluded = True`` with an ``exclusion_reason``; all other
suspicious rows are only flagged. Thresholds come from the ``quality`` config block.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from portpulse.geography.geodesy import distance_m, implied_speed_knots

# flag -> (check number in the build spec, policy, meaning)
FLAG_POLICY: dict[str, tuple[str, str, str]] = {
    "qf_invalid_coordinates": ("1", "exclude", "Latitude/longitude missing or outside valid range"),
    "qf_bad_timestamp": ("2", "exclude", "Timestamp missing or unparseable"),
    "qf_duplicate": ("3", "exclude", "Exact repeat of an earlier record (first copy kept)"),
    "qf_out_of_order": ("4", "flag_only", "Delivered after a later-timestamped record of the same MMSI"),
    "qf_implied_speed": ("5", "flag_only", "Speed implied from the previous kept position exceeds the limit"),
    "qf_gap_before": ("6", "flag_only", "Time since the previous kept position exceeds the gap threshold"),
    "qf_identifier_inconsistent": ("7", "flag_only", "Broadcast IMO fails its check digit or disagrees with the MMSI's usual IMO"),
    "qf_position_spike": ("8", "exclude", "Isolated position far from both neighbours"),
    "qf_conflicting_position": ("9", "exclude", "Same MMSI and timestamp at materially different positions"),
    "qf_invalid_sog": ("10", "value_nulled", "SOG is the 'not available' sentinel or out of range"),
    "qf_invalid_heading": ("10", "value_nulled", "Heading/COG is the 'not available' sentinel or out of range"),
}
EXCLUDING = [f for f, (_, policy, _) in FLAG_POLICY.items() if policy == "exclude"]

# Does a source's row order mean *reception* order? Only then is "out of order" informative.
# Archive extracts (MarineCadastre) are re-ordered by the publisher, so the check does not apply.
# Unknown sources default to True (check applied) so nothing is silently skipped.
DELIVERY_ORDER_IS_RECEPTION_ORDER = {"SYNTHETIC_DEMO": True, "MARINECADASTRE_AIS": False}


def out_of_order_applicable(source_dataset: pd.Series) -> pd.Series:
    return source_dataset.map(lambda s: DELIVERY_ORDER_IS_RECEPTION_ORDER.get(s, True)).astype(bool)


def imo_checksum_ok(imo: pd.Series) -> pd.Series:
    """True where a 7-digit IMO number has a valid check digit (null -> True: nothing to judge)."""
    vals = imo.astype("Int64")
    out = pd.Series(True, index=imo.index)
    present = vals.notna()
    v = vals[present].astype("int64").to_numpy()
    seven = (v >= 1_000_000) & (v <= 9_999_999)
    total = np.zeros(len(v), dtype="int64")
    rest = v // 10
    for weight in range(2, 8):
        total += (rest % 10) * weight
        rest //= 10
    out.loc[present] = seven & (total % 10 == v % 10)
    return out


def _neighbour_distances(g: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lon, lat = g["longitude"].to_numpy(), g["latitude"].to_numpy()
    n = len(g)
    d_prev = np.full(n, np.nan)
    d_next = np.full(n, np.nan)
    d_skip = np.full(n, np.nan)
    if n >= 2:
        step = distance_m(lon[:-1], lat[:-1], lon[1:], lat[1:])
        d_prev[1:], d_next[:-1] = step, step
    if n >= 3:
        d_skip[1:-1] = distance_m(lon[:-2], lat[:-2], lon[2:], lat[2:])
    return d_prev, d_next, d_skip


def run_quality_checks(df: pd.DataFrame, q: dict) -> pd.DataFrame:
    """Return a copy of canonical AIS with quality flags, exclusions and gap metadata."""
    df = df.copy()
    lat, lon = df["latitude"], df["longitude"]
    df["qf_invalid_coordinates"] = lat.isna() | lon.isna() | (lat.abs() > 90) | (lon.abs() > 180)
    df["qf_bad_timestamp"] = df["timestamp_utc"].isna()
    df["qf_duplicate"] = df.duplicated(
        ["mmsi", "timestamp_utc", "latitude", "longitude", "speed_over_ground_knots",
         "course_over_ground_degrees"], keep="first") & ~df["qf_bad_timestamp"]

    sog = df["speed_over_ground_knots"]
    df["qf_invalid_sog"] = sog.isna() | (sog < 0) | (sog >= q["sog_not_available"])
    hdg, cog = df["heading_degrees"], df["course_over_ground_degrees"]
    df["qf_invalid_heading"] = (hdg.isna() | (hdg == q["heading_not_available"]) | (hdg < 0) | (hdg >= 360)
                                | cog.isna() | (cog < 0) | (cog >= 360))
    df.loc[df["qf_invalid_sog"], "speed_over_ground_knots"] = np.nan
    df.loc[(hdg == q["heading_not_available"]) | (hdg < 0) | (hdg >= 360), "heading_degrees"] = np.nan

    # 4. out-of-order in delivery order
    by_delivery = df.sort_values("source_row_number")
    running_max = by_delivery.groupby("mmsi")["timestamp_utc"].cummax()
    prev_max = running_max.groupby(by_delivery["mmsi"]).shift()
    df["qf_out_of_order"] = ((by_delivery["timestamp_utc"] < prev_max).reindex(df.index).fillna(False)
                             & (out_of_order_applicable(df["source_dataset"]) if "source_dataset" in df
                                else True))

    # 7. identifier consistency
    bad_check = ~imo_checksum_ok(df["imo"])
    modal = df.loc[~bad_check & df["imo"].notna()].groupby("mmsi")["imo"].agg(lambda s: s.mode().iloc[0])
    usual = df["mmsi"].map(modal)
    df["qf_identifier_inconsistent"] = bad_check | (df["imo"].notna() & usual.notna() & (df["imo"] != usual))

    # 9. conflicting simultaneous positions (among otherwise usable, non-duplicate rows)
    usable = ~(df["qf_invalid_coordinates"] | df["qf_bad_timestamp"] | df["qf_duplicate"])
    df["qf_conflicting_position"] = False
    same = df[usable & df.duplicated(["mmsi", "timestamp_utc"], keep=False)]
    if len(same):
        grp = same.groupby(["mmsi", "timestamp_utc"])
        first = grp[["longitude", "latitude"]].transform("first")
        dist = distance_m(first["longitude"], first["latitude"], same["longitude"], same["latitude"])
        far = pd.Series(dist > q["conflict_min_m"], index=same.index)
        conflicted = far.groupby([same["mmsi"], same["timestamp_utc"]]).transform("any")
        df.loc[conflicted.index[conflicted], "qf_conflicting_position"] = True

    # 8. isolated spikes, on the rows that survived the hard checks
    df["qf_position_spike"] = False
    ok = usable & ~df["qf_conflicting_position"]
    seq = df[ok].sort_values(["mmsi", "timestamp_utc", "source_row_number"])
    for _, g in seq.groupby("mmsi", sort=False):
        d_prev, d_next, d_skip = _neighbour_distances(g)
        lim = q["spike_min_km"] * 1000.0
        spike = (d_prev > lim) & (d_next > lim) & (d_skip < np.minimum(d_prev, d_next) / q["spike_neighbour_ratio"])
        df.loc[g.index[np.nan_to_num(spike, nan=0).astype(bool)], "qf_position_spike"] = True

    df["excluded"] = df[EXCLUDING].any(axis=1)
    reason = pd.Series("", index=df.index, dtype=object)
    for flag in reversed(EXCLUDING):            # first listed reason wins
        reason[df[flag]] = flag
    df["exclusion_reason"] = reason

    # 5/6. implied speed and gaps on the kept sequence
    df["gap_minutes_before"] = np.nan
    df["implied_speed_knots"] = np.nan
    kept = df[~df["excluded"]].sort_values(["mmsi", "timestamp_utc", "source_row_number"])
    for _, g in kept.groupby("mmsi", sort=False):
        d_prev, _, _ = _neighbour_distances(g)
        dt = g["timestamp_utc"].diff().dt.total_seconds().to_numpy()
        df.loc[g.index, "gap_minutes_before"] = dt / 60.0
        df.loc[g.index, "implied_speed_knots"] = implied_speed_knots(d_prev, dt)
    df["qf_implied_speed"] = df["implied_speed_knots"] > q["max_implied_speed_knots"]
    df["qf_gap_before"] = df["gap_minutes_before"] > q["gap_minutes"]

    flags = list(FLAG_POLICY)
    names = np.array([f[3:] for f in flags], dtype=object)
    mat = df[flags].to_numpy(bool)
    df["quality_flags"] = ["|".join(names[row]) for row in mat]
    return df


def quality_summary(df: pd.DataFrame) -> pd.DataFrame:
    """One row per check: counts, rate and the handling policy applied."""
    n = len(df)
    rows = [{"check_number": num, "flag": flag[3:], "policy": policy, "meaning": meaning,
             "rows_flagged": int(df[flag].sum()), "rate": float(df[flag].mean()) if n else 0.0}
            for flag, (num, policy, meaning) in FLAG_POLICY.items()]
    rows.append({"check_number": "-", "flag": "excluded_total", "policy": "exclude",
                 "meaning": "Rows excluded from event reconstruction (any excluding flag)",
                 "rows_flagged": int(df["excluded"].sum()), "rate": float(df["excluded"].mean()) if n else 0.0})
    out = pd.DataFrame(rows)
    out["rows_total"] = n
    return out
