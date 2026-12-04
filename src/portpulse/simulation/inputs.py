"""Arrival processes and service-time models for the queue simulation.

Every routine here validates its input and says explicitly when a sample is too small
to support a fit or a test, instead of returning NaN, dividing by zero or raising an
unexplained numpy error. Minimum sample sizes are module constants so they are visible
and testable.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

MIN_ARRIVALS_FOR_POISSON_CHECK = 20     # below this, the tests have almost no power
MIN_DURATIONS_FOR_FIT = 10              # below this, a log-sd estimate is not meaningful


class InsufficientDataError(ValueError):
    """Raised when a sample is too small (or degenerate) to estimate what was asked."""


def _finite_1d(values, name: str) -> np.ndarray:
    x = np.asarray(values, dtype=float).ravel()
    if not np.isfinite(x).all():
        raise ValueError(f"{name} contains NaN or infinite values")
    return x


def empirical_replay(entry_times: pd.Series) -> np.ndarray:
    """Hours since the first arrival, preserving the observed order and clustering.

    Missing timestamps are dropped. An empty input gives an empty array.
    """
    t = entry_times.dropna().sort_values()
    if t.empty:
        return np.empty(0)
    return ((t - t.iloc[0]).dt.total_seconds() / 3600.0).to_numpy()


def poisson_check(arrival_hours: np.ndarray, local_hour: np.ndarray) -> dict:
    """Is a homogeneous Poisson process a reasonable description of the arrivals?

    Verdict rule (fixed in advance): plausible only if the KS test of inter-arrival
    times against an exponential, and the chi-square test of uniformity over hour of
    day, both have p >= 0.05 and the daily-count dispersion index is within 0.8-1.25.
    The KS p-value is approximate because the rate is estimated from the same data.

    With fewer than ``MIN_ARRIVALS_FOR_POISSON_CHECK`` arrivals, or fewer than two
    observed days, no test is run: ``verdict = "insufficient_data"``, the statistics are
    NaN and Poisson is NOT declared plausible (failing to reject on no data is not
    evidence for the assumption).
    """
    t = np.sort(_finite_1d(arrival_hours, "arrival_hours"))
    hours = _finite_1d(local_hour, "local_hour")
    if len(hours) != len(t):
        raise ValueError("arrival_hours and local_hour must have the same length")
    if ((hours < 0) | (hours >= 24)).any():
        raise ValueError("local_hour must be in [0, 24)")
    n = len(t)
    result = {"n_arrivals": int(n), "mean_interarrival_hours": np.nan, "interarrival_cv": np.nan,
              "ks_exponential_p": np.nan, "daily_count_dispersion_index": np.nan,
              "hour_of_day_uniformity_p": np.nan, "homogeneous_poisson_plausible": False,
              "verdict": "insufficient_data",
              "fitted_process": "nonhomogeneous_poisson_hour_of_day_profile"}
    if n < MIN_ARRIVALS_FOR_POISSON_CHECK:
        result["note"] = f"fewer than {MIN_ARRIVALS_FOR_POISSON_CHECK} arrivals"
        return result
    gaps = np.diff(t)
    positive = gaps[gaps > 0]
    if len(positive) < 2:
        result["note"] = "arrivals are (almost) all simultaneous"
        return result
    days = np.bincount(((t - t[0]) // 24).astype(int))
    if len(days) < 2:
        result["note"] = "arrivals span less than two days"
        return result
    ks = stats.kstest(positive / positive.mean(), "expon")
    dispersion = float(days.var(ddof=1) / days.mean())
    chi = stats.chisquare(np.bincount(hours.astype(int), minlength=24))
    plausible = bool(ks.pvalue >= 0.05 and chi.pvalue >= 0.05 and 0.8 <= dispersion <= 1.25)
    result.update({
        "mean_interarrival_hours": float(positive.mean()),
        "interarrival_cv": float(positive.std(ddof=1) / positive.mean()),
        "ks_exponential_p": float(ks.pvalue), "daily_count_dispersion_index": dispersion,
        "hour_of_day_uniformity_p": float(chi.pvalue), "homogeneous_poisson_plausible": plausible,
        "verdict": "plausible" if plausible else "rejected",
        "fitted_process": "homogeneous_poisson" if plausible else "nonhomogeneous_poisson_hour_of_day_profile",
        "simultaneous_arrival_pairs": int((gaps == 0).sum()),
    })
    return result


def hourly_rate_profile(arrival_hours: np.ndarray, hour_of_day: np.ndarray) -> np.ndarray:
    """Arrivals per hour for each hour of day (length 24). Empty input gives all zeros.

    The observation span is floored at one day, so a handful of arrivals within a few
    hours does not produce an absurd rate.
    """
    t = _finite_1d(arrival_hours, "arrival_hours")
    hod = _finite_1d(hour_of_day, "hour_of_day")
    if len(t) != len(hod):
        raise ValueError("arrival_hours and hour_of_day must have the same length")
    if len(t) == 0:
        return np.zeros(24)
    if ((hod < 0) | (hod >= 24)).any():
        raise ValueError("hour_of_day must be in [0, 24)")
    days = max((t.max() - t.min()) / 24.0, 1.0)
    return np.bincount(hod.astype(int), minlength=24) / days


def sample_arrivals(rate_by_hour: np.ndarray, horizon: float, rng: np.random.Generator,
                    start_hour_of_day: float = 0.0) -> np.ndarray:
    """Non-homogeneous Poisson arrivals by thinning (a flat profile gives a homogeneous process).

    An all-zero rate profile or a non-positive horizon is a valid process with no
    arrivals, so it returns an empty array. Negative or non-finite rates are errors.
    """
    rate = _finite_1d(rate_by_hour, "rate_by_hour")
    if rate.shape != (24,):
        raise ValueError("rate_by_hour must have exactly 24 values")
    if (rate < 0).any():
        raise ValueError("arrival rates cannot be negative")
    if not np.isfinite(horizon):
        raise ValueError("horizon must be finite")
    lam_max = float(rate.max())
    if lam_max == 0.0 or horizon <= 0:
        return np.empty(0)
    n = rng.poisson(lam_max * horizon)
    t = np.sort(rng.uniform(0, horizon, n))
    hod = np.floor((t + start_hour_of_day) % 24).astype(int)
    return t[rng.uniform(0, 1, n) < rate[hod] / lam_max]


def fit_lognormal(durations: np.ndarray, min_n: int = MIN_DURATIONS_FOR_FIT) -> dict:
    """Lognormal fit by moments of the logs, with a KS goodness-of-fit p-value (approximate).

    Non-finite and non-positive durations are dropped and counted. Raises
    :class:`InsufficientDataError` if fewer than ``min_n`` valid values remain or if they
    are all identical (no variability to estimate).
    """
    raw = np.asarray(durations, dtype=float).ravel()
    valid = np.isfinite(raw) & (raw > 0)
    x = raw[valid]
    if len(x) < min_n:
        raise InsufficientDataError(
            f"need at least {min_n} positive, finite durations to fit a lognormal; got {len(x)} "
            f"({int((~valid).sum())} invalid values dropped)")
    logs = np.log(x)
    sigma = float(logs.std(ddof=1))
    if sigma < 1e-9:
        raise InsufficientDataError("all durations are identical; log-sd cannot be estimated")
    mu = float(logs.mean())
    ks = stats.kstest((logs - mu) / sigma, "norm")
    return {"n": int(len(x)), "n_invalid_dropped": int((~valid).sum()), "mu_log": mu, "sigma_log": sigma,
            "mean_hours": float(np.exp(mu + sigma ** 2 / 2)), "median_hours": float(np.exp(mu)),
            "ks_lognormal_p": float(ks.pvalue)}


def lognormal_from_uniform(u: np.ndarray, mean_hours: float, sigma_log: float) -> np.ndarray:
    """Service times with a given MEAN and log-sd from uniforms (common random numbers)."""
    if not (np.isfinite(mean_hours) and mean_hours > 0):
        raise ValueError("mean service time must be a positive, finite number of hours")
    if not (np.isfinite(sigma_log) and sigma_log >= 0):
        raise ValueError("service-time log-sd must be finite and non-negative")
    u = _finite_1d(u, "u")
    if ((u < 0) | (u > 1)).any():
        raise ValueError("uniform draws must lie in [0, 1]")
    mu = np.log(mean_hours) - sigma_log ** 2 / 2
    return np.exp(mu + sigma_log * stats.norm.ppf(np.clip(u, 1e-12, 1 - 1e-12)))


def smooth_arrivals(arrivals: np.ndarray, alpha: float) -> np.ndarray:
    """Transparent smoothing rule: move each arrival a fraction ``alpha`` of the way to an
    evenly spaced schedule over the same span. Count and order are preserved; zero or one
    arrival is returned unchanged."""
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("smoothing alpha must be in [0, 1]")
    t = np.sort(_finite_1d(arrivals, "arrivals"))
    if len(t) < 2:
        return t
    even = np.linspace(t[0], t[-1], len(t))
    return (1 - alpha) * t + alpha * even


def smooth_within_terminal_day(arrivals: np.ndarray, pools: np.ndarray, start_utc: pd.Timestamp, alpha: float,
                               timezone: str = "America/New_York") -> np.ndarray:
    """Day-constrained, terminal-specific smoothing.

    Arrivals are grouped by (terminal, local calendar day). Within each group of n arrivals
    the k-th (in time order) moves a fraction ``alpha`` towards the k-th slot of an even
    schedule over that local day, at the midpoints day_start + (k + 0.5) * day_length / n.
    Nothing changes terminal or day, counts per terminal-day are preserved, order within a
    group is preserved, and no arrival moves by more than ``alpha`` x one day. Results are
    returned in the input order.
    """
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("smoothing alpha must be in [0, 1]")
    t = _finite_1d(arrivals, "arrivals")
    pools = np.asarray(pools, dtype=object)
    if len(pools) != len(t):
        raise ValueError("pools must have one entry per arrival")
    if len(t) == 0:
        return t
    start = pd.Timestamp(start_utc)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    local = (start + pd.to_timedelta(t, unit="h")).tz_convert(timezone)
    day = local.normalize()
    # day boundaries in hours since start (DST days are 23 or 25 hours long)
    day_start = ((day.tz_convert("UTC") - start).total_seconds() / 3600.0).to_numpy()
    next_day = (((day + pd.Timedelta(days=1)).normalize()).tz_convert("UTC") - start).total_seconds() / 3600.0
    day_len = next_day.to_numpy() - day_start
    out = t.copy()
    keys = pd.DataFrame({"pool": pools, "day": day.strftime("%Y-%m-%d")})
    for _, idx in keys.groupby(["pool", "day"]).groups.items():
        idx = np.asarray(sorted(idx, key=lambda i: t[i]))
        n = len(idx)
        target = day_start[idx[0]] + (np.arange(n) + 0.5) * day_len[idx[0]] / n
        out[idx] = (1 - alpha) * t[idx] + alpha * target
    return out
