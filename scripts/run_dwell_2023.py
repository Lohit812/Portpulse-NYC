"""Terminal dwell and occupancy outcomes (docs/public_proxy_protocol.md §11).

    # evaluation windows must be processed first:
    for w in E1 E2 E3; do
      for s in ingest quality cohort events; do uv run portpulse run $s --config configs/research_2023_dwell/$w.yaml; done
      uv run python scripts/run_pilot_2023.py --config configs/research_2023_dwell/$w.yaml
    done
    uv run python scripts/run_dwell_2023.py

Descriptive: Kaplan-Meier dwell per window (censoring at window end) beside naive complete-stay
summaries; hourly anchorage and berth occupancy by AIS category. Predictive: IPCW-weighted training
on B1-B4, evaluation once on E1-E3 (2023-11-29..12-19 arrivals, never used before). B5 is not used.
Writes reports/research/dwell_2023/.
"""

from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.geography.geofences import GeofenceSet
from portpulse.proxy import dwell as dw
from portpulse.proxy import modeling as pm
from portpulse.vessels.lookup import _observations

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_proxy_track as rpt  # noqa: E402

OUT = REPO_ROOT / "reports/research/dwell_2023"
TRAIN = {b: f"configs/research_2023_blocks/{b}.yaml" for b in ("B1", "B2", "B3", "B4")}
EVAL = {w: f"configs/research_2023_dwell/{w}.yaml" for w in ("E1", "E2", "E3")}
STALE = pd.Timedelta(hours=6)


def load(name: str, path: str) -> dict:
    cfg = load_config(path)
    w = rpt.load_window(path)
    tiers = pd.read_parquet(cfg.path("reports") / "proxy" / f"tier_visits_{name}.parquet")
    return {"cfg": cfg, "visits": w["visits"], "events": w["events"], "static": w["static"], "tiers": tiers,
            "trace": pd.read_parquet(cfg.out("processed", "ais_states.parquet")),
            "obs": _observations(sorted(Path(p) for p in glob.glob(str(cfg.path("raw_ais"))))),
            "geo": GeofenceSet.load(cfg.path("geofences"))}


def occupancy(name: str, d: dict, hours: pd.DatetimeIndex) -> pd.DataFrame:
    """Vessels per hour whose latest state (<= hour, within 6 h) is anchorage or berth, by AIS category."""
    s = d["static"].reset_index()
    t = pd.to_numeric(s["declared_type"], errors="coerce").fillna(0)
    L = pd.to_numeric(s["declared_length_m"], errors="coerce").fillna(0)
    gov = set(d["tiers"].loc[d["tiers"]["gov_tier"] == pm.GOV, "mmsi"].astype(int))
    cat = np.select([s["mmsi"].isin(gov), t.between(70, 79) & (L >= 150), t.between(80, 89)],
                    ["government_container", "other_cargo_150m", "tanker"], "other_or_unknown")
    cats = dict(zip("MMSI" + s["mmsi"].astype(str), cat, strict=True))
    tr = d["trace"][["vessel_identifier", "timestamp_utc", "state"]].sort_values("timestamp_utc")
    grid = pd.DataFrame({"hour": hours}).sort_values("hour")
    rows = []
    for vid, g in tr.groupby("vessel_identifier"):
        m = pd.merge_asof(grid, g, left_on="hour", right_on="timestamp_utc", direction="backward", tolerance=STALE)
        m = m[m["state"].isin(["ANCHORAGE_CONFIRMED", "BERTH_CONFIRMED"])]
        if len(m):
            rows.append(m.assign(category=cats.get(vid, "other_or_unknown"))[["hour", "state", "category"]])
    occ = pd.concat(rows) if rows else pd.DataFrame(columns=["hour", "state", "category"])
    out = occ.groupby(["hour", "state", "category"]).size().unstack(["state", "category"], fill_value=0)
    out = out.reindex(hours, fill_value=0)
    out.columns = [f"{a.split('_')[0].lower()}__{b}" for a, b in out.columns]
    return out.assign(window=name)


def hours_for(cfg, scored=None) -> pd.DatetimeIndex:
    start, end = dw.window_bounds(cfg)
    if scored:
        a, b = (pd.Timestamp(x, tz="UTC") for x in scored)
        return pd.date_range(a, b + pd.Timedelta(hours=23), freq="h")
    return pd.date_range(start + dw.LOOKBACK, end - pd.Timedelta(hours=1), freq="h")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    km, occ, train_parts, eval_parts, flow = {}, [], [], [], {}
    for role, windows in (("train", TRAIN), ("eval", EVAL)):
        for name, path in windows.items():
            d = load(name, path)
            scored = d["cfg"]["pilot"].get("scored_arrival_dates_utc") if role == "eval" else None
            st = dw.stays(d["visits"], d["events"], d["tiers"], d["cfg"], scored)
            flow[name] = st["dwell_exclusion_reason"].replace("", "eligible").value_counts().to_dict()
            el = st[st["dwell_exclusion_reason"] == ""].copy()
            el["block"] = el["window"] = name
            km[name] = dw.km_summary(el)
            occ.append(occupancy(name, d, hours_for(d["cfg"], scored)))
            need = el[el["complete"]] if role == "train" else el[el["dwell_capped_h"].notna()]
            f = dw.features(need, d["events"], d["trace"], d["obs"], d["geo"], d["cfg"])
            rows = need.merge(f, on="visit_id")
            if role == "train":
                train_parts.append((el, rows))
            else:
                eval_parts.append(rows)
            print(name, "done", flush=True)
    occ_df = pd.concat(occ)
    occ_df[[c for c in occ_df.columns if c != "window"]] = occ_df.drop(columns="window").fillna(0)   # absent category = 0
    occ_df.to_csv(OUT / "hourly_occupancy.csv")
    all_train = pd.concat([e for e, _ in train_parts], ignore_index=True)
    w = dw.ipcw_weights(all_train)
    all_train["ipcw"] = w
    train = pd.concat([r for _, r in train_parts], ignore_index=True).merge(all_train[["visit_id", "ipcw"]], on="visit_id")
    ev = pd.concat(eval_parts, ignore_index=True)
    leak = int(((train["avail__traffic"] > train["prediction_time_utc"]).fillna(False)).sum()
               + ((ev["avail__traffic"] > ev["prediction_time_utc"]).fillna(False)).sum())
    train.to_parquet(OUT / "training_stays.parquet", index=False)
    ev.to_parquet(OUT / "evaluation_stays.parquet", index=False)
    g = dw.gate(all_train, ev)
    res = {"protocol": "docs/public_proxy_protocol.md §11", "eligibility_flow": flow, "kaplan_meier": km,
           "training": {"eligible_arrivals": int(len(all_train)), "complete": int(all_train["complete"].sum()),
                        "ipcw_max": float(w.max()), "ipcw_median": float(w.median())},
           "evaluation": {"stays": int(len(ev)), "vessels": int(ev["vessel_identifier"].nunique()) if len(ev) else 0,
                          "over_120h": int((ev["dwell_capped_h"] >= dw.CAP_H).sum()),
                          "departure_not_observed": int((~ev["complete"]).sum())},
           "feature_availability_violations": leak, "gate": g, "b5_used": False}
    occ_summary = {}
    for name, o in occ_df.groupby("window"):
        cols = [c for c in o.columns if c != "window"]
        occ_summary[name] = {c: {"mean": round(float(o[c].mean()), 2), "max": int(o[c].max()),
                                 "share_hours_ge1": round(float((o[c] >= 1).mean()), 3)} for c in cols}
    res["occupancy"] = occ_summary
    if g["open"]:
        out = dw.fit_and_score(train, ev, seed=load_config(EVAL["E1"])["seed"])
        for k in ("predictions", "metrics", "bootstrap", "cv"):
            out[k].to_csv(OUT / f"{k}.csv", index=False)
        res.update({"chosen": out["chosen"], "test_metrics": out["metrics"].to_dict("records"),
                    "decision_vs_median_baseline": out["decision"],
                    "eval_target": ev["dwell_capped_h"].describe().round(2).to_dict(),
                    "train_target_weighted_median": float(dw.WeightedMedian().fit(train, train["dwell_capped_h"],
                                                                                   train["ipcw"]).global_)})
    else:
        res["result"] = "gate closed: no model fitted or scored"
    (OUT / "dwell_summary.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
