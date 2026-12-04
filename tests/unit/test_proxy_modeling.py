"""Public-proxy modelling (protocol §10) on FABRICATED rows (fictional MID 999 vessels)."""

import numpy as np
import pandas as pd
import pytest

from portpulse.proxy import modeling as pm

T0 = pd.Timestamp("2023-01-17T00:00Z")
ECFG = {"primary_max_interval_minutes": 30.0, "entry_definition": "seaward_entry_line"}


def _visit(vid, entry=True, cls="seaward", arr=True, right=False, e_int=2.0, a_int=2.0, q="ok"):
    e_t = T0 + pd.Timedelta(hours=1) if entry else pd.NaT
    a_t = T0 + pd.Timedelta(hours=3) if arr else pd.NaT
    v = {"visit_id": vid, "entry_utc": e_t, "terminal_arrival_utc": a_t, "right_censored": right}
    ev = []
    if entry:
        ev.append({"visit_id": vid, "event_type": "harbor_entry", "estimated_timestamp_utc": e_t,
                   "crossing_class": cls, "interval_minutes": e_int, "quality_status": "ok"})
    if arr:
        ev.append({"visit_id": vid, "event_type": "terminal_arrival", "estimated_timestamp_utc": a_t,
                   "crossing_class": "", "interval_minutes": a_int, "quality_status": q})
    return v, ev


@pytest.mark.parametrize("kw,reason", [
    ({}, ""), ({"entry": False}, "entry_not_observed"), ({"cls": "closure"}, "entry_via_closure_edge"),
    ({"cls": "ambiguous"}, "entry_crossing_ambiguous"), ({"arr": False}, "no_terminal_arrival_detected"),
    ({"arr": False, "right": True}, "arrival_censored_at_data_end"), ({"q": "start_unobserved"}, "arrival_start_not_observed"),
    ({"e_int": 31.0}, "entry_interval_too_wide"), ({"a_int": 45.0}, "arrival_interval_too_wide"),
])
def test_eligibility_mirrors_the_frozen_rules_without_the_status_rule(kw, reason):
    v, ev = _visit("V1", **kw)
    events = pd.DataFrame(ev, columns=["visit_id", "event_type", "estimated_timestamp_utc", "crossing_class",
                                       "interval_minutes", "quality_status"])
    events["estimated_timestamp_utc"] = pd.to_datetime(events["estimated_timestamp_utc"], utc=True)
    visits = pd.DataFrame([v])
    for c in ("entry_utc", "terminal_arrival_utc"):
        visits[c] = pd.to_datetime(visits[c], utc=True)
    assert pm.proxy_eligibility(visits, events, ECFG).iloc[0] == reason


def test_specs_exclude_unverified_static_weather_and_terminal():
    specs = {s.feature_name: s for s in pm.proxy_specs([3, 24], ["red_hook"])}
    assert specs["vessel_length_m"].in_model and "self-declared" in specs["vessel_length_m"].source
    for name in ("vessel_beam_m", "vessel_capacity_teu", "vessel_draft_m", "wind_speed_at_arrival", "month", "season",
                 "terminal_id"):
        assert not specs[name].in_model or specs[name].availability_class == "post_prediction", name
    assert "cargo150_arrivals_last_3h" in specs and not any(n.startswith("verified_") for n in specs)
    assert "70-79" in specs["cargo150_arrivals_last_3h"].source


def test_gate_counts_every_threshold():
    mk = lambda n, v: pd.DataFrame({"vessel_identifier": [f"MMSI99900{i % v:04d}" for i in range(n)]})  # noqa: E731
    assert pm.gate(mk(80, 30), mk(20, 10), mk(30, 15))["open"]
    closed = pm.gate(mk(79, 30), mk(19, 10), mk(29, 14))
    assert not closed["open"] and len(closed["reasons"]) == 4


def _table(n, start, rng, role):
    t = start + pd.to_timedelta(np.sort(rng.uniform(0, 7 * 24, n)), unit="h")
    length = rng.uniform(150, 400, n)
    y = 1.5 + 0.004 * (length - 150) + rng.gamma(2, 0.1, n)
    return pd.DataFrame({"visit_id": [f"{role}{i}" for i in range(n)],
                         "vessel_identifier": [f"MMSI999{rng.integers(0, 40):06d}" for _ in range(n)],
                         "block": role, "prediction_time_utc": t, "terminal_arrival_available_utc": t + pd.Timedelta(hours=4),
                         "terminal_id": "newark_elizabeth", "vessel_length_m": length,
                         "length_band": pd.cut(length, pm.LENGTH_BANDS, labels=pm.LENGTH_LABELS, right=False).astype(str),
                         "noise_feature": rng.normal(size=n), pm.TARGET: y,
                         "elapsed_lower_hours": y - 0.02, "elapsed_upper_hours": y + 0.02})


def test_fit_and_score_runs_and_the_decision_rule_needs_a_ci_below_zero():
    rng = np.random.default_rng(1)
    fit = pd.concat([_table(50, T0 + pd.Timedelta(days=60 * k), rng, "fit") for k in range(3)], ignore_index=True)
    cal, test = _table(30, T0 + pd.Timedelta(days=200), rng, "cal"), _table(40, T0 + pd.Timedelta(days=300), rng, "test")
    out = pm.fit_and_score(fit, cal, test, ["vessel_length_m", "noise_feature"], seed=7, n_boot=200)
    assert list(out["metrics"]["model"]) == pm.MODEL_ORDER and (out["metrics"]["n"] == 40).all()
    assert set(out["predictions"].query("split == 'test'")["visit_id"]) == set(test["visit_id"])
    d = pm.decision(out["bootstrap"])
    assert d["E_lightgbm"]["beats_median_baseline"] == (d["E_lightgbm"]["ci"][1] < 0)
    assert d["C_ridge"]["beats_median_baseline"]          # length drives the fabricated target strongly
    assert {"primary", "sensitivity"} == set(out["coverage"]["role"])


def test_static_as_of_ignores_ais_received_after_the_prediction_time():
    """Leakage guard (Task 1 audit): a vessel whose type/length is first broadcast after t0 is not yet
    'AIS cargo >= 150 m' at t0, although the whole-window static (static_by_mmsi) would say it is."""
    t = lambda h: (T0 + pd.Timedelta(hours=h)).tz_localize(None)  # noqa: E731  (observations are naive UTC)
    obs = pd.DataFrame({"mmsi": [999000001, 999000001, 999000002, 999000002],
                        "t": [t(0), t(5), t(0), t(5)], "vessel_type": [None, 70, 70, 70],
                        "length": [None, 300.0, 120.0, 330.0]})
    early = pm.proxy_vessels(pm.static_as_of(obs, T0 + pd.Timedelta(hours=1))).set_index("vessel_identifier")
    late = pm.proxy_vessels(pm.static_as_of(obs, T0 + pd.Timedelta(hours=6))).set_index("vessel_identifier")
    assert early.loc["MMSI999000001", "classification_status"] == "other"
    assert early.loc["MMSI999000002", "classification_status"] == "other"      # 120 m as of t0
    assert early.loc["MMSI999000002", "length_overall_m"] == 120.0
    assert (late["classification_status"] == pm.CONTEXT_STATUS).all()
