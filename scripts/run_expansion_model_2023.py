"""2023 expansion: chronological-holdout modelling on the government-supported container tier
(docs/public_proxy_protocol.md §10). Run after every block has been processed:

    for b in B1 B2 B3 B4 B5; do
      for s in ingest quality cohort events; do uv run portpulse run $s --config configs/research_2023_blocks/$b.yaml; done
      uv run python scripts/run_pilot_2023.py --config configs/research_2023_blocks/$b.yaml
    done
    uv run python scripts/run_expansion_model_2023.py

Fit B1-B3, calibration B4, test B5 (scored once). The gate (§10.7) is checked before any model is
fitted. Primary analysis plus the single pre-declared sensitivity S1 (§10.9). Writes
reports/research/expansion_2023/model/. The strict real_modeling_gate() is not touched.
"""

from __future__ import annotations

import json
import sys

import pandas as pd

from portpulse.config import REPO_ROOT, load_config
from portpulse.features.build import audit_features, model_features
from portpulse.geography.geofences import GeofenceSet
from portpulse.proxy import modeling as pm

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_proxy_track as rpt  # noqa: E402

BLOCKS = ("B1", "B2", "B3", "B4", "B5")
EXP = REPO_ROOT / "reports/research/expansion_2023"
OUT = EXP / "model"


def block_table(b: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    path = f"configs/research_2023_blocks/{b}.yaml"
    cfg = load_config(path)
    w = rpt.load_window(path)
    trace = pd.read_parquet(cfg.out("processed", "ais_states.parquet"))
    tiers = pd.read_parquet(EXP / b / "proxy" / f"tier_visits_{b}.parquet")
    geo = GeofenceSet.load(cfg.path("geofences"))
    t = pm.build_table(b, w["visits"], w["events"], trace, w["static"], tiers, geo, cfg, w["ais"])
    v = w["visits"].copy()
    v["proxy_exclusion_reason"] = pm.proxy_eligibility(v, w["events"], cfg["events"])
    v = v.merge(tiers[["visit_id", "gov_tier"]], on="visit_id", how="left")
    flow = v[v["gov_tier"] == pm.GOV]["proxy_exclusion_reason"].replace("", "eligible").value_counts().to_dict()
    terminals = sorted({z.terminal_id for z in geo.of_type("terminal_berth")})
    audit = audit_features(pm.proxy_specs(cfg["features"]["arrival_windows_hours"], terminals), t)
    return t, audit, {"block": b, "role": cfg["pilot"]["role"], "window_utc": cfg["pilot"]["window_utc"],
                      "government_container_visits": int((v["gov_tier"] == pm.GOV).sum()),
                      "eligibility_flow_government_container": flow, "modelling_rows": int(len(t)),
                      "modelling_vessels": int(t["vessel_identifier"].nunique()), "seed": cfg["seed"]}


def run(table: pd.DataFrame, features: list[str], seed: int, label: str) -> dict:
    fit = table[table["role"] == "fit"].sort_values("prediction_time_utc").reset_index(drop=True)
    cal = table[table["role"] == "calibration"].reset_index(drop=True)
    test = table[table["role"] == "test"].reset_index(drop=True)
    g = pm.gate(fit, cal, test)
    res = {"analysis": label, "gate": g}
    if not g["open"]:
        res["result"] = "gate closed: no model fitted or scored"
        return res
    out = pm.fit_and_score(fit, cal, test, features, seed)
    sub = OUT / label
    sub.mkdir(parents=True, exist_ok=True)
    for k in ("predictions", "metrics", "bootstrap", "coverage", "cv"):
        out[k].to_csv(sub / f"{k}.csv", index=False)
    res.update({"chosen": out["chosen"], "test_metrics": out["metrics"].to_dict("records"),
                "decision_vs_median_baseline": pm.decision(out["bootstrap"]),
                "interval_coverage": out["coverage"].to_dict("records"),
                "target_by_role": table.groupby("role")[pm.TARGET].describe().round(3).to_dict("index")})
    return res


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    parts, audits, info = [], [], []
    for b in BLOCKS:
        t, a, i = block_table(b)
        parts.append(t.assign(role=i["role"]))
        audits.append(a.assign(block=b))
        info.append(i)
    table = pd.concat(parts, ignore_index=True)
    audit = pd.concat(audits, ignore_index=True)
    # A feature is usable only if it passes the availability audit in EVERY block.
    elig = audit.groupby("feature_name").agg(eligible=("eligible", "all"), in_model=("in_model", "all")).reset_index()
    features = [f for f in model_features(elig) if f in table.columns]
    table.to_parquet(OUT / "modeling_table.parquet", index=False)
    audit.to_csv(OUT / "feature_audit.csv", index=False)
    seed = info[0]["seed"]
    primary = run(table, features, seed, "primary")
    s1 = run(table[table["implied_speed_flags_entry_to_arrival"] == 0], features, seed, "S1_no_implied_speed_flags")
    summary = {"protocol": "docs/public_proxy_protocol.md §10", "population": pm.GOV + " visits meeting the frozen "
               "eligibility rules except the strict vessel-status rule", "blocks": info, "features": features,
               "features_failing_audit": elig.loc[~elig["eligible"], "feature_name"].tolist(),
               "rows_with_implied_speed_flags": int((table["implied_speed_flags_entry_to_arrival"] > 0).sum()),
               "primary": primary, "sensitivity_S1": s1, "strict_gate_touched": False,
               "interpretation": "AIS-inferred elapsed time for government-type-supported container visits; not "
                                 "verified event time, not berth waiting; predictability of a public proxy only."}
    (OUT / "expansion_model_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
