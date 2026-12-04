"""SimPy model of a deliberately simplified berth queue.

Assumptions (all explicit, none validated against the real port):
  * berths are grouped into pools; a vessel can use any berth of its own pool and no
    other. One pool per terminal encodes "terminals are not interchangeable"; a single
    pool is the homogeneous-berth assumption. Berths inside a pool are identical;
  * first-come-first-served, no priorities, no tides, pilots, tugs, channel
    restrictions, yard or labour constraints;
  * a vessel occupies exactly one berth for its service time;
  * a disruption removes berths as they next fall free (ongoing service is not
    interrupted) and may lengthen services that start while it is active.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import simpy

VESSEL_EVENTS = ("vessel_arrival", "queue_entry", "service_start", "service_end", "departure")


@dataclass(frozen=True)
class VesselSpec:
    vessel_id: int
    arrival_time: float                 # hours from simulation start
    service_time: float                 # hours
    vessel_category: str = "container"
    berth_pool: str = "all"             # compatible berths = the berths of this pool


@dataclass(frozen=True)
class Disruption:
    start_hour: float
    duration_hours: float
    berths_removed: int = 0
    service_multiplier: float = 1.0
    pool: str = "all"

    def active(self, t: float) -> bool:
        return self.start_hour <= t < self.start_hour + self.duration_hours


def make_vessels(arrivals: np.ndarray, services: np.ndarray, pools: np.ndarray | None = None) -> list[VesselSpec]:
    """Build vessel specs. Vessel ids follow the INPUT order, so the same id means the
    same vessel (and the same service draw) across scenarios."""
    arrivals = np.asarray(arrivals, dtype=float)
    services = np.asarray(services, dtype=float)
    if arrivals.shape != services.shape:
        raise ValueError("arrivals and services must have the same length")
    if not (np.isfinite(arrivals).all() and np.isfinite(services).all()):
        raise ValueError("arrival and service times must be finite")
    if (services < 0).any():
        raise ValueError("service times cannot be negative")
    if (arrivals < 0).any():
        raise ValueError("arrival times cannot be negative (time 0 is the simulation start)")
    pools = np.full(len(arrivals), "all", dtype=object) if pools is None else np.asarray(pools, dtype=object)
    if len(pools) != len(arrivals):
        raise ValueError("pools must have one entry per arrival")
    return [VesselSpec(i, float(arrivals[i]), float(services[i]), berth_pool=str(pools[i]))
            for i in range(len(arrivals))]


def as_pools(berths: int | dict[str, int]) -> dict[str, int]:
    return {"all": int(berths)} if isinstance(berths, int) else {str(k): int(v) for k, v in berths.items()}


def run_queue(vessels: list[VesselSpec], berths: int | dict[str, int], horizon: float,
              disruption: Disruption | None = None) -> pd.DataFrame:
    """Simulate until ``horizon`` and return the event log (time, event, vessel_id, pool)."""
    pools = as_pools(berths)
    if not pools or min(pools.values()) < 1:
        raise ValueError("every pool needs at least one berth")
    unknown = {v.berth_pool for v in vessels} - set(pools)
    if unknown:
        raise ValueError(f"vessels reference berth pools with no capacity: {sorted(unknown)}")
    env = simpy.Environment()
    resources = {name: simpy.PriorityResource(env, capacity=n) for name, n in pools.items()}
    log: list[tuple[float, str, int, str]] = []

    def vessel(v: VesselSpec):
        yield env.timeout(v.arrival_time)
        pool = v.berth_pool
        log.append((env.now, "vessel_arrival", v.vessel_id, pool))
        log.append((env.now, "queue_entry", v.vessel_id, pool))
        with resources[pool].request(priority=1) as req:
            yield req
            log.append((env.now, "service_start", v.vessel_id, pool))
            hit = disruption is not None and disruption.pool == pool and disruption.active(env.now)
            yield env.timeout(v.service_time * (disruption.service_multiplier if hit else 1.0))
            log.append((env.now, "service_end", v.vessel_id, pool))
        log.append((env.now, "departure", v.vessel_id, pool))

    def outage(k: int, d: Disruption):
        yield env.timeout(d.start_hour)
        with resources[d.pool].request(priority=0) as req:   # next berth to fall free leaves service
            yield req
            log.append((env.now, "outage_start", -1 - k, d.pool))
            end = d.start_hour + d.duration_hours
            if env.now < end:
                yield env.timeout(end - env.now)
            log.append((env.now, "outage_end", -1 - k, d.pool))

    for v in vessels:
        env.process(vessel(v))
    if disruption:
        if disruption.pool not in pools:
            raise ValueError(f"disruption targets unknown pool {disruption.pool!r}")
        for k in range(min(disruption.berths_removed, pools[disruption.pool])):
            env.process(outage(k, disruption))
    env.run(until=horizon)
    out = pd.DataFrame(log, columns=["time", "event", "vessel_id", "pool"])
    out["_order"] = range(len(out))
    return out.sort_values(["time", "_order"]).drop(columns="_order").reset_index(drop=True)


def _pivot(log: pd.DataFrame) -> pd.DataFrame:
    v = log[log["vessel_id"] >= 0]
    return v.pivot_table(index="vessel_id", columns="event", values="time", aggfunc="first").reindex(
        columns=list(VESSEL_EVENTS))


def summarise(log: pd.DataFrame, berths: int | dict[str, int], horizon: float, warmup: float = 0.0) -> dict[str, float]:
    """Queue statistics over [warmup, horizon].

    Vessels still queued at the horizon are INCLUDED with their wait so far (a lower
    bound), so scenarios with unfinished queues are not flattered by survivorship.
    """
    n_berths = sum(as_pools(berths).values())
    p = _pivot(log)
    arrived = p[p["vessel_arrival"] >= warmup]
    started = arrived["service_start"].notna()
    wait = np.where(started, arrived["service_start"] - arrived["vessel_arrival"], horizon - arrived["vessel_arrival"])
    # time-weighted queue length
    q = log[log["event"].isin(["queue_entry", "service_start"]) & (log["vessel_id"] >= 0)].copy()
    q["delta"] = np.where(q["event"] == "queue_entry", 1, -1)
    q = q.groupby("time", sort=True)["delta"].sum()
    level = q.cumsum()
    times = np.concatenate([[0.0], level.index.to_numpy(), [horizon]])
    levels = np.concatenate([[0.0], level.to_numpy()])
    lo, hi = np.clip(times[:-1], warmup, horizon), np.clip(times[1:], warmup, horizon)
    span = max(horizon - warmup, 1e-9)
    busy = (np.clip(p["service_end"].fillna(horizon), warmup, horizon)
            - np.clip(p["service_start"], warmup, horizon)).dropna().sum()
    in_window = levels[(times[:-1] < horizon) & (times[1:] > warmup)]
    return {
        "mean_queue_wait_hours": float(wait.mean()) if len(wait) else np.nan,
        "median_queue_wait_hours": float(np.median(wait)) if len(wait) else np.nan,
        "p90_queue_wait_hours": float(np.quantile(wait, 0.9)) if len(wait) else np.nan,
        "mean_queue_length": float((levels * (hi - lo)).sum() / span),
        "maximum_queue_length": float(in_window.max()) if len(in_window) else 0.0,
        "berth_utilization": float(busy / (n_berths * span)),
        "vessels_arrived": int(len(arrived)),
        "vessels_completed": int(arrived["service_end"].notna().sum()),
        "unfinished_vessels": int(arrived["service_end"].isna().sum()),
        "vessels_still_queued": int((~started).sum()),
    }


def check_invariants(log: pd.DataFrame, berths: int | dict[str, int]) -> dict[str, bool]:
    """Structural checks every run must satisfy (capacity is checked pool by pool)."""
    pools = as_pools(berths)
    p = _pivot(log)
    done = p.dropna(subset=["service_end"])
    started = p.dropna(subset=["service_start"])
    occ = log[log["event"].isin(["service_start", "outage_start", "service_end", "outage_end"])].copy()
    occ["delta"] = np.where(occ["event"].str.endswith("start"), 1, -1)
    # at equal times releases are logged before the acquisitions they enable
    capacity_ok = all(g["delta"].cumsum().max() <= pools[name] for name, g in occ.groupby("pool"))
    q = log[log["event"].isin(["queue_entry", "service_start"]) & (log["vessel_id"] >= 0)]
    qlen = np.where(q["event"] == "queue_entry", 1, -1).cumsum()
    in_service = started["service_end"].isna().sum()
    queued = p["service_start"].isna().sum()
    return {
        "service_never_starts_before_arrival": bool((started["service_start"] >= started["vessel_arrival"] - 1e-9).all()),
        "berth_capacity_never_exceeded": bool(capacity_ok),
        "service_duration_non_negative": bool((done["service_end"] >= done["service_start"] - 1e-9).all()),
        "every_completed_vessel_released_its_berth": bool(done["departure"].notna().all()
                                                          and (done["departure"] >= done["service_end"] - 1e-9).all()),
        "queue_length_never_negative": bool(len(qlen) == 0 or qlen.min() >= 0),
        "vessel_accounting_balances": bool(len(p) == len(done) + in_service + queued),
        "events_in_order_per_vessel": bool((p["queue_entry"] >= p["vessel_arrival"] - 1e-9).all()),
    }
