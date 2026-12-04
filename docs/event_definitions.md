# Event definitions

All events are **inferred from AIS positions and geofences**. None is an operational record.
Parameters live in the `events` block of the config; the values quoted are the demo defaults.

## Why a state machine

A vessel's situation at any observation depends on where it was before (a slow point in an
anchorage means something different after 40 minutes of stillness than on first contact).
A state machine makes that history explicit, makes every decision a named transition that
can be tested, and is *causal*: the state at observation *i* uses only observations up to *i*.
The leakage audit relies on that property.

## States

| State | Meaning | Why it exists |
|---|---|---|
| `UNKNOWN` | Before the first observation, or after a silence longer than `long_gap_minutes` (360) | We refuse to carry a state across a long silence |
| `OUTSIDE_HARBOR` | Latest position is outside the harbour polygon | Baseline |
| `HARBOR_TRANSIT` | Inside the harbour, not in a terminal zone, no stationary episode | Default in-harbour state |
| `TERMINAL_APPROACH` | Inside a terminal approach or berth zone but not (yet) stationary | Separates "near a terminal" from "berthed" |
| `ANCHORAGE_CANDIDATE` | Slow (< 1.0 kn) inside an anchorage polygon | A candidate produces **no event** |
| `ANCHORAGE_CONFIRMED` | Candidate sustained ≥ 30 min, ≥ 4 points, all within 600 m of its first point | Sustained, spatially compact stillness |
| `BERTH_CANDIDATE` | Slow (< 0.5 kn) inside a berth zone | One point is never an arrival |
| `BERTH_CONFIRMED` | Candidate sustained ≥ 60 min, ≥ 5 points, within 150 m | "Evidence of a plausible subsequent berth stay" |
| `DEPARTED` | The observation at which the vessel is first seen outside again | Marks the exit crossing |

Allowed transitions are listed in `ALLOWED_TRANSITIONS` (`src/portpulse/events/detector.py`);
any other transition raises `IllegalTransition`. No route is prescribed: a visit may or may
not include an anchorage, may call at more than one terminal, and may leave without berthing.

## Events

| Event | Definition | Point estimate | Plausible interval |
|---|---|---|---|
| `harbor_entry` | First inbound crossing: previous observation outside, this one inside | Where the straight segment between the two observations meets the boundary | [previous observation, this observation] |
| `anchorage_start` | Start of a confirmed stationary episode in an anchorage polygon | Midpoint of the interval | [last moving observation, first stationary observation] |
| `anchorage_end` | End of that episode | Midpoint | [last stationary observation, next observation] |
| `terminal_arrival` | Start of a confirmed stationary episode in a berth zone | Midpoint | as for anchorage_start |
| `berth_departure` | End of that episode | Midpoint | as for anchorage_end |
| `harbor_exit` | Outbound crossing | Boundary interpolation | [last inside, first outside] |

Release rules: a confirmed episode ends at once if the vessel is observed outside the zone or
beyond 1.5× the dispersion radius; a speed reading above the release speed must repeat on
`release_consecutive_points` (2) observations, so one noisy SOG value does not end a berth stay.

**Anchorage wording.** `anchorage_*` events describe *occupancy of an anchorage polygon while
stationary*. They do not prove an anchor was deployed, and they say nothing about *why* the
vessel was there.

## Uncertainty and confidence

Every event stores `estimated`, `earliest_plausible` and `latest_plausible` timestamps.
`confidence_category` is a function of the interval width only:

| Width | Category |
|---|---|
| ≤ 10 min | high |
| ≤ 30 min | medium |
| ≤ 120 min | low |
| wider, or start not observed | uncertain |

`quality_status` is `ok`, `uncertain_gap` (interval wider than `primary_max_interval_minutes`, 30),
`start_unobserved` (the vessel was already stationary when first seen, so no arrival time exists)
or `transient_crossing`.

## Visits

A visit opens at a harbour entry, or at the first inside observation when the entry was not
seen (**left-censored**; no entry time is invented). It closes at a harbour exit, when the
vessel reappears outside after a long silence (**exit not observed**), or at the end of the data
(**right-censored**). Inside excursions shorter than 10 minutes with no other event are
transient crossings, not visits. `visit_id` is a hash of the vessel key and the visit's first
qualifying timestamp, so it does not change when later data are appended.

## Harbour-entry definitions (explicit research choice)

`events.entry_definition` selects one; the choice is recorded in every pilot summary.

| Definition | Meaning | Used by |
|---|---|---|
| `any_boundary` | First inbound crossing of any edge of the harbour polygon | Synthetic demo (frozen); v0.1.0 does not document an entry line |
| `seaward_entry_line` | First inbound crossing of the documented entry line (33 CFR 80.165 COLREGS line, ring edge 0) | Real-data research configuration |

Every crossing event records `boundary_edge` and `crossing_class`:
- `seaward`: exactly one edge crossed, it is on the entry line, and the crossing is at least
  `entry_vertex_tolerance_m` (500 m) from a corner shared with a closure edge.
- `closure`: exactly one edge crossed, a land or river closure (Hudson, East River, Jamaica Bay, Raritan, Shrewsbury).
- `ambiguous`: no clean intersection, several edges crossed (for example a long gap), or near such a corner.

Under `seaward_entry_line`, all events are kept. A visit whose first entry is `closure` is excluded
from the sea-arrival target with `entry_via_closure_edge`, and one whose entry is `ambiguous` with
`entry_crossing_ambiguous`. Left-censored visits remain `entry_not_observed`; no entry is invented.

## Target

`pre_terminal_elapsed_hours = terminal_arrival − harbor_entry` using the *first* terminal arrival
of the visit. Bounds: `elapsed_lower = arrival_earliest − entry_latest`,
`elapsed_upper = arrival_latest − entry_earliest`. A visit enters the primary analysis only if
the vessel is `verified_container`, both events were observed, and both intervals are ≤ 30 min.
Every excluded visit carries an `exclusion_reason`; counts are in `visit_eligibility_flow.csv`.

## What the target is not

It is not berth waiting time, not congestion delay, not anchorage waiting caused by berth
unavailability, not economic loss and not avoidable delay. It contains sailing time, pilotage,
any stop for any reason, and it starts only at the harbour boundary: time spent waiting
offshore before entry is invisible to it.
