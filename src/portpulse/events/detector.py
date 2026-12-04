"""State-machine reconstruction of harbour visits from quality-checked AIS.

The detector reads only AIS observations and geofences. It has no access to any
ground truth. See docs/event_definitions.md for the definitions and the reasoning
behind every state and transition.

Event semantics (all are AIS-*inferred*):
  harbor_entry     first inbound crossing of the harbour boundary (interpolated between
                   the last outside and first inside observation; both kept as interval)
  anchorage_start  start of a *confirmed stationary episode inside an anchorage polygon*.
                   This is candidate anchorage occupancy, not proof an anchor was down.
  anchorage_end    last stationary observation of that episode
  terminal_arrival start of a confirmed stationary episode inside a terminal berth zone
                   that lasted at least ``berth_min_minutes``
  berth_departure  last stationary observation of that episode
  harbor_exit      outbound crossing of the harbour boundary
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

from portpulse.geography.geodesy import GEOD, implied_speed_knots
from portpulse.geography.geofences import GeofenceSet

OUTSIDE = "OUTSIDE_HARBOR"
TRANSIT = "HARBOR_TRANSIT"
ANCH_CAND = "ANCHORAGE_CANDIDATE"
ANCH_CONF = "ANCHORAGE_CONFIRMED"
APPROACH = "TERMINAL_APPROACH"
BERTH_CAND = "BERTH_CANDIDATE"
BERTH_CONF = "BERTH_CONFIRMED"
DEPARTED = "DEPARTED"
UNKNOWN = "UNKNOWN"

MOVING = {TRANSIT, APPROACH}
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    UNKNOWN: {OUTSIDE, TRANSIT, APPROACH},
    OUTSIDE: {TRANSIT, UNKNOWN},
    TRANSIT: {APPROACH, ANCH_CAND, BERTH_CAND, DEPARTED, UNKNOWN},
    APPROACH: {TRANSIT, ANCH_CAND, BERTH_CAND, DEPARTED, UNKNOWN},
    ANCH_CAND: {ANCH_CONF, TRANSIT, APPROACH, DEPARTED, UNKNOWN},
    ANCH_CONF: {TRANSIT, APPROACH, DEPARTED, UNKNOWN},
    BERTH_CAND: {BERTH_CONF, TRANSIT, APPROACH, DEPARTED, UNKNOWN},
    BERTH_CONF: {TRANSIT, APPROACH, DEPARTED, UNKNOWN},
    DEPARTED: {OUTSIDE, TRANSIT, UNKNOWN},
}


class IllegalTransition(RuntimeError):
    """Raised if the detector attempts a transition that is not in ALLOWED_TRANSITIONS."""


@dataclass
class _Episode:
    kind: str                 # 'anchorage' | 'berth'
    zone: str
    terminal: str
    i_start: int
    start_observed: bool      # False when we first saw the vessel already stationary
    lon0: float
    lat0: float
    n_still: int = 1
    i_last_still: int = 0
    moving_run: int = 0
    confirmed: bool = False
    i_confirm: int = -1


def confidence_category(interval_minutes: float, thresholds: dict[str, float]) -> str:
    """Explicit rule: confidence is a function of the width of the plausible interval only."""
    if not np.isfinite(interval_minutes):
        return "uncertain"
    for name in ("high", "medium", "low"):
        if interval_minutes <= thresholds[name]:
            return name
    return "uncertain"


def stable_visit_id(vessel_identifier: str, start: pd.Timestamp) -> str:
    """Reproducible visit id from the vessel and the visit's first qualifying timestamp (minute)."""
    key = f"{vessel_identifier}|{start.floor('min').isoformat()}"
    return "V" + hashlib.sha1(key.encode()).hexdigest()[:12]


class VesselDetector:
    """Runs the state machine over one vessel's time-ordered observations."""

    def __init__(self, vessel_identifier: str, obs: pd.DataFrame, geo: GeofenceSet, p: dict) -> None:
        self.vid = vessel_identifier
        self.geo = geo
        self.p = p
        self.t = obs["timestamp_utc"].to_numpy()
        self.sec = (obs["timestamp_utc"] - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().to_numpy()
        self.ts = list(obs["timestamp_utc"])
        self.lon = obs["longitude"].to_numpy(float)
        self.lat = obs["latitude"].to_numpy(float)
        sog = obs["speed_over_ground_knots"].to_numpy(float)
        n = len(obs)
        implied = np.full(n, np.nan)
        if n > 1:
            _, _, d = GEOD.inv(self.lon[:-1], self.lat[:-1], self.lon[1:], self.lat[1:])
            implied[1:] = implied_speed_knots(d, np.diff(self.sec))
        self.spd = np.where(np.isnan(sog), implied, sog)   # fall back to implied speed if SOG unusable
        self.inside = geo.in_harbor(self.lon, self.lat)
        self.anch = geo.label(self.lon, self.lat, "anchorage")
        self.appr = geo.label(self.lon, self.lat, "terminal_approach", "terminal_id")
        self.berth = geo.label(self.lon, self.lat, "terminal_berth", "terminal_id")
        self.n = n
        self.state = UNKNOWN
        self.states = np.empty(n, dtype=object)
        self.visit_ids = np.full(n, "", dtype=object)
        self.events: list[dict] = []
        self.visits: list[dict] = []
        self.visit: dict | None = None
        self.ep: _Episode | None = None

    # -- helpers ---------------------------------------------------------------------
    def _set(self, new: str) -> None:
        if new != self.state and new not in ALLOWED_TRANSITIONS[self.state]:
            raise IllegalTransition(f"{self.state} -> {new} ({self.vid})")
        self.state = new

    def _moving_state(self, i: int) -> str:
        return APPROACH if (self.appr[i] or self.berth[i]) else TRANSIT

    def _dist(self, i: int, lon0: float, lat0: float) -> float:
        return GEOD.inv(lon0, lat0, self.lon[i], self.lat[i])[2]

    def _event(self, etype: str, est: pd.Timestamp, earliest: pd.Timestamp, latest: pd.Timestamp,
               available: pd.Timestamp, method: str, support: int, zone: str = "", terminal: str = "",
               observed: bool = True, boundary_edge: int = -1, crossing_class: str = "") -> dict:
        width = (latest - earliest).total_seconds() / 60.0
        conf = confidence_category(width, self.p["confidence_minutes"]) if observed else "uncertain"
        if not observed:
            status = "start_unobserved"
        elif width > self.p["primary_max_interval_minutes"]:
            status = "uncertain_gap"
        else:
            status = "ok"
        ev = {
            "vessel_identifier": self.vid, "visit_id": self.visit["visit_id"] if self.visit else "",
            "event_type": etype, "estimated_timestamp_utc": est,
            "earliest_plausible_timestamp_utc": earliest, "latest_plausible_timestamp_utc": latest,
            "interval_minutes": width, "timestamp_method": method, "available_time_utc": available,
            "zone_name": zone, "terminal_id": terminal, "geofence_version": self.geo.version,
            "detector_version": self.p["detector_version"], "quality_status": status,
            "confidence_category": conf, "supporting_observation_count": support,
            "boundary_edge": boundary_edge, "crossing_class": crossing_class,
        }
        self.events.append(ev)
        if self.visit is not None:
            self.visit["events"].append(ev)
        return ev

    def _open_visit(self, i: int, entry_observed: bool, start: pd.Timestamp) -> None:
        self.visit = {"visit_id": stable_visit_id(self.vid, start), "vessel_identifier": self.vid,
                      "i_first": i, "entry_observed": entry_observed, "exit_observed": False,
                      "long_gap": False, "open_at_end": False, "events": [],
                      "first_inside_utc": self.ts[i]}

    def _close_visit(self, i_last_inside: int, exit_observed: bool) -> None:
        v = self.visit
        assert v is not None
        v["exit_observed"] = exit_observed
        v["last_inside_utc"] = self.ts[i_last_inside]
        minutes = (self.ts[i_last_inside] - v["first_inside_utc"]).total_seconds() / 60.0
        only_crossings = all(e["event_type"] in ("harbor_entry", "harbor_exit") for e in v["events"])
        if minutes < self.p["min_inside_minutes"] and only_crossings:
            for e in v["events"]:           # transient boundary excursion: not a visit
                e["quality_status"] = "transient_crossing"
                e["visit_id"] = ""
            self.visit_ids[self.visit_ids == v["visit_id"]] = ""
        else:
            self.visits.append(v)
        self.visit = None

    def _crossing(self, i: int, etype: str) -> None:
        """Entry/exit between observation i-1 and i, interpolated on the boundary."""
        frac = self.geo.crossing_fraction(self.lon[i - 1], self.lat[i - 1], self.lon[i], self.lat[i])
        est = self.ts[i - 1] + (self.ts[i] - self.ts[i - 1]) * frac
        edge, cls = self.geo.classify_crossing(self.lon[i - 1], self.lat[i - 1], self.lon[i], self.lat[i],
                                               self.p.get("entry_vertex_tolerance_m", 500.0))
        if etype == "harbor_entry":
            self._open_visit(i, True, est)
        self._event(etype, est, self.ts[i - 1], self.ts[i], self.ts[i], "interpolated", 2,
                    boundary_edge=edge, crossing_class=cls)

    def _start_episode(self, i: int, kind: str, fresh: bool) -> None:
        zone = self.anch[i] if kind == "anchorage" else f"berth_{self.berth[i]}"
        terminal = "" if kind == "anchorage" else self.berth[i]
        v = self.visit
        assert v is not None
        # The start is observed only if we saw the vessel moving just before it stopped.
        observed = (not fresh) and i > 0 and not (v["i_first"] == i and not v["entry_observed"])
        self.ep = _Episode(kind, zone, terminal, i, bool(observed), self.lon[i], self.lat[i], i_last_still=i)
        self._set(ANCH_CAND if kind == "anchorage" else BERTH_CAND)

    def _in_place(self, i: int, release: bool) -> bool:
        """Position evidence: still in the episode's zone and within its dispersion radius."""
        ep, p = self.ep, self.p
        assert ep is not None
        in_zone = (self.anch[i] == ep.zone) if ep.kind == "anchorage" else (self.berth[i] == ep.terminal)
        slack = 1.5 if release else 1.0
        return bool(in_zone and self._dist(i, ep.lon0, ep.lat0) <= p[f"{ep.kind}_max_dispersion_m"] * slack)

    def _is_still(self, i: int, release: bool) -> bool:
        ep, p = self.ep, self.p
        assert ep is not None
        limit = p[f"{ep.kind}_release_sog_knots"] if release else p[f"{ep.kind}_max_sog_knots"]
        slow = not (self.spd[i] >= limit)        # NaN speed gives no evidence of movement
        return bool(slow and self._in_place(i, release))

    def _confirm(self, i: int) -> None:
        ep = self.ep
        assert ep is not None
        ep.confirmed, ep.i_confirm = True, i
        etype = "anchorage_start" if ep.kind == "anchorage" else "terminal_arrival"
        first = self.ts[ep.i_start]
        earliest = self.ts[ep.i_start - 1] if ep.start_observed else first
        # The vessel stopped somewhere between the last moving and the first stationary
        # observation; the midpoint halves the worst-case error and removes the late bias.
        self._event(etype, earliest + (first - earliest) / 2, earliest, first, self.ts[i],
                    "interval_midpoint", ep.n_still, ep.zone, ep.terminal, observed=ep.start_observed)
        self._set(ANCH_CONF if ep.kind == "anchorage" else BERTH_CONF)

    def _end_episode(self, i_next: int | None) -> None:
        """Close a confirmed episode. ``i_next`` is the first observation after it (None at end of data)."""
        ep = self.ep
        assert ep is not None
        if ep.confirmed and i_next is not None:
            etype = "anchorage_end" if ep.kind == "anchorage" else "berth_departure"
            last = self.ts[ep.i_last_still]
            nxt = self.ts[min(ep.i_last_still + 1, self.n - 1)]
            self._event(etype, last + (nxt - last) / 2, last, nxt, self.ts[i_next], "interval_midpoint",
                        ep.n_still, ep.zone, ep.terminal)
        self.ep = None

    # -- main loop -------------------------------------------------------------------
    def run(self) -> VesselDetector:
        p = self.p
        long_gap_s = p["long_gap_minutes"] * 60.0
        for i in range(self.n):
            fresh = False
            if i > 0 and (self.sec[i] - self.sec[i - 1]) > long_gap_s:
                holding = self.ep is not None and self.ep.confirmed and self.inside[i] and self._is_still(i, True)
                if self.visit is not None:
                    self.visit["long_gap"] = True
                if not holding:
                    if self.ep is not None:
                        self._end_episode(i)
                    self._set(UNKNOWN)
            if self.state == UNKNOWN:
                fresh = True
                if self.inside[i]:
                    if self.visit is None:
                        self._open_visit(i, False, self.ts[i])     # entry not observed
                    self._set(self._moving_state(i))
                else:
                    if self.visit is not None:
                        self._close_visit(i - 1, False)            # exit not observed
                    self._set(OUTSIDE)
            if self.state in (OUTSIDE, DEPARTED):
                if self.inside[i] and i > 0:
                    self._set(TRANSIT)
                    self._crossing(i, "harbor_entry")
                elif self.inside[i]:
                    self._set(TRANSIT)
                    self._open_visit(i, False, self.ts[i])
                else:
                    self._set(OUTSIDE)
            elif not self.inside[i]:
                # Any in-harbour state -> outside: close episode, record exit, close visit.
                if self.ep is not None:
                    self._end_episode(i)
                self._set(DEPARTED)
                self._crossing(i, "harbor_exit")
                self._close_visit(i - 1, True)

            if self.state in (ANCH_CAND, BERTH_CAND):
                ep = self.ep
                assert ep is not None
                if self._is_still(i, False):
                    ep.n_still += 1
                    ep.i_last_still = i
                    long_enough = (self.sec[i] - self.sec[ep.i_start]) >= p[f"{ep.kind}_min_minutes"] * 60.0
                    if long_enough and ep.n_still >= p[f"{ep.kind}_min_points"]:
                        self._confirm(i)
                else:
                    self.ep = None                                  # candidate rejected, no event
                    self._set(self._moving_state(i))
            elif self.state in (ANCH_CONF, BERTH_CONF):
                ep = self.ep
                assert ep is not None
                if self._is_still(i, True):
                    ep.n_still += 1
                    ep.i_last_still = i
                    ep.moving_run = 0
                else:
                    ep.moving_run += 1
                    # Being somewhere else is decisive at once; a speed reading alone must repeat.
                    if not self._in_place(i, True) or ep.moving_run >= p["release_consecutive_points"]:
                        self._end_episode(i)
                        self._set(self._moving_state(i))
            # Moving states (including one just re-entered above) may start a new candidate.
            if self.state in MOVING:
                if self.berth[i] and self.spd[i] < p["berth_max_sog_knots"]:
                    self._start_episode(i, "berth", fresh)
                elif self.anch[i] and self.spd[i] < p["anchorage_max_sog_knots"]:
                    self._start_episode(i, "anchorage", fresh)
                else:
                    self._set(self._moving_state(i))
            self.states[i] = self.state
            if self.visit is not None:
                self.visit_ids[i] = self.visit["visit_id"]
        if self.visit is not None:                                  # data ended inside the harbour
            self.visit["last_inside_utc"] = self.ts[self.n - 1]
            self.visit["open_at_end"] = True
            self.visits.append(self.visit)
            self.visit = None
        return self


def _summarise_visit(v: dict, status: str, p: dict, data_end: pd.Timestamp) -> dict:
    ev = {k: [e for e in v["events"] if e["event_type"] == k] for k in
          ("harbor_entry", "anchorage_start", "anchorage_end", "terminal_arrival", "berth_departure", "harbor_exit")}
    entry = ev["harbor_entry"][0] if ev["harbor_entry"] else None
    arrivals = ev["terminal_arrival"]
    arr = arrivals[0] if arrivals else None
    dep = ev["berth_departure"][0] if ev["berth_departure"] else None
    ext = ev["harbor_exit"][0] if ev["harbor_exit"] else None
    nat = pd.NaT
    row = {
        "visit_id": v["visit_id"], "vessel_identifier": v["vessel_identifier"], "classification_status": status,
        "first_inside_utc": v["first_inside_utc"], "last_inside_utc": v["last_inside_utc"],
        "entry_utc": entry["estimated_timestamp_utc"] if entry else nat,
        "entry_earliest_utc": entry["earliest_plausible_timestamp_utc"] if entry else nat,
        "entry_latest_utc": entry["latest_plausible_timestamp_utc"] if entry else nat,
        "entry_confidence": entry["confidence_category"] if entry else "none",
        "entry_crossing_class": entry["crossing_class"] if entry else "",
        "exit_crossing_class": ev["harbor_exit"][0]["crossing_class"] if ev["harbor_exit"] else "",
        "terminal_arrival_utc": arr["estimated_timestamp_utc"] if arr else nat,
        "terminal_arrival_earliest_utc": arr["earliest_plausible_timestamp_utc"] if arr else nat,
        "terminal_arrival_latest_utc": arr["latest_plausible_timestamp_utc"] if arr else nat,
        "terminal_arrival_available_utc": arr["available_time_utc"] if arr else nat,
        "terminal_arrival_confidence": arr["confidence_category"] if arr else "none",
        "terminal_id": arr["terminal_id"] if arr else "",
        "berth_departure_utc": dep["estimated_timestamp_utc"] if dep else nat,
        "exit_utc": ext["estimated_timestamp_utc"] if ext else nat,
        "n_anchorage_episodes": len(ev["anchorage_start"]),
        "n_terminal_calls": len(arrivals),
        "multi_terminal": len({a["terminal_id"] for a in arrivals}) > 1,
        "long_gap": v["long_gap"],
        "left_censored": entry is None,
        "right_censored": v["open_at_end"],
        "exit_not_observed": ext is None and not v["open_at_end"],
    }
    hours = 0.0
    for s, e in zip(ev["anchorage_start"], ev["anchorage_end"], strict=False):
        hours += (e["estimated_timestamp_utc"] - s["estimated_timestamp_utc"]).total_seconds() / 3600.0
    row["anchorage_hours_inferred"] = hours
    row["berth_occupancy_hours_inferred"] = (
        (dep["estimated_timestamp_utc"] - arr["estimated_timestamp_utc"]).total_seconds() / 3600.0
        if arr and dep and arr["quality_status"] != "start_unobserved" else np.nan)

    # Primary target and its uncertainty bounds.
    if entry and arr:
        h = 3600.0
        row["pre_terminal_elapsed_hours"] = (arr["estimated_timestamp_utc"] - entry["estimated_timestamp_utc"]).total_seconds() / h
        row["elapsed_lower_hours"] = (arr["earliest_plausible_timestamp_utc"] - entry["latest_plausible_timestamp_utc"]).total_seconds() / h
        row["elapsed_upper_hours"] = (arr["latest_plausible_timestamp_utc"] - entry["earliest_plausible_timestamp_utc"]).total_seconds() / h
    else:
        row["pre_terminal_elapsed_hours"] = row["elapsed_lower_hours"] = row["elapsed_upper_hours"] = np.nan
    # Right-censored target: entered, never seen arriving before data ended.
    row["censored_elapsed_lower_bound_hours"] = (
        (data_end - entry["estimated_timestamp_utc"]).total_seconds() / 3600.0
        if entry and not arr and row["right_censored"] else np.nan)

    limit = p["primary_max_interval_minutes"]
    if status != "verified_container":
        reason = f"vessel_status_{status}"
    elif entry is None:
        reason = "entry_not_observed"
    elif p.get("entry_definition", "any_boundary") == "seaward_entry_line" and entry["crossing_class"] != "seaward":
        reason = {"closure": "entry_via_closure_edge", "ambiguous": "entry_crossing_ambiguous"}.get(
            entry["crossing_class"], "entry_line_undocumented")
    elif arr is None:
        reason = "arrival_censored_at_data_end" if row["right_censored"] else "no_terminal_arrival_detected"
    elif arr["quality_status"] == "start_unobserved":
        reason = "arrival_start_not_observed"
    elif entry["interval_minutes"] > limit:
        reason = "entry_interval_too_wide"
    elif arr["interval_minutes"] > limit:
        reason = "arrival_interval_too_wide"
    else:
        reason = ""
    row["primary_eligible"] = reason == ""
    row["exclusion_reason"] = reason
    if reason == "":
        worst = max(entry["interval_minutes"], arr["interval_minutes"])
        row["data_quality_category"] = "high" if worst <= p["confidence_minutes"]["high"] else "medium"
        if v["long_gap"]:
            row["data_quality_category"] += "_long_gap"
    else:
        row["data_quality_category"] = "excluded"
    return row


ENTRY_DEFINITIONS = {
    "any_boundary": "first inbound crossing of any edge of the harbour polygon (v0.1.0 demo definition)",
    "seaward_entry_line": "first inbound crossing of the documented harbour-entry line only; entries through "
                          "land/river closures or near a corner are kept as events but are not sea arrivals",
}


def detect_events(ais: pd.DataFrame, geo: GeofenceSet, p: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Reconstruct events and visits for every vessel.

    ``ais`` must be the quality-checked, identity-resolved frame. Excluded rows are
    ignored. Returns (events, visits, per-observation state trace).
    """
    definition = p.get("entry_definition", "any_boundary")
    if definition not in ENTRY_DEFINITIONS:
        raise ValueError(f"unknown entry_definition {definition!r}; choose from {sorted(ENTRY_DEFINITIONS)}")
    if definition == "seaward_entry_line" and geo.entry_edges is None:
        raise ValueError(f"entry_definition 'seaward_entry_line' needs a geofence version that documents its "
                         f"entry line; {geo.version} does not")
    kept = ais[~ais["excluded"]].sort_values(["vessel_identifier", "timestamp_utc", "source_row_number"])
    data_end = kept["timestamp_utc"].max()
    events, visits, traces = [], [], []
    for vid, obs in kept.groupby("vessel_identifier", sort=True):
        status = obs["classification_status"].iloc[0]
        det = VesselDetector(str(vid), obs, geo, p).run()
        for e in det.events:
            e["classification_status"] = status
        events.extend(det.events)
        visits.extend(_summarise_visit(v, status, p, data_end) for v in det.visits)
        traces.append(pd.DataFrame({
            "vessel_identifier": vid, "visit_id": det.visit_ids, "timestamp_utc": obs["timestamp_utc"].to_numpy(),
            "longitude": det.lon, "latitude": det.lat, "speed_knots": det.spd, "state": det.states,
            "gap_minutes_before": obs["gap_minutes_before"].to_numpy(),
            "source_record_id": obs["source_record_id"].to_numpy(),
        }))
    # Transient crossings stay in the table (flagged) so that causal traffic counts can
    # see them; they belong to no visit.
    ev = pd.DataFrame(events)
    vs = pd.DataFrame(visits)
    if len(vs):
        vs = vs.sort_values("first_inside_utc").reset_index(drop=True)
    return ev, vs, pd.concat(traces, ignore_index=True)
