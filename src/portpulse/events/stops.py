"""Second, independent berth detector: stop episodes + DBSCAN clustering (docs/public_proxy_protocol.md).

It shares no code with the polygon state machine (events/detector.py). Episodes come from AIS
kinematics alone. Geography enters only afterwards, when clusters are labelled by proximity to
NOAA/USACE facilities and the frozen v0.4.0 berth zones.

Distances between reports and to the episode median are geodesic (WGS84, pyproj.Geod). Polygon
operations (hulls, buffers, distances to zones) use a local azimuthal-equidistant projection centred
on the harbour; at < 30 km from the centre its distance error is far below the metre scale used here.
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
import shapely
from pyproj import Geod, Transformer
from shapely.geometry import MultiPoint, Point
from sklearn.cluster import DBSCAN

GEOD = Geod(ellps="WGS84")
EARTH_RADIUS_M = 6_371_008.8
_TO_M = Transformer.from_crs("EPSG:4326", "+proj=aeqd +lat_0=40.65 +lon_0=-74.05 +datum=WGS84 +units=m", always_xy=True)
_TO_LL = Transformer.from_crs("+proj=aeqd +lat_0=40.65 +lon_0=-74.05 +datum=WGS84 +units=m", "EPSG:4326", always_xy=True)


def to_m(g):
    return shapely.transform(g, lambda c: np.column_stack(_TO_M.transform(c[:, 0], c[:, 1])))


def to_ll(g):
    return shapely.transform(g, lambda c: np.column_stack(_TO_LL.transform(c[:, 0], c[:, 1])))


@dataclass(frozen=True)
class StopParams:
    speed_kn: float = 0.5
    min_dwell_min: float = 60.0
    max_gap_min: float = 30.0
    radius_m: float = 150.0
    implied_speed_margin_kn: float = 1.0


@dataclass(frozen=True)
class ClusterParams:
    eps_m: float = 250.0
    min_samples: int = 2


def downsample(ais: pd.DataFrame, minutes: float | None) -> pd.DataFrame:
    """Keep the first report per vessel per `minutes` bin (None/<=1: unchanged)."""
    if not minutes or minutes <= 1:
        return ais
    b = ais["timestamp_utc"].dt.floor(f"{int(minutes)}min")
    return ais.loc[~pd.DataFrame({"m": ais["mmsi"], "b": b}).duplicated()].copy()


def _episodes_one(mmsi, t, lon, lat, sog, p: StopParams, t_min, t_max) -> list[dict]:
    n = len(t)
    if n < 2:
        return []
    _, _, d = GEOD.inv(lon[:-1], lat[:-1], lon[1:], lat[1:])
    dt = np.diff(t).astype("timedelta64[ns]").astype(np.int64) / 1e9
    with np.errstate(divide="ignore", invalid="ignore"):
        implied = np.where(dt > 0, np.asarray(d) / dt * 1.943844, np.inf)
    slow = np.where(np.isnan(sog), True, sog <= p.speed_kn)
    gap = np.concatenate([[np.inf], dt / 60.0])
    out, i = [], 0
    while i < n:
        if not slow[i]:
            i += 1
            continue
        lons, lats = [lon[i]], [lat[i]]
        j = i
        while j + 1 < n:
            k = j + 1
            if not slow[k] or gap[k] > p.max_gap_min or implied[j] > p.speed_kn + p.implied_speed_margin_kn:
                break
            mlon, mlat = lons[len(lons) // 2], lats[len(lats) // 2]
            if GEOD.inv(mlon, mlat, lon[k], lat[k])[2] > p.radius_m:
                break
            bisect.insort(lons, lon[k])
            bisect.insort(lats, lat[k])
            j = k
        dur = (t[j] - t[i]).astype('timedelta64[ns]').astype(np.int64) / 6e10
        if dur >= p.min_dwell_min:
            mlon, mlat = lons[len(lons) // 2], lats[len(lats) // 2]
            prev_t = t[i - 1] if i > 0 else None
            next_t = t[j + 1] if j + 1 < n else None
            start_unobs = prev_t is None or (t[i] - prev_t) > np.timedelta64(int(p.max_gap_min * 60), 's')
            end_unobs = next_t is None or (next_t - t[j]) > np.timedelta64(int(p.max_gap_min * 60), 's')
            out.append({
                "mmsi": int(mmsi), "first_obs_utc": t[i], "last_obs_utc": t[j],
                "start_earliest_utc": prev_t if not start_unobs else t[i] - np.timedelta64(int(p.max_gap_min), "m"),
                "start_latest_utc": t[i], "end_earliest_utc": t[j],
                "end_latest_utc": next_t if not end_unobs else t[j] + np.timedelta64(int(p.max_gap_min), "m"),
                "start_unobserved": bool(start_unobs or t[i] - np.timedelta64(int(p.max_gap_min), "m") < t_min),
                "end_unobserved": bool(end_unobs or t[j] + np.timedelta64(int(p.max_gap_min), "m") > t_max),
                "n_reports": int(j - i + 1), "median_lon": float(mlon), "median_lat": float(mlat),
                "dwell_observed_hours": float(dur / 60)})
        i = j + 1
    return out


def stop_episodes(ais: pd.DataFrame, p: StopParams | None = None) -> pd.DataFrame:
    """Stop episodes of every vessel in quality-checked AIS (excluded rows dropped)."""
    p = p or StopParams()
    a = ais[~ais["excluded"]] if "excluded" in ais else ais
    a = a.dropna(subset=["timestamp_utc", "longitude", "latitude"]).sort_values(["mmsi", "timestamp_utc"])
    ts = a["timestamp_utc"]
    ts = (ts.dt.tz_convert("UTC").dt.tz_localize(None) if ts.dt.tz is not None else ts).to_numpy("datetime64[ns]")
    a = a.assign(_t=ts)
    t_min, t_max = ts.min(), ts.max()
    rows = []
    for mmsi, g in a.groupby("mmsi", sort=False):
        rows += _episodes_one(mmsi, g["_t"].to_numpy(), g["longitude"].to_numpy(float), g["latitude"].to_numpy(float),
                              g["speed_over_ground_knots"].to_numpy(float), p, t_min, t_max)
    ep = pd.DataFrame(rows)
    if len(ep):
        for c in ("first_obs_utc", "last_obs_utc", "start_earliest_utc", "start_latest_utc", "end_earliest_utc",
                  "end_latest_utc"):
            ep[c] = pd.to_datetime(ep[c]).dt.tz_localize("UTC")
        ep.insert(0, "episode_id", [f"S{m}_{i}" for i, m in enumerate(ep["mmsi"])])
    return ep


def cluster_episodes(ep: pd.DataFrame, c: ClusterParams | None = None) -> pd.Series:
    """DBSCAN (haversine) labels on episode medians; -1 = noise."""
    c = c or ClusterParams()
    if ep.empty:
        return pd.Series(dtype=int)
    X = np.radians(ep[["median_lat", "median_lon"]].to_numpy())
    lab = DBSCAN(eps=c.eps_m / EARTH_RADIUS_M, min_samples=c.min_samples, metric="haversine").fit_predict(X)
    return pd.Series(lab, index=ep.index, name="cluster")


@dataclass
class Geography:
    berth_zones_m: list           # (terminal_id, polygon in metres)
    anchorages_m: list            # (name, polygon in metres)
    container_points_m: list      # Points (USACE container dock records, ENC berths matched by v0.4.0)
    other_points_m: list          # Points (other USACE docks and ENC berths)


def label_cluster(hull_m, centroid_m, geo: Geography, near_m: float = 250.0) -> tuple[str, str]:
    """Geography label for a cluster (no AIS used): (label, terminal_id or facility)."""
    for name, poly in geo.anchorages_m:
        if poly.contains(centroid_m):
            return "anchorage", name
    best = min(((hull_m.distance(z), tid) for tid, z in geo.berth_zones_m), default=(np.inf, ""))
    if best[0] <= near_m:
        return "container_terminal", best[1]
    pts = [(hull_m.distance(q), "container") for q in geo.container_points_m] + \
          [(hull_m.distance(q), "other") for q in geo.other_points_m]
    pts = [x for x in pts if x[0] <= near_m]
    if pts:
        kind = min(pts)[1]
        return ("container_terminal", "container_dock_record") if kind == "container" else ("other_berth", "")
    return "unassigned", ""


def build_clusters(ep: pd.DataFrame, labels: pd.Series, geo: Geography, c: ClusterParams) -> pd.DataFrame:
    rows = []
    for k, g in ep.groupby(labels):
        if k < 0:
            continue
        pts = [to_m(Point(x, y)) for x, y in zip(g["median_lon"], g["median_lat"], strict=True)]
        hull = MultiPoint(pts).convex_hull
        cen = MultiPoint(pts).centroid
        lab, fac = label_cluster(hull, cen, geo)
        cll = to_ll(cen)
        rows.append({"cluster_id": int(k), "n_episodes": int(len(g)), "n_vessels": int(g["mmsi"].nunique()),
                     "centroid_lon": cll.x, "centroid_lat": cll.y, "label": lab, "facility": fac,
                     "hull_wkt_m": hull.buffer(1.0).wkt, "eps_m": c.eps_m})
    return pd.DataFrame(rows)


def assign_to_frozen(ep: pd.DataFrame, frozen: pd.DataFrame, eps_m: float) -> pd.DataFrame:
    """Nearest frozen cluster whose hull is within eps_m of the episode median (else -1)."""
    hulls = [(r.cluster_id, shapely.from_wkt(r.hull_wkt_m), r.label, r.facility) for r in frozen.itertuples()]
    cid, lab, fac = [], [], []
    for x, y in zip(ep["median_lon"], ep["median_lat"], strict=True):
        p = to_m(Point(x, y))
        best = min(((h.distance(p), i, label_, f) for i, h, label_, f in hulls), default=(np.inf, -1, "", ""))
        ok = best[0] <= eps_m
        cid.append(best[1] if ok else -1)
        lab.append(best[2] if ok else "unclustered")
        fac.append(best[3] if ok else "")
    return ep.assign(frozen_cluster=cid, cluster_label=lab, facility=fac)


def params_dict(p: StopParams, c: ClusterParams) -> dict:
    return {**asdict(p), **asdict(c)}
