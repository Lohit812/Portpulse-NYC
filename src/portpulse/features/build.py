"""Leakage-safe feature engineering for the harbour-entry prediction task.

Prediction time for a visit is the timestamp of its first observation inside the
harbour (``entry_latest_utc``): the moment the crossing becomes knowable. Every
feature is computed from information whose availability time is no later than that.

Traffic-state features are read from the detector's per-observation state trace. The
state machine is causal (the state at observation *i* depends only on observations
up to *i*), so "the latest state of every other vessel as of t0" is information that
existed at t0. tests/integration/test_leakage.py re-runs the whole reconstruction on
AIS truncated at t0 and checks that the features do not change.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from portpulse.geography.geofences import GeofenceSet

AT_BERTH = "BERTH_CONFIRMED"
AT_ANCHOR = "ANCHORAGE_CONFIRMED"
PRE_BERTH = ("HARBOR_TRANSIT", "TERMINAL_APPROACH", "ANCHORAGE_CANDIDATE", "ANCHORAGE_CONFIRMED", "BERTH_CANDIDATE")


@dataclass(frozen=True)
class FeatureSpec:
    feature_name: str
    source: str
    event_time: str
    availability_time: str
    prediction_time_constraint: str
    missing_value_policy: str
    availability_class: str      # static_attribute | at_prediction_time | lagged_observation | post_prediction
    availability_column: str     # per-row timestamp column used for the empirical audit ('' = none)
    in_model: bool = True
    note: str = ""


def feature_specs(windows: list[int], terminals: list[str]) -> list[FeatureSpec]:
    static = dict(source="vessel registry (verified metadata)", event_time="n/a (time-invariant hull attribute)",
                  availability_time="before the visit (registry)", prediction_time_constraint="static",
                  availability_class="static_attribute", availability_column="")
    specs = [
        FeatureSpec("vessel_length_m", missing_value_policy="median imputed on training data", **static),
        FeatureSpec("vessel_beam_m", missing_value_policy="median imputed on training data", **static),
        FeatureSpec("vessel_capacity_teu", missing_value_policy="median imputed on training data", **static,
                    note="nominal capacity; says nothing about the load carried on this visit"),
        FeatureSpec("vessel_draft_m", missing_value_policy="not used", **{**static, "source": "vessel registry"},
                    in_model=False, note="no verified draft available; AIS-reported draft is crew-entered"),
    ]
    clock = dict(source="prediction timestamp converted UTC -> local", event_time="prediction time",
                 availability_time="prediction time", prediction_time_constraint="== prediction time",
                 missing_value_policy="never missing", availability_class="at_prediction_time",
                 availability_column="prediction_time_utc")
    specs += [FeatureSpec(n, **clock) for n in ("arrival_hour_sin", "arrival_hour_cos", "day_of_week")]
    specs += [FeatureSpec(n, **clock, in_model=False,
                          note="pilot window shorter than a year: cannot be validated chronologically")
              for n in ("month", "season")]
    arr = dict(source="harbor_entry events of OTHER verified container vessels",
               event_time="first observation inside the harbour", availability_time="that observation's timestamp",
               prediction_time_constraint="strictly before prediction time", availability_class="lagged_observation",
               availability_column="avail__arrivals")
    specs += [FeatureSpec(f"verified_arrivals_last_{w}h", missing_value_policy="0 when none", **arr) for w in windows]
    specs.append(FeatureSpec("recent_arrival_interval_minutes", missing_value_policy="NaN if no earlier arrival; imputed", **arr))
    st = dict(source="detector state trace of OTHER verified container vessels (latest observation <= t0)",
              event_time="latest observation of each vessel", availability_time="that observation's timestamp",
              prediction_time_constraint="<= prediction time; vessels silent for > staleness limit are not counted",
              missing_value_policy="0 when none", availability_class="lagged_observation",
              availability_column="avail__traffic_state")
    specs += [FeatureSpec("current_anchorage_vessel_count", **st,
                          note="confirmed stationary in an anchorage polygon; an occupancy proxy"),
              FeatureSpec("in_harbor_not_at_berth_count", **st),
              FeatureSpec("berth_confirmed_count_total", **st)]
    specs += [FeatureSpec(f"berth_confirmed_count_{t}", **st) for t in terminals]
    wx = dict(source="weather observations (station record)", event_time="observation time",
              availability_time="observation time + publication lag", prediction_time_constraint="<= prediction time and not stale",
              missing_value_policy="NaN if no fresh observation; imputed", availability_class="lagged_observation",
              availability_column="avail__weather",
              note="historical observations, not forecasts; a station is not the whole harbour")
    specs += [FeatureSpec(n, **wx) for n in ("wind_speed_at_arrival", "wind_dir_sin_at_arrival", "wind_dir_cos_at_arrival",
                                             "visibility_at_arrival", "precipitation_at_arrival")]
    specs.append(FeatureSpec(
        "terminal_id", source="terminal of the eventual berth (reconstructed)", event_time="terminal arrival",
        availability_time="terminal arrival confirmation", prediction_time_constraint="VIOLATED unless a pre-arrival schedule supplies it",
        missing_value_policy="n/a", availability_class="post_prediction",
        availability_column="terminal_arrival_available_utc", in_model=False,
        note="only used in the separate 'destination known' experiment, as an explicit oracle assumption"))
    return specs


def _naive_utc(s: pd.Series) -> np.ndarray:
    """tz-aware UTC series -> numpy datetime64 (UTC), for fast comparisons."""
    return s.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy()


def _season(month: pd.Series) -> pd.Series:
    return month.map({12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
                      6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"})


def compute_features(pred: pd.DataFrame, events: pd.DataFrame, trace: pd.DataFrame, vessels: pd.DataFrame,
                     weather: pd.DataFrame, geo: GeofenceSet, fcfg: dict, primary_statuses: list[str],
                     state_staleness_minutes: float) -> pd.DataFrame:
    """Features for rows of ``pred`` (visit_id, vessel_identifier, prediction_time_utc)."""
    out = pred[["visit_id", "vessel_identifier", "prediction_time_utc"]].reset_index(drop=True).copy()
    t0 = out["prediction_time_utc"]
    t0_np = _naive_utc(t0)
    terminals = sorted({z.terminal_id for z in geo.of_type("terminal_berth")})

    # vessel (static)
    v = vessels.set_index("vessel_identifier")
    out["vessel_length_m"] = out["vessel_identifier"].map(v["length_overall_m"]).astype(float)
    out["vessel_beam_m"] = out["vessel_identifier"].map(v["beam_m"]).astype(float)
    out["vessel_capacity_teu"] = out["vessel_identifier"].map(v["capacity_teu"]).astype(float)
    out["vessel_draft_m"] = out["vessel_identifier"].map(v["draft_m"]).astype(float)

    # temporal (explicit UTC -> local conversion)
    local = t0.dt.tz_convert(fcfg["local_timezone"])
    hour = local.dt.hour + local.dt.minute / 60.0
    out["arrival_hour_sin"] = np.sin(2 * np.pi * hour / 24)
    out["arrival_hour_cos"] = np.cos(2 * np.pi * hour / 24)
    out["day_of_week"] = local.dt.day_of_week
    out["month"] = local.dt.month
    out["season"] = _season(local.dt.month)

    # arrivals of other verified container vessels (entry events, by availability time)
    ent = events[(events["event_type"] == "harbor_entry") & events["classification_status"].isin(primary_statuses)]
    ent_t = _naive_utc(ent["available_time_utc"])
    ent_v = ent["vessel_identifier"].to_numpy()
    order = np.argsort(ent_t)
    ent_t, ent_v = ent_t[order], ent_v[order]
    counts = {w: [] for w in fcfg["arrival_windows_hours"]}
    interval, avail = [], []
    for vid, t in zip(out["vessel_identifier"], t0_np, strict=True):
        before = (ent_t < t) & (ent_v != vid)
        times = ent_t[before]
        for w in counts:
            counts[w].append(int((times > t - np.timedelta64(w, "h")).sum()))
        if len(times):
            interval.append((t - times[-1]) / np.timedelta64(1, "m"))
            avail.append(times[-1])
        else:
            interval.append(np.nan)
            avail.append(np.datetime64("NaT", "ns"))
    for w, c in counts.items():
        out[f"verified_arrivals_last_{w}h"] = c
    out["recent_arrival_interval_minutes"] = interval
    out["avail__arrivals"] = pd.to_datetime(pd.Series(avail), utc=True)

    # traffic state as of t0, from each other verified vessel's latest observation
    tr = trace[trace["vessel_identifier"].isin(ent["vessel_identifier"].unique())
               | trace["vessel_identifier"].isin(v.index[v["classification_status"].isin(primary_statuses)])]
    per_vessel = {vid: (_naive_utc(g["timestamp_utc"]), g["state"].to_numpy(), g["longitude"].to_numpy(),
                        g["latitude"].to_numpy())
                  for vid, g in tr.sort_values("timestamp_utc").groupby("vessel_identifier")
                  if vid in v.index and v.loc[vid, "classification_status"] in primary_statuses}
    stale = np.timedelta64(int(state_staleness_minutes * 60), "s")
    cols = {k: [] for k in ["current_anchorage_vessel_count", "in_harbor_not_at_berth_count",
                            "berth_confirmed_count_total"] + [f"berth_confirmed_count_{t}" for t in terminals]}
    avail_state = []
    for vid, t in zip(out["vessel_identifier"], t0_np, strict=True):
        n_anchor = n_pre = 0
        berth_lon, berth_lat = [], []
        latest = np.datetime64("NaT", "ns")
        for other, (times, states, lon, lat) in per_vessel.items():
            if other == vid:
                continue
            k = np.searchsorted(times, t, side="right") - 1
            if k < 0 or t - times[k] > stale:
                continue
            latest = times[k] if np.isnat(latest) or times[k] > latest else latest
            s = states[k]
            n_anchor += s == AT_ANCHOR
            n_pre += s in PRE_BERTH
            if s == AT_BERTH:
                berth_lon.append(lon[k])
                berth_lat.append(lat[k])
        labels = geo.label(np.asarray(berth_lon), np.asarray(berth_lat), "terminal_berth", "terminal_id") if berth_lon else []
        cols["current_anchorage_vessel_count"].append(n_anchor)
        cols["in_harbor_not_at_berth_count"].append(n_pre)
        cols["berth_confirmed_count_total"].append(len(berth_lon))
        for term in terminals:
            cols[f"berth_confirmed_count_{term}"].append(int(sum(lab == term for lab in labels)))
        avail_state.append(latest)
    for k, vals in cols.items():
        out[k] = vals
    out["avail__traffic_state"] = pd.to_datetime(pd.Series(avail_state), utc=True)

    # weather: latest observation already published at t0 and not stale
    wx = weather.sort_values("available_time_utc")
    merged = pd.merge_asof(
        out[["prediction_time_utc"]].assign(_row=range(len(out))).sort_values("prediction_time_utc"),
        wx, left_on="prediction_time_utc", right_on="available_time_utc", direction="backward",
        tolerance=pd.Timedelta(hours=fcfg["weather_max_staleness_hours"])).sort_values("_row")
    rad = np.deg2rad(merged["wind_direction_degrees"].to_numpy(float))
    out["wind_speed_at_arrival"] = merged["wind_speed_knots"].to_numpy(float)
    out["wind_dir_sin_at_arrival"] = np.sin(rad)
    out["wind_dir_cos_at_arrival"] = np.cos(rad)
    out["visibility_at_arrival"] = merged["visibility_nm"].to_numpy(float)
    out["precipitation_at_arrival"] = merged["precipitation_mm"].to_numpy(float)
    out["avail__weather"] = merged["available_time_utc"].to_numpy()
    out["weather_observation_time_utc"] = merged["observation_time_utc"].to_numpy()
    out["weather_station_id"] = merged["station_id"].to_numpy()
    return out


def audit_features(specs: list[FeatureSpec], table: pd.DataFrame) -> pd.DataFrame:
    """Feature-availability audit: declared class plus an empirical per-row timestamp check.

    A feature is eligible only if it is static, or every row's availability timestamp is
    no later than that row's prediction timestamp.
    """
    rows = []
    for s in specs:
        violations = 0
        checked = 0
        if s.availability_column:
            avail = table[s.availability_column]
            mask = avail.notna()
            checked = int(mask.sum())
            violations = int((avail[mask] > table.loc[mask, "prediction_time_utc"]).sum())
        declared_ok = s.availability_class != "post_prediction"
        rows.append({**asdict(s), "rows_checked": checked, "rows_violating": violations,
                     "eligible": bool(declared_ok and violations == 0),
                     "present_in_table": s.feature_name in table.columns})
    return pd.DataFrame(rows)


def model_features(audit: pd.DataFrame, allow_oracle: tuple[str, ...] = ()) -> list[str]:
    """Features a model may use. Ineligible features are admitted only by explicit, named override."""
    ok = audit[(audit["eligible"] & audit["in_model"]) | audit["feature_name"].isin(allow_oracle)]
    return ok["feature_name"].tolist()
