"""Deterministic SYNTHETIC AIS generator.

Everything produced here is fictional. Vessel names, MMSIs (unallocated MID 999),
IMO numbers and dates (year 2031) are invented; any resemblance to real vessels is
unintended. The generator exists to exercise the software, not to imitate the port's
statistics.

How visits are made up
----------------------
A hidden first-come-first-served berth queue per terminal decides whether a vessel
steams straight to a berth or waits in an anchorage. Wind, fog and random holds add
further delay. The resulting *true* event times are written to a separate
ground-truth directory that the reconstruction pipeline never reads.

Defects injected into the AIS stream: reporting gaps, exact duplicates, position
spikes, conflicting simultaneous positions, sentinel/invalid values, malformed
timestamps, out-of-order rows, an MMSI change and occasional wrong IMO broadcasts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import LineString

from portpulse.config import Config
from portpulse.geography.geodesy import bearing_deg, distance_m
from portpulse.geography.geofences import GeofenceSet

log = logging.getLogger(__name__)

KN_TO_MPS = 1852.0 / 3600.0
H = 3600.0

# Route way-points (lon, lat). Fictional simplification of the main approach.
WP = {
    "OFF": (-73.700, 40.380),
    "A": (-73.900, 40.468),
    "AMB": (-73.990, 40.530),
    "NARROWS": (-74.045, 40.606),
    "UPPER": (-74.050, 40.645),
    "KVK_E": (-74.070, 40.648),
    "KVK_M": (-74.110, 40.643),
    "BERGEN": (-74.145, 40.645),
    "NB_HOLD": (-74.135, 40.663),
    "BAY_TURN": (-74.058, 40.664),
    "AK": (-74.170, 40.642),
    "OIL_DOCK": (-74.105, 40.6445),  # non-container berth, outside every terminal zone
}
SPEED = {"OFF": 14, "A": 14, "ENTRY": 14, "AMB": 11, "NARROWS": 11, "UPPER": 9, "KVK_E": 7,
         "KVK_M": 7, "BERGEN": 7, "NB_HOLD": 6, "BAY_TURN": 6, "AK": 6, "BERTH": 4, "ANCH": 5,
         "OIL_DOCK": 4}
ROUTES = {
    "newark_elizabeth": ["AMB", "NARROWS", "UPPER", "KVK_E", "KVK_M", "BERGEN", "NB_HOLD"],
    "bayonne": ["AMB", "NARROWS", "UPPER", "BAY_TURN"],
    "howland_hook": ["AMB", "NARROWS", "UPPER", "KVK_E", "KVK_M", "BERGEN", "AK"],
    "oil_dock": ["AMB", "NARROWS", "UPPER", "KVK_E"],
}
BERTHS = {
    "newark_elizabeth": [(-74.150, 40.672), (-74.152, 40.682), (-74.154, 40.692)],
    "bayonne": [(-74.078, 40.667)],
    "howland_hook": [(-74.186, 40.641)],
    "oil_dock": [WP["OIL_DOCK"]],
}
ANCHORAGES = {  # centre, and the route way-point after which the vessel diverts
    "anchorage_gravesend": ((-74.018, 40.590), "AMB"),
    "anchorage_stapleton": ((-74.062, 40.623), "NARROWS"),
    "anchorage_bay_ridge": ((-74.031, 40.652), "NARROWS"),
}


def imo_with_check_digit(base6: int) -> int:
    """Append the IMO check digit to a six-digit base."""
    digits = [int(c) for c in f"{base6:06d}"]
    check = sum(d * w for d, w in zip(digits, range(7, 1, -1), strict=True)) % 10
    return base6 * 10 + check


@dataclass
class Track:
    """Piecewise-linear trajectory: knots plus the kind/speed of each interval."""

    t: list[float] = field(default_factory=list)
    lon: list[float] = field(default_factory=list)
    lat: list[float] = field(default_factory=list)
    kind: list[str] = field(default_factory=list)   # per interval: move|anchor|berth|hold
    sog: list[float] = field(default_factory=list)

    def start(self, t: float, pos: tuple[float, float]) -> None:
        self.t, self.lon, self.lat = [t], [pos[0]], [pos[1]]

    def move(self, pos: tuple[float, float], speed_kn: float) -> float:
        d = float(distance_m(self.lon[-1], self.lat[-1], pos[0], pos[1]))
        self.t.append(self.t[-1] + d / (speed_kn * KN_TO_MPS))
        self.lon.append(pos[0])
        self.lat.append(pos[1])
        self.kind.append("move")
        self.sog.append(speed_kn)
        return self.t[-1]

    def dwell(self, until: float, kind: str) -> float:
        until = max(until, self.t[-1] + 60.0)
        self.t.append(until)
        self.lon.append(self.lon[-1])
        self.lat.append(self.lat[-1])
        self.kind.append(kind)
        self.sog.append(0.0)
        return until


def _travel_seconds(points: list[tuple[float, float]], speeds: list[float]) -> float:
    total = 0.0
    for (a, b), s in zip(zip(points[:-1], points[1:], strict=True), speeds, strict=True):
        total += float(distance_m(a[0], a[1], b[0], b[1])) / (s * KN_TO_MPS)
    return total


def _make_weather(rng: np.random.Generator, start: pd.Timestamp, hours: int) -> pd.DataFrame:
    wind = np.empty(hours)
    wind[0] = 12.0
    for i in range(1, hours):
        wind[i] = 12.0 + 0.93 * (wind[i - 1] - 12.0) + rng.normal(0, 2.6)
    wind = np.clip(wind, 0, None)
    direction = np.mod(np.cumsum(rng.normal(0, 12, hours)) + 220, 360)
    fog = np.zeros(hours, bool)
    i = 0
    while i < hours:
        if rng.random() < 0.012:
            n = int(rng.integers(3, 10))
            fog[i:i + n] = True
            i += n
        i += 1
    visibility = np.where(fog, rng.uniform(0.1, 0.9, hours), np.clip(rng.normal(9.5, 1.0, hours), 2, 10))
    precip = np.where(rng.random(hours) < 0.08, rng.gamma(1.5, 1.2, hours), 0.0)
    obs = start + pd.to_timedelta(np.arange(hours), unit="h")
    df = pd.DataFrame({
        "station_id": "SYNTHETIC_HARBOR_STATION",
        "observation_time_utc": obs,
        "available_time_utc": obs + pd.Timedelta(minutes=10),  # assumed publication lag
        "wind_speed_knots": wind.round(1),
        "wind_direction_degrees": direction.round(0),
        "visibility_nm": visibility.round(2),
        "precipitation_mm": precip.round(2),
        "is_synthetic": True,
    })
    # A few missing observations so missingness handling is exercised.
    drop = rng.random(hours) < 0.02
    return df.loc[~drop].reset_index(drop=True)


def _make_registry(rng: np.random.Generator, syn: dict, start: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (hidden vessel truth, registry as a metadata provider would supply it)."""
    vessels, rows = [], []
    groups = (
        [("verified_container", syn["n_verified_container"])]
        + [("probable_container", syn["n_probable_container"])]
        + [("ambiguous", syn["n_ambiguous"])]
        + [("unknown", syn["n_unknown_container"])]
        + [("verified_non_container", syn["n_non_container"])]
    )
    k = 0
    far_future = pd.Timestamp("2099-01-01", tz="UTC")
    far_past = pd.Timestamp("2000-01-01", tz="UTC")
    for status, n in groups:
        for _ in range(n):
            k += 1
            is_box = status != "verified_non_container"
            teu = int(rng.choice([2800, 4500, 6500, 8500, 10000, 13000, 14500])) if is_box else 0
            imo = imo_with_check_digit(990000 + k)
            v = {
                "imo": imo, "mmsi": 999000000 + k, "true_is_container": is_box, "intended_status": status,
                "vessel_name": f"SYN {'BOX' if is_box else 'TANKER'} {k:02d}",
                "capacity_teu": teu,
                "length_overall_m": round(180 + 0.0135 * teu + rng.normal(0, 4), 1) if is_box else round(rng.uniform(140, 250), 1),
                "beam_m": round(28 + 0.0016 * teu + rng.normal(0, 0.6), 1) if is_box else round(rng.uniform(24, 44), 1),
                "static_status": bool(rng.random() < 0.2),  # never updates navigational status
            }
            vessels.append(v)
            base = {
                "imo": imo, "mmsi": v["mmsi"], "vessel_name": v["vessel_name"],
                "length_overall_m": v["length_overall_m"], "beam_m": v["beam_m"],
                "capacity_teu": teu if is_box else np.nan, "draft_m": np.nan,
                "classification_source": "SYNTHETIC_REGISTRY_A", "matching_method": "imo_exact",
                "verification_date": "2031-01-02", "source_confidence": "high",
                "valid_from_utc": far_past, "valid_to_utc": far_future, "is_synthetic": True,
            }
            if status == "verified_container":
                rows.append({**base, "vessel_category": "container"})
            elif status == "probable_container":
                rows.append({**base, "vessel_category": "container", "matching_method": "mmsi_name",
                             "source_confidence": "medium", "capacity_teu": np.nan})
            elif status == "ambiguous":
                rows.append({**base, "vessel_category": "container"})
                rows.append({**base, "vessel_category": "general_cargo",
                             "classification_source": "SYNTHETIC_REGISTRY_B"})
            elif status == "verified_non_container":
                rows.append({**base, "vessel_category": "tanker"})
            # status == "unknown": deliberately absent from the registry
    # One verified vessel changes MMSI mid-period: two registry rows with validity windows.
    change_at = start + pd.Timedelta(days=syn["n_days"] / 2)
    first = vessels[0]
    first["mmsi_after_change"] = 999000900
    first["mmsi_change_utc"] = change_at
    registry = pd.DataFrame(rows)
    idx = registry.index[registry["imo"] == first["imo"]][0]
    registry.loc[idx, "valid_to_utc"] = change_at
    second = registry.loc[idx].copy()
    second["mmsi"], second["valid_from_utc"], second["valid_to_utc"] = 999000900, change_at, far_future
    registry = pd.concat([registry, second.to_frame().T], ignore_index=True)
    for col in ("valid_from_utc", "valid_to_utc"):
        registry[col] = pd.to_datetime(registry[col], utc=True)
    registry = registry.astype({"imo": "int64", "mmsi": "int64", "length_overall_m": "float64",
                                "beam_m": "float64", "capacity_teu": "float64", "draft_m": "float64",
                                "is_synthetic": "bool"})
    return pd.DataFrame(vessels), registry


def _arrival_slots(rng: np.random.Generator, n_days: int, mean_per_day: float) -> np.ndarray:
    """Offshore start times (seconds from window start), deliberately bunched (non-Poisson)."""
    dow = [1.2, 1.1, 1.0, 0.9, 1.0, 0.8, 1.0]
    slots: list[float] = []
    for day in range(-3, n_days + 2):
        n = rng.poisson(mean_per_day * dow[day % 7])
        for _ in range(n):
            if rng.random() < 0.6:
                hour = rng.normal(rng.choice([10.0, 22.0]), 1.5)
            else:
                hour = rng.uniform(0, 24)
            slots.append(day * 86400 + hour * H)
    return np.sort(np.asarray(slots))


def _emit(track: Track, rng: np.random.Generator, anchor_phase: float) -> dict[str, np.ndarray]:
    """Sample a track at irregular times and add sensor noise."""
    T = np.asarray(track.t)
    n = int((T[-1] - T[0]) / 60) + 50
    t = T[0] + np.cumsum(rng.lognormal(np.log(120), 0.5, n))
    t = t[t < T[-1]]
    seg = np.clip(np.searchsorted(T, t, side="right") - 1, 0, len(track.kind) - 1)
    kind = np.asarray(track.kind)[seg]
    stationary = kind != "move"
    keep = ~stationary | (rng.random(len(t)) < 0.35)   # sparser reporting when not under way
    t, seg, kind, stationary = t[keep], seg[keep], kind[keep], stationary[keep]
    lon = np.interp(t, T, track.lon)
    lat = np.interp(t, T, track.lat)
    # Swinging at anchor (~110 m radius), GPS noise elsewhere.
    at_anchor = kind == "anchor"
    ang = 2 * np.pi * t / (6 * H) + anchor_phase
    lon = lon + np.where(at_anchor, 0.0013 * np.cos(ang), 0.0)
    lat = lat + np.where(at_anchor, 0.0010 * np.sin(ang), 0.0)
    sigma = np.where(kind == "berth", 3e-5, 7e-5)
    lon = lon + rng.normal(0, 1, len(t)) * sigma
    lat = lat + rng.normal(0, 1, len(t)) * sigma
    leg_cog = bearing_deg(track.lon[:-1], track.lat[:-1], track.lon[1:], track.lat[1:])
    sog = np.where(stationary, np.abs(rng.normal(0, 0.12, len(t))),
                   np.asarray(track.sog)[seg] + rng.normal(0, 0.3, len(t)))
    cog = np.where(stationary, rng.uniform(0, 360, len(t)), np.mod(leg_cog[seg] + rng.normal(0, 2, len(t)), 360))
    hdg = np.mod(np.where(stationary, anchor_phase * 57.3, cog) + rng.normal(0, 3, len(t)), 360)
    status = np.where(kind == "anchor", 1, np.where(kind == "berth", 5, 0))
    return {"t": t, "lon": lon, "lat": lat, "sog": np.clip(sog, 0, None), "cog": cog, "hdg": hdg,
            "status": status}


def generate(cfg: Config) -> dict[str, Path]:
    """Generate the synthetic demo inputs and the hidden ground truth. Returns written paths."""
    syn = cfg["synthetic"]
    rng = np.random.default_rng(cfg["seed"])
    start = pd.Timestamp(syn["start_utc"])
    n_days = int(syn["n_days"])
    window_end = n_days * 86400.0
    geo = GeofenceSet.load(cfg.path("geofences"))

    # Harbour-entry point: where the approach leg meets the harbour boundary.
    hit = LineString([WP["A"], WP["AMB"]]).intersection(geo.harbor.geometry.exterior)
    entry_pt = (hit.x, hit.y)

    weather = _make_weather(rng, start - pd.Timedelta(days=4), (n_days + 8) * 24)
    w_sec = (weather["observation_time_utc"] - start).dt.total_seconds().to_numpy()

    def weather_at(t: float) -> tuple[float, float]:
        i = int(np.clip(np.searchsorted(w_sec, t, side="right") - 1, 0, len(w_sec) - 1))
        return float(weather["wind_speed_knots"].iloc[i]), float(weather["visibility_nm"].iloc[i])

    vessels, registry = _make_registry(rng, syn, start)
    boxes = vessels[vessels["true_is_container"]].reset_index(drop=True)
    others = vessels[~vessels["true_is_container"]].reset_index(drop=True)
    free_at = np.full(len(boxes), -1e12)
    berth_free = {term: [-1e12] * n for term, n in syn["hidden_berths"].items()}
    terminals = list(syn["terminal_shares"])
    shares = np.asarray([syn["terminal_shares"][t] for t in terminals])

    ais_parts: list[pd.DataFrame] = []
    truth_rows: list[dict] = []
    msg_counter = 0

    def run_visit(v: pd.Series, t_off: float, terminal: str, is_box: bool) -> float:
        nonlocal msg_counter
        route = ROUTES.get(terminal, ["AMB", "NARROWS"])
        speed_factor = rng.uniform(0.92, 1.08) * (0.88 if v["capacity_teu"] >= 12000 else 1.0)
        tr = Track()
        tr.start(t_off, WP["OFF"])
        tr.move(WP["A"], SPEED["A"])
        t_entry = tr.move(entry_pt, SPEED["ENTRY"])
        wind, vis = weather_at(t_entry)
        if wind > 24:
            speed_factor *= 0.85

        def sp(name: str) -> float:
            return SPEED[name] * speed_factor

        row = {"imo": int(v["imo"]), "true_is_container": is_box, "terminal_id": terminal,
               "entry_s": t_entry, "anchorage_name": None, "anchor_start_s": np.nan,
               "anchor_end_s": np.nan, "approach_hold": False}
        berth_idx, berth_pt = 0, BERTHS.get(terminal, [WP["NARROWS"]])[0]
        anchor_until = None
        anchorage = None
        if is_box:
            frees = berth_free[terminal]
            berth_idx = int(np.argmin(frees))
            berth_pt = BERTHS[terminal][berth_idx]
            pts = [entry_pt] + [WP[w] for w in route] + [berth_pt]
            direct = _travel_seconds(pts, [sp(w) for w in route] + [sp("BERTH")])
            wait = frees[berth_idx] - (t_entry + direct)
            forced = 0.0
            if wind > 24 or vis < 1.0:
                forced = rng.uniform(1.5, 5.0) * H          # weather hold
            elif rng.random() < 0.10:
                forced = rng.uniform(0.8, 3.0) * H          # unexplained pilot/tug hold
            if 0 < wait < 1.0 * H and forced == 0.0:
                speed_factor *= direct / (direct + wait + rng.uniform(300, 900))  # slow steaming
            elif wait >= 1.0 * H or forced > 0:
                anchorage = str(rng.choice(list(ANCHORAGES), p=[0.2, 0.5, 0.3]))
                anchor_until = max(frees[berth_idx] + rng.exponential(900) + 300, t_entry + forced)
        else:
            if terminal == "anchor_only":
                anchorage = "anchorage_stapleton"
            # non-container vessels do not interact with the hidden container queue

        # Inbound legs, with an optional anchorage diversion.
        for name in route:
            tr.move(WP[name], sp(name))
            if anchorage and ANCHORAGES[anchorage][1] == name:
                centre = ANCHORAGES[anchorage][0]
                spot = (centre[0] + rng.uniform(-0.005, 0.005), centre[1] + rng.uniform(-0.005, 0.005))
                t_a = tr.move(spot, sp("ANCH"))
                if is_box:
                    remaining = [spot] + [WP[w] for w in route[route.index(name) + 1:]] + [berth_pt]
                    rem_names = route[route.index(name) + 1:] + ["BERTH"]
                    t_leave = max(anchor_until - _travel_seconds(remaining, [sp(w) for w in rem_names]),
                                  t_a + 0.75 * H)
                else:
                    t_leave = t_a + rng.uniform(6, 20) * H
                tr.dwell(t_leave, "anchor")
                row.update(anchorage_name=anchorage, anchor_start_s=t_a, anchor_end_s=t_leave)
            if is_box and name == "NB_HOLD" and rng.random() < 0.2:
                # Slow/stationary in the approach zone but NOT at a berth (negative case).
                tr.dwell(tr.t[-1] + rng.uniform(8, 15) * 60, "hold")
                row["approach_hold"] = True

        if terminal == "anchor_only":
            t_arr, t_dep = np.nan, np.nan
        else:
            t_arr = tr.move(berth_pt, sp("BERTH"))
            if is_box:
                service = rng.lognormal(np.log(syn["service_hours_median"]), syn["service_hours_sigma"])
                service *= 0.8 + 0.4 * v["capacity_teu"] / 14500
            else:
                service = rng.uniform(8, 20)
            t_dep = tr.dwell(t_arr + service * H, "berth")
            if is_box:
                berth_free[terminal][berth_idx] = t_dep + rng.uniform(0.5, 1.5) * H
        # Outbound: reverse route back to sea.
        for name in list(reversed(route))[1:]:
            tr.move(WP[name], SPEED[name])
        t_exit = tr.move(entry_pt, 12)
        tr.move(WP["A"], 14)
        tr.move(WP["OFF"], 14)
        row.update(terminal_arrival_s=t_arr, berth_departure_s=t_dep, exit_s=t_exit)

        obs = _emit(tr, rng, anchor_phase=rng.uniform(0, 2 * np.pi))
        df = pd.DataFrame(obs)
        # Reporting gap, usually somewhere in the inbound phase.
        row["gap_injected"] = False
        if rng.random() < syn["gap_probability"]:
            hi = t_arr + H if np.isfinite(t_arr) else t_entry + 3 * H
            g0 = rng.uniform(t_entry - 0.5 * H, hi)
            g1 = g0 + rng.uniform(30, 150) * 60
            df = df[(df["t"] < g0) | (df["t"] > g1)]
            row["gap_injected"] = True
        df = df[(df["t"] >= 0) & (df["t"] <= window_end)].copy()
        if df.empty:
            return tr.t[-1]
        mmsi = int(v["mmsi"])
        df["mmsi"] = mmsi
        if "mmsi_change_utc" in v and pd.notna(v.get("mmsi_change_utc")):
            change_s = (v["mmsi_change_utc"] - start).total_seconds()
            df.loc[df["t"] >= change_s, "mmsi"] = int(v["mmsi_after_change"])
        df["imo"] = int(v["imo"])
        df.loc[rng.random(len(df)) < 0.10, "imo"] = 0          # static data not always present
        if v["static_status"]:
            df["status"] = 0
        df["msg_id"] = np.arange(msg_counter, msg_counter + len(df))
        msg_counter += len(df)
        ais_parts.append(df)
        if is_box:
            truth_rows.append(row)
        return tr.t[-1]

    # Container visits through the hidden queue.
    for t_off in _arrival_slots(rng, n_days, syn["mean_arrivals_per_day"]):
        candidates = np.flatnonzero(free_at <= t_off)
        if len(candidates) == 0:
            continue
        vi = int(rng.choice(candidates))
        v = boxes.iloc[vi]
        p = shares.copy()
        if v["capacity_teu"] >= 12000:      # largest vessels never call at the smallest terminal
            p[terminals.index("howland_hook")] = 0.0
        terminal = str(rng.choice(terminals, p=p / p.sum()))
        t_end = run_visit(v, float(t_off), terminal, is_box=True)
        free_at[vi] = t_end + rng.uniform(36, 96) * H

    # Non-container traffic (never part of the cohort).
    for day in range(0, n_days, 2):
        v = others.iloc[int(rng.integers(len(others)))]
        kind = "oil_dock" if rng.random() < 0.6 else "anchor_only"
        run_visit(v, day * 86400 + rng.uniform(0, 24) * H, kind, is_box=False)

    ais = pd.concat(ais_parts, ignore_index=True).sort_values("t", kind="stable").reset_index(drop=True)
    n = len(ais)
    # --- defect injection -------------------------------------------------------------
    wrong_imo_vessel = int(boxes.iloc[1]["imo"])
    m = (ais["imo"] == wrong_imo_vessel) & (rng.random(n) < 0.03)
    ais.loc[m, "imo"] = wrong_imo_vessel + 9                      # fails the check digit
    spike = rng.random(n) < syn["jump_rate"]
    ais.loc[spike, "lon"] += rng.choice([-1, 1], spike.sum()) * rng.uniform(0.3, 1.0, spike.sum())
    ais.loc[spike, "lat"] += rng.choice([-1, 1], spike.sum()) * rng.uniform(0.3, 1.0, spike.sum())
    inv = rng.random(n) < syn["invalid_value_rate"]
    which = rng.integers(0, 4, n)
    ais.loc[inv & (which == 0), "sog"] = 102.3
    ais.loc[inv & (which == 1), "hdg"] = 511
    ais.loc[inv & (which == 2), ["lat", "lon"]] = [91.0, 181.0]
    ais["ts"] = (start + pd.to_timedelta(ais["t"].round(0), unit="s")).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    ais.loc[inv & (which == 3), "ts"] = rng.choice(["", "not-a-date"], int((inv & (which == 3)).sum()))
    dup = ais[rng.random(n) < syn["duplicate_rate"]]
    conflict = ais[rng.random(n) < syn["conflict_rate"]].copy()
    conflict["lon"] += 0.02
    conflict["msg_id"] = np.arange(msg_counter, msg_counter + len(conflict))
    ais = pd.concat([ais, dup, conflict], ignore_index=True).sort_values("t", kind="stable").reset_index(drop=True)
    # Out-of-order delivery: swap a small share of neighbouring rows.
    order = np.arange(len(ais))
    for i in np.flatnonzero(rng.random(len(ais) - 1) < 0.005):
        order[i], order[i + 1] = order[i + 1], order[i]
    ais = ais.iloc[order]
    raw = pd.DataFrame({
        "mmsi": ais["mmsi"].to_numpy(), "imo": ais["imo"].to_numpy(), "ts": ais["ts"].to_numpy(),
        "lat": ais["lat"].round(6).to_numpy(), "lon": ais["lon"].round(6).to_numpy(),
        "sog": ais["sog"].round(1).to_numpy(), "cog": ais["cog"].round(1).to_numpy(),
        "hdg": ais["hdg"].round(0).to_numpy(), "nav_status": ais["status"].to_numpy(),
        "msg_id": ais["msg_id"].to_numpy(),
    })

    # --- ground truth (evaluation only) -----------------------------------------------
    truth = pd.DataFrame(truth_rows)
    for col in ["entry", "anchor_start", "anchor_end", "terminal_arrival", "berth_departure", "exit"]:
        truth[f"{col}_utc"] = start + pd.to_timedelta(truth.pop(f"{col}_s"), unit="s")
    truth = truth.sort_values("entry_utc").reset_index(drop=True)
    truth.insert(0, "truth_visit_id", [f"T{i:05d}" for i in range(len(truth))])
    truth["true_pre_terminal_elapsed_hours"] = (
        (truth["terminal_arrival_utc"] - truth["entry_utc"]).dt.total_seconds() / H)
    truth["window_start_utc"] = start
    truth["window_end_utc"] = start + pd.Timedelta(seconds=window_end)
    truth["is_synthetic"] = True

    out = {"raw_ais": cfg.path("raw_ais"), "registry": cfg.path("registry"), "weather": cfg.path("weather")}
    gt_dir = cfg.path("ground_truth_dir")
    gt_dir.mkdir(parents=True, exist_ok=True)
    out["raw_ais"].parent.mkdir(parents=True, exist_ok=True)
    raw.to_csv(out["raw_ais"], index=False)
    registry.to_csv(out["registry"], index=False)
    weather.to_parquet(out["weather"], index=False)
    truth.to_parquet(gt_dir / "visits_truth.parquet", index=False)
    vessels.drop(columns=["mmsi_change_utc"], errors="ignore").to_parquet(gt_dir / "vessels_truth.parquet", index=False)
    out["truth"] = gt_dir / "visits_truth.parquet"
    log.info("synthetic generation complete: %d AIS rows, %d container visits (truth), %d registry rows",
             len(raw), len(truth), len(registry))
    return out
