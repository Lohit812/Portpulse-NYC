"""Prediction-time leakage audit of the §10 modelling features (2023 expansion).

    uv run python scripts/audit_feature_leakage_2023.py

For every modelling row (B1-B5, 169 rows) the world is rebuilt from AIS truncated at that row's
prediction time t0 (= entry_latest_utc):
  * the frozen detector is re-run on quality-checked AIS with timestamp <= t0 (events, state trace);
  * AIS-declared vessel attributes (type = mode, length = max, exactly as static_by_mmsi) are
    recomputed from raw AIS rows with timestamp <= t0, so the traffic population "AIS cargo 70-79,
    >= 150 m" and the vessel's own length are what was knowable at t0;
  * compute_features is re-run and every model feature is compared with the stored value.

Writes reports/research/expansion_2023/leakage_audit/. The original §10 outputs are not modified.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.events.detector import detect_events
from portpulse.geography.geofences import GeofenceSet
from portpulse.proxy import modeling as pm
from portpulse.proxy.modeling import static_as_of
from portpulse.vessels.lookup import _observations

EXP = REPO_ROOT / "reports/research/expansion_2023"
OUT = EXP / "leakage_audit"
BLOCKS = ("B1", "B2", "B3", "B4", "B5")


def rebuild_row(row: pd.Series, ais: pd.DataFrame, obs: pd.DataFrame, geo, cfg) -> pd.Series:
    t0 = row["prediction_time_utc"]
    past = ais[ais["timestamp_utc"] <= t0]
    events, _, trace = detect_events(past, geo, cfg["events"])
    vessels = pm.proxy_vessels(static_as_of(obs, t0))
    status = dict(zip(vessels["vessel_identifier"], vessels["classification_status"], strict=True))
    ev = events.assign(classification_status=events["vessel_identifier"].map(status).fillna("other"))
    weather = pd.DataFrame({c: pd.Series(dtype=pd.Series([t0]).dtype if str(t).startswith("datetime") else t)
                            for c, t in pm.WEATHER_COLUMNS.items()})
    pred = pd.DataFrame([{"visit_id": row["visit_id"], "vessel_identifier": row["vessel_identifier"],
                          "prediction_time_utc": t0}])
    f = pm.compute_features(pred, ev, trace, vessels, weather, geo, cfg["features"], [pm.CONTEXT_STATUS],
                            cfg["events"]["long_gap_minutes"]).rename(columns=pm.rename_arrival_features).iloc[0]
    return f


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    table = pd.read_parquet(EXP / "model/modeling_table.parquet")
    summary = json.loads((EXP / "model/expansion_model_summary.json").read_text())
    features = summary["features"]
    rows = []
    for b in BLOCKS:
        cfg = load_config(f"configs/research_2023_blocks/{b}.yaml")
        ais = pd.read_parquet(cfg.out("interim", "ais_cohort.parquet"))
        obs = _observations(sorted(Path(p) for p in glob.glob(str(cfg.path("raw_ais")))))
        geo = GeofenceSet.load(cfg.path("geofences"))
        part = table[table["block"] == b]
        for _, r in part.iterrows():
            again = rebuild_row(r, ais, obs, geo, cfg)
            for f in features:
                old, new = r[f], again[f]
                same = (pd.isna(old) and pd.isna(new)) or (not pd.isna(old) and not pd.isna(new)
                                                          and np.isclose(float(old), float(new), rtol=0, atol=1e-9))
                rows.append({"block": b, "role": r["role"], "visit_id": r["visit_id"], "feature": f,
                             "stored": old, "truncated_rebuild": new, "differs": not same})
            print(b, r["visit_id"], "done", flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "feature_comparison.csv", index=False)
    summarise(d, table, features)


def classification_drift(table: pd.DataFrame) -> pd.DataFrame:
    """Per row: vessels whose 'AIS cargo 70-79, >= 150 m' class differs between AIS up to t0 and the whole window."""
    out = []
    for b in BLOCKS:
        cfg = load_config(f"configs/research_2023_blocks/{b}.yaml")
        obs = _observations(sorted(Path(p) for p in glob.glob(str(cfg.path("raw_ais")))))
        whole = pm.proxy_vessels(static_as_of(obs, pd.Timestamp("2100-01-01", tz="UTC")))
        whole_c = set(whole.loc[whole["classification_status"] == pm.CONTEXT_STATUS, "vessel_identifier"])
        for r in table[table["block"] == b].itertuples():
            v = pm.proxy_vessels(static_as_of(obs, r.prediction_time_utc))
            seen = set(v["vessel_identifier"])
            asof_c = set(v.loc[v["classification_status"] == pm.CONTEXT_STATUS, "vessel_identifier"])
            out.append({"visit_id": r.visit_id, "block": b, "cargo_whole_window": len(whole_c),
                        "cargo_as_of_t0": len(asof_c),
                        "whole_window_cargo_not_yet_cargo_at_t0": len((whole_c - asof_c) & seen),
                        "whole_window_cargo_not_yet_seen_at_t0": len(whole_c - seen),
                        "cargo_at_t0_not_cargo_in_whole_window": len(asof_c - whole_c)})
    return pd.DataFrame(out)


def summarise(d: pd.DataFrame, table: pd.DataFrame, features: list[str]) -> dict:
    diff = d[d["differs"]]
    by_feature = d.groupby("feature")["differs"].agg(["sum", "size"]).rename(columns={"sum": "rows_differing",
                                                                                        "size": "rows"})
    corrected = table.copy()
    for (vid, f), v in d.set_index(["visit_id", "feature"])["truncated_rebuild"].items():
        corrected.loc[corrected["visit_id"] == vid, f] = v
    corrected["length_band"] = pd.cut(corrected["vessel_length_m"], pm.LENGTH_BANDS, labels=pm.LENGTH_LABELS,
                                      right=False).astype(str)
    corrected.to_parquet(OUT / "modeling_table_truncated_rebuild.parquet", index=False)
    drift = classification_drift(table)
    drift.to_csv(OUT / "classification_drift.csv", index=False)
    band_changed = (corrected["length_band"].fillna("missing") != table["length_band"].fillna("missing")).sum()
    res = {"rows": int(table.shape[0]), "features": features, "values_compared": int(len(d)),
           "values_differing": int(len(diff)), "rows_with_any_difference": int(diff["visit_id"].nunique()),
           "by_feature": by_feature.reset_index().to_dict("records"),
           "differing_by_role": diff.groupby("role")["visit_id"].nunique().to_dict(),
           "length_band_changes": int(band_changed),
           "classification_drift": {
               "rows_where_some_whole_window_cargo_vessel_was_not_yet_cargo_at_t0":
                   int((drift["whole_window_cargo_not_yet_cargo_at_t0"] > 0).sum()),
               "max_vessels_reclassified_at_a_t0": int(drift["whole_window_cargo_not_yet_cargo_at_t0"].max()),
               "rows_where_a_cargo_vessel_was_cargo_at_t0_but_not_over_window":
                   int((drift["cargo_at_t0_not_cargo_in_whole_window"] > 0).sum()),
               "median_whole_window_cargo_vessels_not_yet_seen_at_t0":
                   float(drift["whole_window_cargo_not_yet_seen_at_t0"].median())}}
    (OUT / "leakage_audit_summary.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))
    return res


if __name__ == "__main__":
    import sys
    if "--summarise-only" in sys.argv:     # reuse the stored truncated rebuild (feature_comparison.csv)
        t = pd.read_parquet(EXP / "model/modeling_table.parquet")
        summarise(pd.read_csv(OUT / "feature_comparison.csv"), t,
                  json.loads((EXP / "model/expansion_model_summary.json").read_text())["features"])
    else:
        main()
