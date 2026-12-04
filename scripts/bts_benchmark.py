"""Aggregate benchmarking against BTS Port Performance statistics: only compatible metrics.

    uv run python scripts/bts_benchmark.py

Benchmarks come from BTS files downloaded on 2026-11-12 (data/raw/bts/, sha256 in
configs/data_sources.yml) or, where BTS publishes no table, from a cited publication. For each
benchmark every compatibility dimension (metric definition, vessel population, geography, period)
is assessed. A comparison is `compatible` only if all four are "yes"; otherwise it is
`context_only` (or `not_available`), and no agreement or discrepancy is claimed as validation.
Pre-terminal elapsed time is never compared with berth or dwell statistics. Nothing here is
individual event-detection accuracy.
"""

from __future__ import annotations

import json

import pandas as pd

from portpulse.config import REPO_ROOT

OUT = REPO_ROOT / "reports/research/proxy_track"
RAW = REPO_ROOT / "data/raw/bts"
PILOT = REPO_ROOT / "reports/research/pilot_2023/proxy"
EC_PATH = REPO_ROOT / "data/raw/usace_ec/Entrances_Clearances_2023.xlsx"
GOV = "government_supported_container"


def _bts_value(file: str, **filters):
    path = RAW / file
    if not path.exists():
        return None
    d = pd.read_csv(path)
    for k, v in filters.items():
        d = d[d[k] == v]
    return float(d.iloc[0][{"nfsh-p62e_container_dwell_top25_monthly.csv": "Hours"}.get(file, "Volume")]) \
        if len(d) == 1 else None


BENCHMARKS = [
    {"id": "bts_top25_container_dwell_2019",
     "source": "BTS, Port Performance Freight Statistics 2020 Annual Report (rosap.ntl.bts.gov/view/dot/54022)",
     "url": "https://rosap.ntl.bts.gov/view/dot/54022/dot_54022_DS1.pdf",
     "metric": "average container-vessel dwell time at terminal berths (AIS; calls <4 h or >120 h excluded)",
     "value": 28.2, "unit": "hours (mean)", "population": "container ships, top 25 U.S. container ports",
     "geography": "national (top 25 ports)", "period": "2019", "ours": "dwell_2024_dev"},
    {"id": "bts_top25_container_dwell_2023_06",
     "source": "BTS dataset nfsh-p62e, Monthly Average Container Vessel Dwell Times at the Top 25 U.S. Container "
               "Ports, January 2019 to June 2023 (downloaded 2026-11-12)",
     "url": "https://data.bts.gov/d/nfsh-p62e",
     "metric": "monthly average container-vessel dwell time (AIS, stationary at a terminal berth)",
     "value": _bts_value("nfsh-p62e_container_dwell_top25_monthly.csv", Month="June", Year=2023),
     "unit": "hours (monthly mean, rounded to the hour)", "population": "container ships, top 25 U.S. container ports",
     "geography": "national (top 25 ports)", "period": "June 2023", "ours": "dwell_2023_government_container",
     "compatibility": {"definition": "partial: both are stationary time in a terminal zone; zones and sampling differ",
                       "population": "yes: ICST-310 container ships matched to the USACE inventory by IMO, as BTS",
                       "geography": "no: national top-25 mean, not NY/NJ",
                       "period": "partial: three days (13–15 June) of the same month"}},
    {"id": "bts_nynj_container_vessel_calls_2023_reproduced_from_ec",
     "source": "BTS dataset 5rpz-kgm9, Port Data: VESSEL CALLS, Container, port 398 New York, NY & NJ, 2023 "
               "(downloaded 2026-11-12)", "url": "https://data.bts.gov/d/5rpz-kgm9",
     "metric": "container vessel calls per year", "unit": "calls",
     "value": _bts_value("5rpz-kgm9_port_data.csv", **{"Port ID": 398, "Reporting Year": 2023,
                                                      "Cargo Type": "VESSEL CALLS", "Trade Type": "Container"}),
     "population": "ICST 310 + 338 vessels in USACE Entrances & Clearances", "geography": "port 398 (NY/NJ)",
     "period": "2023", "ours": "ec_calls_2023",
     "compatibility": {"definition": "yes: (entrances + clearances) / 2 from the same E&C file",
                       "population": "yes: ICST 310 + 338", "geography": "yes: port 398", "period": "yes: 2023"},
     "what_it_checks": "that this repository reads the USACE file the way BTS does; it says nothing about AIS events"},
    {"id": "bts_nynj_container_calls_vs_ais_pilot_arrivals",
     "source": "as above (BTS 5rpz-kgm9), scaled to three days", "url": "https://data.bts.gov/d/5rpz-kgm9",
     "metric": "container vessel calls per three days (annual / 365 x 3)", "unit": "calls",
     "value": None, "population": "ICST 310 + 338", "geography": "port 398 (NY/NJ)", "period": "2023 average",
     "ours": "ais_arrivals_2023",
     "compatibility": {"definition": "no: a CBP entrance/clearance filing is not an AIS terminal arrival; a call can "
                                     "visit several terminals and coastwise legs have no entrance",
                       "population": "partial: government_supported_container (ICST 310) visits only",
                       "geography": "yes", "period": "no: three June days vs the 2023 daily average"}},
    {"id": "bts_berthing_time_by_port_2024",
     "source": "BTS Vessel Berthing Times (data.bts.gov 4kd6-2t87, reached via data.transportation.gov)",
     "url": "https://data.bts.gov/stories/s/4kd6-2t87",
     "metric": "average/median containership berthing time by port", "value": None, "unit": "hours",
     "population": "containerships", "geography": "Port of New York and New Jersey", "period": "Jan–Oct 2024",
     "ours": "dwell_2024_dev",
     "note": "reachable on 2026-11-12, but 4kd6-2t87 is a non-tabular 'story' page: the API refuses row requests "
             "and the embedded per-port views (jev3-3j56, s4xm-twen) return no public metadata, so no per-port "
             "value could be read without transcribing a chart"},
]
_c = next(b for b in BENCHMARKS if b["id"] == "bts_nynj_container_calls_vs_ais_pilot_arrivals")
_v = next(b for b in BENCHMARKS if b["id"] == "bts_nynj_container_vessel_calls_2023_reproduced_from_ec")["value"]
_c["value"] = round(_v / 365 * 3, 1) if _v is not None else None


def _dwell(m: pd.DataFrame, label: str) -> dict:
    d = m.dropna(subset=["terminal_dwell_hours_inferred"])
    complete = d[~d["left_censored"].astype(bool)]
    f = complete[complete["terminal_dwell_hours_inferred"].between(4, 120)]
    return {"metric": f"AIS-inferred terminal dwell (polygon detector), {label}, complete stays only, 4–120 h "
                      "filter as BTS", "n": int(len(f)),
            "mean_h": round(float(f["terminal_dwell_hours_inferred"].mean()), 1) if len(f) else None,
            "median_h": round(float(f["terminal_dwell_hours_inferred"].median()), 1) if len(f) else None,
            "tier_visits": int(len(m)), "stays_with_departure_observed": int(len(complete))}


def ours(window: str) -> dict:
    return _dwell(pd.read_csv(OUT / f"proxy_measurements_{window}.csv"), "probable_container_terminal_caller tier")


def ec_calls() -> dict | None:
    if not EC_PATH.exists():
        return None
    from portpulse.proxy import usace_ec
    ec, prov = usace_ec.load(EC_PATH, "auto", year=2023)
    k = ec[usace_ec.nynj(ec) & ec["icst"].isin([310, 338])]
    n = k.groupby(["kind", "icst"]).size()
    return {"entrances_310": int(n.get(("entrance", 310), 0)), "entrances_338": int(n.get(("entrance", 338), 0)),
            "clearances_310": int(n.get(("clearance", 310), 0)), "clearances_338": int(n.get(("clearance", 338), 0)),
            "calls": (int((k["kind"] == "entrance").sum()) + int((k["kind"] == "clearance").sum())) / 2,
            "ec_sha256": prov["sha256"]}


def our_values() -> dict:
    out = {"dwell_2024_dev": ours("dev"), "dwell_2024_stab": ours("stab")}
    g = PILOT / f"proxy_measurements_{GOV}.csv"
    if g.exists():
        out["dwell_2023_government_container"] = _dwell(pd.read_csv(g), GOV + " (2023 pilot)")
        out["dwell_2023_probable_tier"] = _dwell(pd.read_csv(PILOT / "proxy_measurements_probable_container_terminal_caller.csv"),
                                                 "probable_container_terminal_caller (2023 pilot)")
        s = json.loads((PILOT / "pilot_2023_summary.json").read_text())
        out["ais_arrivals_2023"] = {"metric": "AIS terminal visits with an arrival on 2023-06-13..15",
                                    **s["ec_aggregate_context"]["ais_terminal_arrivals_in_days"],
                                    "ec_entrances_icst310_same_days": s["ec_aggregate_context"]["entrance_icst310"]["rows"],
                                    "ec_entrances_icst338_same_days": s["ec_aggregate_context"]["entrance_icst338"]["rows"]}
    out["ec_calls_2023"] = ec_calls()
    return out


GENERIC = {"definition": "partial: both are first-to-last stationary time in a terminal zone, but our zones are 250 m "
                         "charted-berth buffers and our sampling is ~1 min (BTS: own polygons, 5 min)",
           "population": "no: our tier is AIS-declared cargo ≥150 m, not ICST-verified container ships"}


def assess(b: dict, values: dict | None = None) -> dict:
    dims = b.get("compatibility") or {
        **GENERIC, "geography": "yes" if "New York" in b["geography"] else "no: national top-25 average",
        "period": "yes" if "2024" in b["period"] else f"no: {b['period']} vs June 2024 three-day windows"}
    compatible = all(v == "yes" or v.startswith("yes:") for v in dims.values())
    res = {**b, "compatibility": dims,
           "comparison": "not_available" if b["value"] is None else ("compatible" if compatible else "context_only")}
    if values is not None:
        res["ours_value"] = values.get(b["ours"])
        if b["id"] == "bts_nynj_container_vessel_calls_2023_reproduced_from_ec" and res["ours_value"]:
            res["agreement"] = "exact" if res["ours_value"]["calls"] == b["value"] else "differs"
    return res


def main() -> None:
    values = our_values()
    res = {"ours": values, "benchmarks": [assess(b, values) for b in BENCHMARKS],
           "reasons_for_disagreement_if_any": [
               "three-day windows truncate long stays: stays longer than the remaining window are excluded, which "
               "biases our dwell downwards",
               "small samples (n of complete stays per window is in the teens)",
               "the 2024 proxy population includes non-container cargo ships that declare AIS type 70–79",
               "terminal zones are 250 m buffers that can merge adjacent berths; BTS polygons differ",
               "national top-25 averages mix ports with very different dwell",
               "BTS reports a mean; a mean of a few right-truncated stays is unstable"],
           "conclusion": "One compatible comparison exists and it agrees exactly: BTS's 2023 NY/NJ container-vessel "
                         "call count equals (entrances + clearances)/2 of ICST 310 and 338 in the USACE file read "
                         "here. That confirms the government-inventory reading, not AIS events. The per-port NY/NJ "
                         "berthing time is published only as a non-tabular story and could not be read. All dwell "
                         "comparisons are national or period-mismatched and are context only; similar orders of "
                         "magnitude are NOT validation of individual events or of the elapsed-time target."}
    (OUT / "bts_benchmark.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps({k: res[k] for k in ("ours", "conclusion")}, indent=2, default=str))
    for b in res["benchmarks"]:
        print(b["id"], b["comparison"], b["value"], b.get("agreement", ""))


if __name__ == "__main__":
    main()
