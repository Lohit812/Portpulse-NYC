"""Build the self-contained Google Colab notebook for PortPulse NYC v1.0.

    uv run --with nbformat python scripts/build_colab_notebook.py

Writes notebooks/PortPulse_NYC_end_to_end.ipynb. The notebook carries, as one embedded base64 zip:
the `portpulse` source package, the frozen geofence and config, and the saved 2023 study outputs
it analyses (vessel identifiers replaced by pseudonyms; IMO numbers and E&C row references removed).
It downloads one real MarineCadastre day itself for the live raw-AIS section.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile

import nbformat as nbf
import pandas as pd

from portpulse.config import REPO_ROOT

OUT = REPO_ROOT / "notebooks/PortPulse_NYC_end_to_end.ipynb"
R = REPO_ROOT / "reports/research"
WINDOWS = {"pilot": R / "pilot_2023/proxy/tier_membership_2023.csv",
           **{b: R / f"expansion_2023/{b}/proxy/tier_membership_{b}.csv" for b in ("B1", "B2", "B3", "B4", "B5")}}


def pseudonym(mmsi) -> str:
    return "V" + hashlib.sha256(f"portpulse-{int(mmsi)}".encode()).hexdigest()[:6].upper()


def pseudo_vid(s: pd.Series) -> pd.Series:
    return s.astype(str).str.removeprefix("MMSI").map(lambda m: pseudonym(m) if m.isdigit() else m)


def bundle() -> bytes:
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9)
    for p in sorted((REPO_ROOT / "src/portpulse").rglob("*.py")):
        z.write(p, "portpulse_src/" + str(p.relative_to(REPO_ROOT / "src")))
    z.write(REPO_ROOT / "geofences/versions/v0.4.0-enc.geojson", "geofences/v0.4.0-enc.geojson")
    z.write(REPO_ROOT / "configs/research.yaml", "configs/research.yaml")

    def put_df(df, name):
        b = io.BytesIO()
        (df.to_parquet(b, index=False) if name.endswith(".parquet") else b.write(df.to_csv(index=False).encode()))
        z.writestr("data/" + name, b.getvalue())

    # tier membership of every 2023 visit (identifiers pseudonymised, IMO / E&C row refs removed)
    tiers = []
    for w, p in WINDOWS.items():
        t = pd.read_csv(p)
        t["vessel"] = t["mmsi"].map(pseudonym)
        tiers.append(t.drop(columns=["mmsi", "ais_imo", "gov_matched_rows", "gov_matched_dates"]).assign(window=w))
    put_df(pd.concat(tiers, ignore_index=True), "tier_membership_2023.csv")
    g = pd.read_csv(R / "target_feasibility/government_container_visits.csv")
    g["vessel_identifier"] = pseudo_vid(g["vessel_identifier"])
    put_df(g, "government_container_visits.csv")
    mt = pd.read_parquet(R / "expansion_2023/model/modeling_table.parquet")
    mt["vessel_identifier"] = pseudo_vid(mt["vessel_identifier"])
    put_df(mt.drop(columns=["weather_station_id"]), "modeling_table.parquet")
    for name in ("training_stays", "evaluation_stays"):
        s = pd.read_parquet(R / f"dwell_2023/{name}.parquet")
        s["vessel_identifier"] = pseudo_vid(s["vessel_identifier"])
        put_df(s, f"{name}.parquet")
    for src, dst in [(R / "dwell_2023/hourly_occupancy.csv", "hourly_occupancy.csv"),
                     (R / "dwell_2023/pre_entry_offshore_waiting_exploratory.csv", "offshore_waiting.csv"),
                     (R / "expansion_2023/leakage_audit/feature_comparison.csv", "leakage_feature_comparison.csv")]:
        d = pd.read_csv(src)
        if "vessel_identifier" in d:
            d["vessel_identifier"] = pseudo_vid(d["vessel_identifier"])
        put_df(d, dst)
    for src, dst in [(R / "expansion_2023/model/expansion_model_summary.json", "reference/expansion_model_summary.json"),
                     (R / "expansion_2023/model/primary/metrics.csv", "reference/metrics.csv"),
                     (R / "expansion_2023/model/primary/bootstrap.csv", "reference/bootstrap.csv"),
                     (R / "expansion_2023/model/primary/coverage.csv", "reference/coverage.csv"),
                     (R / "dwell_2023/dwell_summary.json", "reference/dwell_summary.json"),
                     (R / "target_feasibility/target_feasibility_summary.json", "reference/target_feasibility_summary.json"),
                     (R / "expansion_2023/leakage_audit/leakage_audit_summary.json", "reference/leakage_audit_summary.json"),
                     (R / "proxy_track/bts_benchmark.json", "reference/bts_benchmark.json")]:
        z.write(src, "data/" + dst)
    m = json.loads((REPO_ROOT / "reports/html_view/portpulse_data.json").read_text())
    z.writestr("data/map.json", json.dumps({k: m[k] for k in ("bbox", "land", "zones", "density", "journeys", "entry_line")},
                                           separators=(",", ":")))
    z.close()
    return buf.getvalue()


def md(s):
    return nbf.v4.new_markdown_cell(s.strip("\n"))


def code(s, hidden=False):
    c = nbf.v4.new_code_cell(s.strip("\n"))
    if hidden:
        c.metadata["cellView"] = "form"
    return c


def cells(b64: str) -> list:
    C = []
    C.append(md(r'''
# PortPulse NYC: an end-to-end notebook

**What can free, public ship-tracking data tell us about container ships in New York Harbor, and can it predict their movements?**

This notebook walks through the whole PortPulse NYC v1.0 project, from raw radio pings to predictions. Each step is explained in plain language, so no maritime or statistics background is needed.

| Part | What you will see |
|---|---|
| 0 | Setup (installs nothing heavy; unpacks the data shipped inside this notebook) |
| 1 | The study area: New York Harbor on a chart |
| 2 | **Live:** download one real day of AIS, clean it, and turn pings into events |
| 3 | The 2023 study: which visits count, and how ships are classified |
| 4 | Exploratory analysis of the transit time (harbour entrance → berth) |
| 5 | The prediction experiment: models, metrics and the negative result |
| 6 | The leakage audit |
| 7 | Time at the berth (dwell), with censoring handled properly |
| 8 | Waiting: anchorages and offshore stops |
| 9 | **Predictions** with the models we built |
| 10 | What it all means, evidence levels and limitations |

**How to run.** In Colab choose *Runtime → Run all*. Everything runs on the free CPU runtime in about 3–6 minutes. Part 2 downloads one MarineCadastre daily file (about 330 MB). Set `RUN_RAW_AIS_DEMO = False` in Part 2 to skip the download.

> **What is and is not claimed.**
> * Every real-data number here is **AIS-inferred**: it is reconstructed from ship radio pings, not checked against port records.
> * "Container ship" means **government-supported type**: the ship's hull number matches a U.S. Army Corps of Engineers record with ship-type code 310. That is weaker than a fully verified identity, and 0 ships have one.
> * No event time has been confirmed by an independent operational record.
> * Vessel identifiers in the shipped data are replaced by pseudonyms such as `V3F2A1C`.
'''))
    C.append(md(r'''
## 0. Setup

The cell below checks for the few libraries the project needs. Colab already has most of them, so it usually installs only `duckdb`.
'''))
    C.append(code(r'''
import importlib, subprocess, sys
needed = {"duckdb": "duckdb", "lightgbm": "lightgbm", "shapely": "shapely", "pyproj": "pyproj", "yaml": "pyyaml", "pyarrow": "pyarrow"}
missing = [pip for mod, pip in needed.items() if importlib.util.find_spec(mod) is None]
if missing:
    print("installing:", missing)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *missing], check=True)
print("libraries ready")
'''))
    C.append(md(r'''
The next cell unpacks the **data bundle embedded in this notebook**. It holds four things:

* the project's own Python package (`portpulse`): the same code that produced every result;
* the frozen map shapes (geofence v0.4.0-enc) and the detector settings;
* the saved outputs of the 2023 study: visits, the modelling table, dwell stays, hourly anchorage counts and reference results;
* the map layers (land outline, one week of ship pings, four example voyages).

The cell's code is hidden in Colab because it contains about 2 MB of encoded data.
'''))
    C.append(code("#@title Unpack the embedded PortPulse bundle (hidden: ~2 MB of data)\n"
                  "import base64, io, zipfile, pathlib, sys\n"
                  f'BUNDLE_B64 = "{b64}"\n'
                  "ROOT = pathlib.Path('portpulse_bundle')\n"
                  "zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE_B64))).extractall(ROOT)\n"
                  "sys.path.insert(0, str(ROOT / 'portpulse_src'))\n"
                  "del BUNDLE_B64\n"
                  "print('unpacked to', ROOT.resolve())\n"
                  "print(sorted(p.name for p in (ROOT / 'data').iterdir()))", hidden=True))
    C.append(code(r'''
import json, math, warnings
import numpy as np, pandas as pd, matplotlib.pyplot as plt, matplotlib as mpl
from matplotlib.patches import Polygon as MplPolygon
warnings.filterwarnings("ignore")
DATA = ROOT / "data"
pd.set_option("display.max_columns", 30); pd.set_option("display.width", 160)
INK, TRACK, MAG, BERTH, MUTED, LAND = "#12232b", "#0a7484", "#a61e6f", "#c76d17", "#56707a", "#e6dcbf"
mpl.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.alpha": .25, "axes.titleweight": "bold", "axes.titlesize": 12, "font.size": 10})
def boxes(ax, groups, names):
    """Box plot that works on every matplotlib version (the 'labels' argument was renamed in 3.9)."""
    ax.boxplot(groups); ax.set_xticks(range(1, len(names) + 1)); ax.set_xticklabels(names)
TERM = {"newark_elizabeth": "Newark–Elizabeth", "howland_hook": "Howland Hook", "bayonne": "Bayonne", "red_hook": "Red Hook"}
REF = {k: json.loads((DATA / "reference" / f"{k}.json").read_text()) for k in
       ("expansion_model_summary", "dwell_summary", "target_feasibility_summary", "leakage_audit_summary")}
import portpulse
print("portpulse package loaded from", pathlib.Path(portpulse.__file__).parent)
'''))

    # ---------------- Part 1: map ----------------
    C.append(md(r'''
## 1. The study area: New York Harbor

Ships arrive from the Atlantic (bottom right), pass **Sandy Hook** into the Lower Bay and go under the Verrazzano Bridge (**the Narrows**). Then they either:
* turn to the closer terminals, **Red Hook** (Brooklyn) or **Bayonne**; or
* carry on through the narrow **Kill Van Kull** into Newark Bay, home of the largest terminal, **Port Newark–Elizabeth**.

The map overlays the official shapes ("geofences") the project uses:

| Shape | Source | Meaning |
|---|---|---|
| **Entry line** (magenta dashes) | Federal regulation, 33 CFR 80.165 | The boundary between sea and harbour. The transit clock starts here. |
| **Anchorages** (magenta outlines) | 33 CFR 110.155 | Areas where ships may wait |
| **Berth zones** (orange) | NOAA nautical charts | 250 m around each container quay |
| **Blue glow** | AIS archive | Every ping from one week (14–20 Nov 2023). The ships themselves draw the channels. |

Land is drawn from NOAA charts for the inner harbour only.
'''))
    C.append(code(r'''
MAP = json.loads((DATA / "map.json").read_text())
X0, Y0, X1, Y1 = MAP["bbox"]

def draw_chart(ax, extent=(-74.30, -73.70, 40.40, 40.74), traffic=True):
    d = MAP["density"]
    img = np.frombuffer(base64.b64decode(d["b64"]), dtype=np.uint8).reshape(d["h"], d["w"]) / 255
    if traffic:
        rgba = np.zeros((*img.shape, 4)); rgba[..., :3] = mpl.colors.to_rgb(TRACK); rgba[..., 3] = np.where(img > 0, .15 + .85 * img ** .85, 0)
        ax.imshow(rgba, extent=(X0, X1, Y0, Y1), origin="upper", zorder=1, interpolation="bilinear")
    for ring in MAP["land"]:
        ax.add_patch(MplPolygon(ring, closed=True, fc=LAND, ec="none", alpha=.55, zorder=2))
    for z in MAP["zones"]["anchorage"]:
        for r in z["rings"]: ax.add_patch(MplPolygon(r, closed=True, fc=MAG, ec=MAG, alpha=.18, lw=1, zorder=3))
    for z in MAP["zones"]["terminal_berth"]:
        for r in z["rings"]: ax.add_patch(MplPolygon(r, closed=True, fc=BERTH, ec=BERTH, alpha=.9, zorder=4))
    (a, b) = MAP["entry_line"]
    ax.plot([a[0], b[0]], [a[1], b[1]], ls="--", lw=2.4, color=MAG, zorder=5, label="entry line (clock starts)")
    for name, lon, lat in [("Sandy Hook", -74.005, 40.445), ("Lower Bay", -74.055, 40.53), ("Upper Bay", -74.05, 40.672),
                           ("Newark Bay", -74.142, 40.672), ("Kill Van Kull", -74.11, 40.6455), ("The Narrows", -74.04, 40.605),
                           ("Staten Island", -74.15, 40.592), ("Brooklyn", -73.955, 40.655), ("Atlantic Ocean", -73.78, 40.40)]:
        if extent[0] < lon < extent[1] and extent[2] < lat < extent[3]:
            ax.text(lon, lat, name, fontsize=8, style="italic", color=INK, ha="center", zorder=6, alpha=.8)
    ax.set_xlim(extent[:2]); ax.set_ylim(extent[2:]); ax.set_aspect(1 / math.cos(math.radians(40.55)))
    ax.set_xlabel("longitude"); ax.set_ylabel("latitude"); ax.grid(False)

fig, ax = plt.subplots(figsize=(10, 7.2))
draw_chart(ax)
ax.plot([], [], color=MAG, lw=6, alpha=.3, label="federal anchorage"); ax.plot([], [], color=BERTH, lw=6, label="container berth zone")
ax.legend(loc="lower left", fontsize=8); ax.set_title("New York Harbor: one week of AIS pings, the entry line, anchorages and berths")
plt.show()
print(f"{MAP['density']['rows']:,} AIS pings in the week shown")
'''))

    # ---------------- Part 2: raw AIS ----------------
    C.append(md(r'''
## 2. Live: from raw AIS pings to events (one real day)

**What is AIS?** Every large ship carries an *Automatic Identification System* transponder. Every few seconds it broadcasts:
* the ship's position, speed over ground and course;
* a radio ID (the **MMSI**);
* and, in separate "static" messages, the ship's type, length and hull number (the **IMO number**).

NOAA's [MarineCadastre](https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/) archives about one ping per ship per minute for all U.S. waters and publishes it for free.

This part repeats the project's first steps **live** on one real day, **14 November 2023**, the first day of the held-out test week:

1. **Download** the national daily file, about 330 MB zipped and about 8 million rows.
2. **Clip** it to the New York box. This keeps about 250,000 rows.
3. **Load** it into the project's standard table format.
4. **Clean** it: ten quality checks flag bad rows. They are never silently deleted.
5. **Detect events**: a state machine turns each ship's pings into harbour entry, anchorage, berth arrival, departure and exit events, each with a time window.
'''))
    C.append(code(r'''
RUN_RAW_AIS_DEMO = True   #@param {type:"boolean"}
DAY = "2023_11_14"
import urllib.request, time
raw_ok = False
zip_path = pathlib.Path(f"AIS_{DAY}.zip")
url = f"https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/AIS_{DAY}.zip"
if RUN_RAW_AIS_DEMO:
    try:
        if not zip_path.exists():
            t0 = time.time(); print("downloading", url)
            urllib.request.urlretrieve(url, zip_path)
            print(f"downloaded {zip_path.stat().st_size/1e6:.0f} MB in {time.time()-t0:.0f} s")
        raw_ok = True
    except Exception as e:
        print("Download failed (no internet or the server refused):", e, "\nPart 2 will use the embedded example voyages instead.")
else:
    print("Raw-AIS demo switched off; Part 2 uses the embedded example voyages.")
'''))
    C.append(code(r'''
if raw_ok:
    from portpulse.ingestion.clip import clip_file
    t0 = time.time()
    prov = clip_file(zip_path, "ais_nyc_clip.csv")     # keeps rows inside lon -74.35..-73.55, lat 40.30..40.80
    print(f"rows nationwide: {prov['rows_in']:,}   rows inside the New York box: {prov['rows_kept']:,}   ({time.time()-t0:.0f} s)")
    print("CSV parse mode:", prov.get("csv_parse_mode"), "| malformed rows rejected:", prov.get("rows_rejected_malformed"))
'''))
    C.append(md(r'''
### 2.1 A first look at the raw pings (EDA)

Before cleaning anything, it helps to look at the raw data:
* How many ships are there?
* What types are they? AIS type codes 70–79 mean "cargo" and 80–89 mean "tanker".
* How fast do they move?
* When during the day do the pings arrive?
'''))
    C.append(code(r'''
if raw_ok:
    raw = pd.read_csv("ais_nyc_clip.csv", usecols=["MMSI", "BaseDateTime", "LAT", "LON", "SOG", "VesselType", "Length", "Status"],
                      dtype={"MMSI": "int64"}, parse_dates=["BaseDateTime"])
    print(f"{len(raw):,} pings from {raw.MMSI.nunique():,} distinct radio IDs (MMSI)")
    types = pd.cut(raw.drop_duplicates("MMSI").VesselType, [-1, 29, 39, 59, 69, 79, 89, 99, 1e9],
                   labels=["0-29 other/unknown", "30-39 fishing/tug/special", "40-59 HSC/pilot/tug", "60-69 passenger",
                           "70-79 cargo", "80-89 tanker", "90-99 other", "unknown"]).value_counts().sort_index()
    fig, axs = plt.subplots(1, 3, figsize=(15, 3.8))
    types.plot.barh(ax=axs[0], color=TRACK); axs[0].set_title("Distinct ships by declared AIS type"); axs[0].set_xlabel("ships")
    raw.SOG.clip(upper=30).plot.hist(bins=60, ax=axs[1], color=TRACK, log=True); axs[1].set_title("Speed over ground (log count)"); axs[1].set_xlabel("knots (capped at 30)")
    raw.groupby(raw.BaseDateTime.dt.hour).MMSI.nunique().plot(ax=axs[2], marker="o", color=MAG); axs[2].set_title("Ships heard per UTC hour"); axs[2].set_xlabel("hour (UTC)")
    plt.tight_layout(); plt.show()
    big = raw[(raw.VesselType.between(70, 79)) & (raw.Length >= 150)]
    print(f"Large cargo ships (type 70-79, >= 150 m) seen today: {big.MMSI.nunique()}")
'''))
    C.append(md(r'''
Most pings come from small craft such as tugs, ferries and pilot boats, and many ships are stationary (speed 0). Only about twenty large cargo ships pass through on a typical day, and they are the ones this project follows.
'''))
    C.append(md(r'''
### 2.2 Cleaning: ten quality checks

Each check *flags* a row and records why; nothing is deleted silently. The flagged problems are:
* impossible coordinates;
* bad timestamps;
* duplicates;
* the "not available" codes (speed 102.3, heading 511);
* out-of-order rows;
* identity changes;
* two positions at the same time;
* sudden position spikes;
* implied speeds above 40 knots;
* gaps over 30 minutes.
'''))
    C.append(code(r'''
import yaml
CFG = yaml.safe_load((ROOT / "configs/research.yaml").read_text())
if raw_ok:
    from portpulse.ingestion.adapters import get_adapter
    from portpulse.quality.checks import run_quality_checks
    ais = get_adapter("marinecadastre").load("ais_nyc_clip.csv")
    q = run_quality_checks(ais, CFG["quality"])
    flags = q.filter(like="qf_").sum().sort_values()
    ax = flags.plot.barh(figsize=(8, 4), color=[MAG if v else MUTED for v in flags]); ax.set_title("Rows flagged by each quality check (one day)")
    ax.set_xlabel("rows"); plt.show()
    print(f"rows excluded from event detection: {int(q.excluded.sum()):,} of {len(q):,}")
    print("thresholds used:", {k: CFG["quality"][k] for k in ("max_implied_speed_knots", "gap_minutes", "spike_min_km")})
'''))
    C.append(md(r'''
### 2.3 From pings to events: the state machine

The detector follows each ship ping by ping through these states: **at sea → in the harbour → (anchored) → approaching a terminal → at the berth → departed**.

Each change of state becomes an **event** with an earliest and a latest plausible time, taken from the pings on either side. A berth arrival only counts after the ship has stayed still for 60 minutes, so it is *known* an hour after it happened.

All the rules come from the frozen settings in `configs/research.yaml`:
'''))
    C.append(code(r'''
from portpulse.events.detector import detect_events
from portpulse.geography.geofences import GeofenceSet
GEO = GeofenceSet.load(ROOT / "geofences/v0.4.0-enc.geojson")
print({k: CFG["events"][k] for k in ("entry_definition", "berth_min_minutes", "anchorage_min_minutes", "primary_max_interval_minutes")})
if raw_ok:
    q["classification_status"] = "unknown"          # vessel evidence is attached later (Part 3)
    t0 = time.time()
    events, visits, trace = detect_events(q, GEO, CFG["events"])
    print(f"{len(events)} events in {len(visits)} visits ({time.time()-t0:.0f} s)")
    display(events.event_type.value_counts().rename("events today").to_frame())
'''))
    C.append(md(r'''
### 2.4 Follow one ship

Next we pick a large cargo ship from today that crossed the entry line and reached a container berth, and draw its track and its speed. In the speed panel:
* the shaded bands are the detector's states;
* the vertical lines are the events.

If the download was skipped, the cell shows one of the four example voyages shipped with the notebook instead.
'''))
    C.append(code(r'''
STATE_COLOURS = {"OUTSIDE_HARBOR": MUTED, "HARBOR_TRANSIT": TRACK, "ANCHORAGE_CANDIDATE": MAG, "ANCHORAGE_CONFIRMED": MAG,
                 "TERMINAL_APPROACH": BERTH, "BERTH_CANDIDATE": BERTH, "BERTH_CONFIRMED": BERTH, "DEPARTED": TRACK}
def plot_voyage(track, evs, title):
    fig = plt.figure(figsize=(15, 5.5)); gs = fig.add_gridspec(1, 2, width_ratios=[1, 1.4])
    ax = fig.add_subplot(gs[0]); draw_chart(ax, extent=(-74.25, -73.75, 40.43, 40.72), traffic=True)
    ax.plot(track.lon, track.lat, color=INK, lw=1.6, zorder=7)
    for _, e in evs.iterrows():
        p = track.iloc[(track.t - e.t).abs().argmin()]; ax.scatter(p.lon, p.lat, s=40, color=MAG, zorder=8, edgecolor="white")
    ax.set_title(title)
    ax2 = fig.add_subplot(gs[1]); hrs = track.t / 60
    for st, g in track.groupby((track.state != track.state.shift()).cumsum()):
        ax2.axvspan(g.t.iloc[0] / 60, g.t.iloc[-1] / 60, color=STATE_COLOURS.get(g.state.iloc[0], MUTED), alpha=.15, lw=0)
    ax2.plot(hrs, track.sog, color=INK, lw=1); ax2.set_ylabel("speed (knots)"); ax2.set_xlabel("hours since start of track")
    for _, e in evs.iterrows():
        ax2.axvline(e.t / 60, color=MAG, lw=1); ax2.text(e.t / 60, ax2.get_ylim()[1] * .95, " " + e.type.replace("_", " "), rotation=90, va="top", fontsize=8, color=MAG)
    ax2.set_title("Speed and detector state (shaded) along the voyage"); plt.tight_layout(); plt.show()

shown = False
if raw_ok:
    big_ids = set("MMSI" + big.MMSI.astype(str))
    cand = visits[visits.vessel_identifier.isin(big_ids) & visits.terminal_arrival_utc.notna() & visits.entry_crossing_class.eq("seaward")]
    if len(cand):
        v = cand.sort_values("pre_terminal_elapsed_hours").iloc[len(cand) // 2]
        tr = trace[trace.vessel_identifier == v.vessel_identifier].sort_values("timestamp_utc")
        t0 = tr.timestamp_utc.iloc[0]
        track = pd.DataFrame({"t": (tr.timestamp_utc - t0).dt.total_seconds() / 60, "lon": tr.longitude, "lat": tr.latitude,
                              "sog": tr.speed_knots, "state": tr.state})
        ev = events[events.visit_id == v.visit_id]
        evs = pd.DataFrame({"t": (ev.estimated_timestamp_utc - t0).dt.total_seconds() / 60, "type": ev.event_type})
        plot_voyage(track, evs, f"A large cargo ship on {DAY.replace('_', '-')}")
        print(f"entry → berth: {v.pre_terminal_elapsed_hours:.2f} h;  plausible bounds {v.elapsed_lower_hours:.2f}–{v.elapsed_upper_hours:.2f} h")
        display(ev[["event_type", "earliest_plausible_timestamp_utc", "estimated_timestamp_utc", "latest_plausible_timestamp_utc", "available_time_utc"]])
        shown = True
if not shown:
    j = MAP["journeys"][0]; S = j["states"]
    track = pd.DataFrame(j["points"], columns=["t", "lon", "lat", "sog", "s"]).assign(state=lambda d: d.s.map(lambda i: S[i]))
    evs = pd.DataFrame(j["events"])
    plot_voyage(track, evs, "Example voyage (B1, January 2023): " + j["title"])
'''))
    C.append(md(r'''
Notice three things in the plot:
* The ship slows sharply after the entry line. A local **pilot** takes it through the channels at harbour speed.
* It stops at the berth for about a day.
* The time window of each event is about a minute wide, because pings arrive about a minute apart.

Those plausible bounds come from the pings, not from port records.
'''))

    # ---------------- Part 3: study design + classification ----------------
    C.append(md(r'''
## 3. The 2023 study: which visits count?

One day is not enough for a study, so the project ran the same pipeline on **38 days of 2023**. Every window was registered in writing before its data was downloaded.

| Window | Days | Role in the prediction experiment |
|---|---|---|
| pilot | 13–15 Jun | method check (not used for modelling) |
| B1 | 17–23 Jan | fit |
| B2 | 14–20 Mar | fit |
| B3 | 9–15 May | fit |
| B4 | 15–21 Aug | calibration (prediction intervals) |
| B5 | 14–20 Nov | **test, scored once** |

**Is it really a container ship?** AIS lets a ship declare "cargo" (types 70–79), but that also covers bulk carriers and car carriers. The project therefore looks up the hull number (IMO) each ship broadcasts in the U.S. Army Corps of Engineers' *Entrances & Clearances 2023* records:
* **ICST code 310** means container ship. A match gives the tier `government_supported_container`.
* A ship that only *declares* cargo, is at least 150 m long and stops at a container terminal is a `probable_container_terminal_caller`.

The table compares the two classifications for every visit that reached a terminal.
'''))
    C.append(code(r'''
tiers = pd.read_csv(DATA / "tier_membership_2023.csv")
at_term = tiers[tiers.terminal_arrival_utc.notna()]
xt = pd.crosstab(at_term.gov_tier, at_term.evidence_tier, margins=True)
display(xt)
fig, ax = plt.subplots(figsize=(9, 3.6))
(pd.crosstab(at_term.window, at_term.gov_tier).reindex(["pilot", "B1", "B2", "B3", "B4", "B5"])
   .plot.bar(stacked=True, ax=ax, color=[TRACK, "#7fb7bf", MAG, MUTED][:at_term.gov_tier.nunique()]))
ax.set_title("Visits that reached a terminal, by government-listed ship type and window"); ax.set_ylabel("visits"); ax.set_xlabel("")
ax.legend(fontsize=8, bbox_to_anchor=(1, 1)); plt.xticks(rotation=0); plt.tight_layout(); plt.show()
'''))
    C.append(md(r'''
The two rules mostly agree. The self-declared rule still lets in some bulk and Ro/Ro ships, and it misses a few government-listed container ships: some declared AIS type 0, and some are shorter than 150 m.

**From here on, "container ship" means the government-supported tier.** That is evidence of ship *type*, not a fully verified identity, and it says nothing about event times.
'''))

    # ---------------- Part 4: EDA of transit ----------------
    C.append(md(r'''
## 4. Exploratory analysis: harbour transit time

**Transit time** = berth arrival − entry-line crossing (`pre_terminal_elapsed_hours`).

A visit is *eligible* for this outcome only if:
* its entry across the line was observed;
* its berth arrival was observed;
* both event time windows are at most 30 minutes wide.

The questions for this part:
* How many visits pass those rules?
* What does the distribution look like?
* What explains it?
'''))
    C.append(code(r'''
gv = pd.read_csv(DATA / "government_container_visits.csv")
gv["eligibility"] = gv.proxy_exclusion_reason.fillna("eligible")
flow = gv.eligibility.value_counts()
el = gv[gv.eligibility == "eligible"].copy()
fig, axs = plt.subplots(1, 2, figsize=(14, 3.8))
flow.sort_values().plot.barh(ax=axs[0], color=[TRACK if i == "eligible" else MUTED for i in flow.sort_values().index])
axs[0].set_title(f"{len(gv)} container-ship visits: who is eligible?"); axs[0].set_xlabel("visits")
y = el.pre_terminal_elapsed_hours
axs[1].hist(y, bins=np.arange(0, 8.25, .25), color=TRACK); axs[1].axvline(y.median(), color=MAG, ls="--", lw=2)
axs[1].text(y.median() + .1, axs[1].get_ylim()[1] * .9, f"median {y.median():.2f} h", color=MAG)
axs[1].set_title("Transit time, eligible visits"); axs[1].set_xlabel("hours from entry line to berth")
plt.tight_layout(); plt.show()
display(y.describe(percentiles=[.1, .25, .5, .75, .9]).round(3).to_frame("transit hours").T)
'''))
    C.append(md(r'''
**The distribution is remarkably tight.** The median is about 2.28 hours, and the middle half of voyages lies between about 2.04 and 2.49 hours. Only a handful take longer than 3 hours.

Most exclusions are about *observation*, not behaviour. For example, a ship may already have been inside the harbour when the data window opened.

Next: does the terminal or the season matter, and what is the physics behind 2.3 hours?
'''))
    C.append(code(r'''
fig, axs = plt.subplots(1, 3, figsize=(16, 4.2))
order = el.groupby("terminal_id").pre_terminal_elapsed_hours.median().sort_values().index
boxes(axs[0], [el[el.terminal_id == t].pre_terminal_elapsed_hours for t in order], [TERM.get(t, t) for t in order])
axs[0].set_title("Transit by terminal"); axs[0].set_ylabel("hours"); axs[0].set_ylim(0, 4)
wins = ["pilot", "B1", "B2", "B3", "B4", "B5"]
boxes(axs[1], [el[el.window == w].pre_terminal_elapsed_hours for w in wins], ["Jun", "Jan", "Mar", "May", "Aug", "Nov"])
axs[1].set_title("Transit by season (window)"); axs[1].set_ylim(0, 4)
ok = el.track_nm.notna()
sc = axs[2].scatter(el[ok].track_nm, el[ok].pre_terminal_elapsed_hours, c=(el[ok].track_nm / el[ok].pre_terminal_elapsed_hours), cmap="viridis", s=18)
plt.colorbar(sc, ax=axs[2], label="mean speed (kn)"); axs[2].set_xlabel("distance sailed, entry line → berth (nm)"); axs[2].set_ylabel("hours")
axs[2].set_title("Distance and speed explain the time"); axs[2].set_ylim(0, 8)
plt.tight_layout(); plt.show()
spd = (el.track_nm / el.pre_terminal_elapsed_hours)
print(f"median distance {el.track_nm.median():.1f} nm  ÷  median speed {spd.median():.1f} kn  ≈  {el.track_nm.median() / spd.median():.2f} h")
'''))
    C.append(md(r'''
**Why ~2.3 hours?** Every ship sails roughly the same **17.6 nautical miles** of dredged channel at pilot-controlled speeds of about **7.7 knots**. Distance divided by speed is about 2.3 hours.
* Terminals closer to the entrance (Red Hook, Bayonne) are a bit faster.
* The season barely matters.

The few long voyages are worth inspecting one by one:
'''))
    C.append(code(r'''
tail = el[el.pre_terminal_elapsed_hours > 3][["window", "terminal_id", "pre_terminal_elapsed_hours", "n_anchorage_episodes",
                                               "anchorage_hours_inferred", "track_nm", "median_sog_kn", "max_gap_min"]]
display(tail.round(2).sort_values("pre_terminal_elapsed_hours", ascending=False))
print(f"Container visits with an in-harbour anchorage stop: {int((gv.n_anchorage_episodes > 0).sum())} of {len(gv)}")
w = el.pre_entry_stationary_outside_hours_24h.fillna(0)
print(f"Eligible visits that sat still >= 6 h just OUTSIDE the entry line in the 24 h before entering: {int((w >= 6).sum())} of {len(el)}")
'''))
    C.append(md(r'''
Only two long voyages involved an in-harbour anchorage stop. The rest were slow but continuous trips.

The interesting finding is in the last line. Some container ships waited 10–22 hours **outside** the entry line *before* entering. (Two of those visits are a known data artefact: in June one radio ID was shared by two transmitters, one of them sitting offshore.) The transit clock starts at the line, so **the waiting is invisible to this outcome by construction**. Part 8 returns to this.
'''))

    # ---------------- Part 5: modelling ----------------
    C.append(md(r'''
## 5. The prediction experiment

**Question:** at the moment a container ship crosses the entry line, can we predict its transit time better than by always guessing the typical value?

**Design**, written down before any of this data was downloaded (protocol §10):
* **Rows:** government-supported container visits that pass the eligibility rules. There are 169 rows across B1–B5.
* **Split by time, never at random:**
  * *fit* = Jan, Mar, May;
  * *calibration* = Aug, used only to size the prediction intervals;
  * *test* = 14–20 Nov, **scored once**.
* **Features:** only what is knowable when the ship crosses the line.
  * the ship's declared length;
  * local hour and weekday;
  * how many other large cargo ships arrived in the last 3/6/12/24 hours, and the minutes since the last one;
  * how many are anchored, inside the harbour, or at each terminal right now.

  The terminal itself is excluded, because it is only known after arrival.
* **Models**, from simplest to most complex:

  | | Model |
  |---|---|
  | A | the median (baseline) |
  | B | the median per ship-length band |
  | C | ridge regression |
  | D | histogram gradient boosting |
  | E | LightGBM |

  Hyperparameters are chosen only on time-ordered folds *inside* the fit period.
* **Decision rule:** a model "beats the median" only if the 95% confidence interval of (its error − the median's error) lies entirely below zero. The intervals come from resampling whole ships.
'''))
    C.append(code(r'''
mt = pd.read_parquet(DATA / "modeling_table.parquet")
FEATURES = REF["expansion_model_summary"]["features"]
print(len(FEATURES), "features:", FEATURES)
display(mt.groupby(["role", "block"]).agg(visits=("visit_id", "size"), ships=("vessel_identifier", "nunique"),
        median_transit_h=("pre_terminal_elapsed_hours", "median"), first=("prediction_time_utc", "min"), last=("prediction_time_utc", "max")))
fig, ax = plt.subplots(figsize=(14, 2.6))
for role, c in [("fit", TRACK), ("calibration", BERTH), ("test", MAG)]:
    d = mt[mt.role == role]; ax.scatter(d.prediction_time_utc, d.pre_terminal_elapsed_hours, s=14, color=c, label=role)
ax.set_title("Every modelling row on the calendar (y = transit hours)"); ax.legend(ncol=3, fontsize=8); ax.set_ylim(0, 8); plt.show()
'''))
    C.append(md(r'''
### 5.1 Feature EDA

Do any of the entry-time features move with the transit time? A quick screen uses the Spearman rank correlation, which is robust to outliers, on the **fit** rows only. The test week stays untouched.
'''))
    C.append(code(r'''
fit_rows = mt[mt.role == "fit"]
corr = fit_rows[FEATURES + ["pre_terminal_elapsed_hours"]].corr(method="spearman")["pre_terminal_elapsed_hours"].drop("pre_terminal_elapsed_hours").sort_values()
fig, axs = plt.subplots(1, 2, figsize=(15, 4.6))
corr.plot.barh(ax=axs[0], color=[MAG if v < 0 else TRACK for v in corr]); axs[0].set_title("Spearman correlation with transit time (fit rows)")
axs[0].axvline(0, color=INK, lw=.8)
axs[1].scatter(fit_rows.vessel_length_m, fit_rows.pre_terminal_elapsed_hours, s=16, color=TRACK)
axs[1].set_xlabel("declared ship length (m)"); axs[1].set_ylabel("transit hours"); axs[1].set_ylim(0, 8)
axs[1].set_title("The strongest-looking feature, up close"); plt.tight_layout(); plt.show()
'''))
    C.append(md(r'''
All the correlations are weak (|ρ| below about 0.3). With a target this tight, there is little for any model to learn. That is a warning sign *before* any model is trained.
'''))
    C.append(md(r'''
### 5.2 Train and score the five models

The next cell reruns the exact pre-registered procedure from the project's own code (`portpulse.proxy.modeling.fit_and_score`) and compares the result with the saved v1.0 results. Small differences can appear if your library versions differ from the project's pinned ones.
'''))
    C.append(code(r'''
from portpulse.proxy import modeling as pm
fit = mt[mt.role == "fit"].sort_values("prediction_time_utc").reset_index(drop=True)
cal = mt[mt.role == "calibration"].reset_index(drop=True)
test = mt[mt.role == "test"].reset_index(drop=True)
print(pm.gate(fit, cal, test))                       # the pre-registered minimum sample sizes
t0 = time.time()
RES = pm.fit_and_score(fit, cal, test, FEATURES, seed=20310101)
print(f"trained and scored in {time.time()-t0:.0f} s; chosen settings: {RES['chosen']}")
ref = pd.read_csv(DATA / "reference/metrics.csv").set_index("model")
show = RES["metrics"].set_index("model")[["n", "mae", "median_ae", "rmse", "p90_ae"]].round(3)
show["saved v1.0 MAE"] = ref["mae"].round(3)
display(show)
'''))
    C.append(md(r'''
**How to read the metrics** (all in hours, on the 33 test voyages):

| Metric | Meaning |
|---|---|
| **MAE** (mean absolute error) | Average size of a miss. This is the primary metric. |
| **median_ae** | The typical miss |
| **RMSE** | Like MAE, but punishes big misses more |
| **p90_ae** | 90% of misses are smaller than this |
'''))
    C.append(code(r'''
boot = RES["bootstrap"]
names = {"A_global_median": "A median (baseline)", "B_length_band_median": "B median by length", "C_ridge": "C ridge",
         "D_hist_gradient_boosting": "D gradient boosting", "E_lightgbm": "E LightGBM"}
mae_rows = boot[boot.quantity.str.match(r"^MAE\[[^\]]+\]$")].copy(); mae_rows["model"] = mae_rows.quantity.str[4:-1]
fig, axs = plt.subplots(1, 2, figsize=(15, 4))
for i, r in enumerate(mae_rows.itertuples()):
    c = MAG if r.model == "A_global_median" else INK
    axs[0].plot([r.ci_low, r.ci_high], [i, i], color=c, lw=3); axs[0].scatter(r.estimate, i, color=c, s=60, zorder=3)
axs[0].set_yticks(range(len(mae_rows))); axs[0].set_yticklabels([names[m] for m in mae_rows.model]); axs[0].invert_yaxis()
axs[0].axvline(mae_rows.set_index("model").loc["A_global_median", "estimate"], color=MAG, lw=1, ls="--")
axs[0].set_xlabel("test MAE (hours) with 95% vessel-bootstrap CI"); axs[0].set_title("Lower is better")
dec = pd.DataFrame.from_dict(pm.decision(boot), orient="index"); dec["lo"] = dec.ci.map(lambda c: c[0]); dec["hi"] = dec.ci.map(lambda c: c[1])
for i, (m, r) in enumerate(dec.iterrows()):
    axs[1].plot([r.lo, r.hi], [i, i], color=TRACK if r.hi < 0 else (MAG if r.lo > 0 else MUTED), lw=3)
    axs[1].scatter(r.mae_model_minus_A, i, color=INK, zorder=3)
axs[1].axvline(0, color=INK); axs[1].set_yticks(range(len(dec))); axs[1].set_yticklabels([names[m] for m in dec.index]); axs[1].invert_yaxis()
axs[1].set_xlabel("MAE(model) − MAE(median), hours  (left of 0 = better)"); axs[1].set_title("Decision rule: the whole interval must be < 0")
plt.tight_layout(); plt.show()
display(dec[["mae_model_minus_A", "lo", "hi", "beats_median_baseline"]].rename(index=names).round(3))
'''))
    C.append(md(r'''
**Result: no model beats the median.**
* Ridge and LightGBM are not better.
* Gradient boosting is clearly worse; its whole interval lies above zero.
* The baseline misses by about **15 minutes** on average.

This is a *negative* result, and a useful one: harbour transit is so regular that the typical value is the best available forecast from these inputs.

Next, the predictions themselves and the prediction intervals.
'''))
    C.append(code(r'''
P = RES["predictions"]; tp = P[P.split == "test"]
fig, axs = plt.subplots(1, 2, figsize=(14, 4.6))
for ax, m in zip(axs, ["A_global_median", "E_lightgbm"]):
    d = tp[tp.model == m]; ax.scatter(d.pre_terminal_elapsed_hours, d.prediction_hours, color=MAG if m.startswith("A") else TRACK, s=28)
    ax.plot([1, 3.2], [1, 3.2], color=INK, lw=1, ls="--"); ax.set_xlim(1, 3.2); ax.set_ylim(1, 3.2)
    ax.set_xlabel("observed transit (h)"); ax.set_ylabel("predicted (h)"); ax.set_title(f"{names[m]} on the test week (MAE {abs(d.pre_terminal_elapsed_hours - d.prediction_hours).mean():.3f} h)")
plt.tight_layout(); plt.show()
display(RES["coverage"].round(3))
'''))
    C.append(md(r'''
**Prediction intervals.** Split-conformal 90% intervals are calibrated on August and checked on November:

| Column | Meaning |
|---|---|
| `empirical_coverage` | How often the true time fell inside the interval. The target is 90%. |
| `median_width_hours` | How wide the interval is |

Coverage came out a little above 90%, because August had more long voyages than November. The intervals are honest but conservative.
'''))
    C.append(code(r'''
from portpulse.modeling import models as M
E = M.lightgbm(FEATURES, [], 20310101, **(RES["chosen"]["lightgbm_params"] if isinstance(RES["chosen"]["lightgbm_params"], dict) else {}))
E.fit(fit, fit.pre_terminal_elapsed_hours)
imp = pd.Series(E.regressor_.named_steps["model"].booster_.feature_importance("gain"), index=FEATURES).sort_values()
ax = imp.tail(10).plot.barh(figsize=(8, 4), color=TRACK); ax.set_title("LightGBM: what it leaned on (gain, top 10)"); plt.show()
'''))
    C.append(md(r'''
LightGBM leans on the clock (hour of day) and on recent traffic. On the test week, though, those patterns did not generalise better than the median. Feature importance shows what a model *used*, not that the feature *works*.
'''))

    # ---------------- Part 6: leakage ----------------
    C.append(md(r'''
## 6. The leakage audit: did the features peek at the future?

A model can look good, or bad, for the wrong reason if a feature contains information that was not yet available at prediction time. To rule this out, the project ran a full audit:
1. For every one of the 169 rows, it deleted every AIS ping after the prediction moment.
2. It re-ran the detector on the pings that remained, and recomputed ship attributes from the pings up to that moment.
3. It rebuilt every feature and compared the rebuilt features with the stored ones.

The full rebuild takes about an hour, so its saved comparison is loaded here.
'''))
    C.append(code(r'''
lk = pd.read_csv(DATA / "leakage_feature_comparison.csv")
print(f"values compared: {len(lk):,}   values that differ: {int(lk.differs.sum())}   rows affected: {lk[lk.differs].visit_id.nunique()}")
display(lk.groupby("feature").differs.agg(["sum", "size"]).rename(columns={"sum": "differing", "size": "rows"}).T)
'''))
    C.append(md(r'''
**0 of 2,873 values differ**, so the features use only information that was available at prediction time. The negative result in Part 5 is genuine and not an artefact.
'''))

    # ---------------- Part 7: dwell ----------------
    C.append(md(r'''
## 7. Time at the berth (dwell), with censoring handled properly

**Dwell** = berth departure − berth arrival: how long the ship sits at the quay. It is the closest public stand-in for how long the terminal works on a ship. AIS cannot see the cranes, though, so this is *time alongside*, not *work done*.

The evaluation period here is a new, continuous stretch, **27 Nov–24 Dec 2023**, registered before download. Every scored arrival has at least 120 hours of data after it, so no stay is cut off. Dwell is capped at 120 hours, as the Bureau of Transportation Statistics does.
'''))
    C.append(code(r'''
ev = pd.read_parquet(DATA / "evaluation_stays.parquet")
fig, axs = plt.subplots(1, 2, figsize=(15, 4.2))
axs[0].hist(ev.dwell_capped_h, bins=np.arange(0, 125, 5), color=BERTH); axs[0].axvline(ev.dwell_capped_h.median(), color=MAG, ls="--", lw=2)
axs[0].set_title(f"Dwell of {len(ev)} stays (all complete), late Nov–Dec 2023"); axs[0].set_xlabel("hours at the berth")
order = ev.groupby("terminal_id").dwell_capped_h.median().sort_values().index
boxes(axs[1], [ev[ev.terminal_id == t].dwell_capped_h for t in order], [f"{TERM[t]}\n(n={int((ev.terminal_id == t).sum())})" for t in order])
axs[1].set_title("Dwell by terminal"); axs[1].set_ylabel("hours")
plt.tight_layout(); plt.show()
display(ev.dwell_capped_h.describe(percentiles=[.25, .5, .75, .9]).round(1).to_frame("dwell hours").T)
print(f"spread relative to the median (IQR / median): dwell {(ev.dwell_capped_h.quantile(.75) - ev.dwell_capped_h.quantile(.25)) / ev.dwell_capped_h.median():.2f} "
      f"vs transit {(y.quantile(.75) - y.quantile(.25)) / y.median():.2f}")
'''))
    C.append(md(r'''
Dwell is about a day, but it varies far more than transit: roughly 4× more relative to its typical value. It also depends on the terminal. **That variation is what makes dwell the more informative outcome.**

### 7.1 The cut-off problem (censoring) and Kaplan–Meier

Data always ends somewhere. A ship that arrives shortly before the end may still be at the berth when the data stops, so its full stay is unknown. Such a stay is **censored**.

If we average only the stays that finished, we drop the long ones and the answer comes out too short. The **Kaplan–Meier** estimator instead counts a censored stay as "at least this long".

The next cell demonstrates this with the real December stays by *pretending* the data ended at midnight on 5 December. We then compare three numbers:
* the naive median;
* the Kaplan–Meier median;
* the true median, which we know because the real data continues.
'''))
    C.append(code(r'''
def kaplan_meier(times, events):
    order = np.argsort(times); t, e = np.asarray(times)[order], np.asarray(events, bool)[order]
    xs, ss, s, n = [0], [1.0], 1.0, len(t)
    for u in np.unique(t):
        d = ((t == u) & e).sum()
        if d: s *= 1 - d / (t >= u).sum(); xs.append(u); ss.append(s)
    return np.array(xs), np.array(ss)
def km_median(xs, ss):
    i = np.argmax(ss <= .5); return xs[i] if ss[i] <= .5 else np.nan

arr_h = (ev.terminal_arrival_utc - pd.Timestamp("2023-11-29", tz="UTC")).dt.total_seconds() / 3600
CUT = 6 * 24                                   # pretend the data ended at 00:00 on 5 Dec (6 days after 29 Nov)
seen = arr_h < CUT; done = seen & (arr_h + ev.dwell_capped_h <= CUT)
obs_t = np.minimum(ev.dwell_capped_h[seen], CUT - arr_h[seen]); obs_e = done[seen]
xs, ss = kaplan_meier(obs_t, obs_e)
naive, kmm, truth = ev.dwell_capped_h[done].median(), km_median(xs, ss), ev.dwell_capped_h[seen].median()
fig, ax = plt.subplots(figsize=(9, 4))
ax.step(xs, ss, where="post", color=BERTH, lw=2, label=f"Kaplan–Meier (median {kmm:.1f} h)")
tx, ts = kaplan_meier(ev.dwell_capped_h[seen], np.ones(seen.sum(), bool)); ax.step(tx, ts, where="post", color=INK, lw=1, ls="--", label=f"truth, known later (median {truth:.1f} h)")
nx, ns = kaplan_meier(ev.dwell_capped_h[done], np.ones(done.sum(), bool)); ax.step(nx, ns, where="post", color=MAG, lw=1.5, label=f"naive: finished stays only (median {naive:.1f} h)")
ax.axhline(.5, color=MUTED, lw=.8); ax.set_xlim(0, 100); ax.set_xlabel("hours at the berth"); ax.set_ylabel("share of ships still at the berth")
ax.set_title(f"If the data had ended on 5 Dec: {int((seen & ~done).sum())} of {int(seen.sum())} stays cut off"); ax.legend(); plt.show()
print(f"naive median {naive:.1f} h  |  Kaplan–Meier median {kmm:.1f} h  |  true median {truth:.1f} h")
'''))
    C.append(code(r'''
km = pd.DataFrame(REF["dwell_summary"]["kaplan_meier"]).T[["eligible_arrivals", "complete", "censored", "naive_complete_median_h", "km_median_h"]].astype(float)
fig, ax = plt.subplots(figsize=(10, 3.8))
for i, (w, r) in enumerate(km.iterrows()):
    ax.plot([r.naive_complete_median_h, r.km_median_h], [i, i], color=MUTED); ax.scatter(r.naive_complete_median_h, i, facecolor="white", edgecolor=BERTH, s=60, zorder=3)
    ax.scatter(r.km_median_h, i, color=BERTH, s=60, zorder=3); ax.text(max(r.naive_complete_median_h, r.km_median_h) + .5, i, f"{int(r.censored)} cut off", va="center", fontsize=8)
ax.set_yticks(range(len(km))); ax.set_yticklabels(km.index); ax.invert_yaxis(); ax.set_xlabel("median dwell (h): open = naive, filled = Kaplan–Meier")
ax.set_title("All seven windows: censoring biases the naive median low in the 7-day blocks"); plt.show()
'''))
    C.append(md(r'''
### 7.2 Why there is no dwell prediction model

A dwell-prediction experiment was planned and registered in advance. It came with a rule: at least **80 complete training stays**. The 7-day training blocks provided only **67**, so as agreed **no dwell model was trained or scored**. Running it anyway would have produced a precise-looking but unreliable number.

Doing it properly needs several weeks of continuous AIS for training and a further unused test period. That is listed as follow-on research.
'''))
    C.append(code(r'''
g = REF["dwell_summary"]["gate"]
print(json.dumps(g["counts"], indent=1), "\nthresholds:", g["thresholds"], "\ngate open:", g["open"], "| reasons:", g["reasons"])
'''))

    # ---------------- Part 8: anchorage ----------------
    C.append(md(r'''
## 8. Waiting: anchorages and offshore stops

When a berth is not free, ships wait, usually at an **anchorage**. The plots below show:
* how many vessels sat in the harbour's federal anchorages each hour, by type;
* how often container ships stopped *offshore* before entering.
'''))
    C.append(code(r'''
occ = pd.read_csv(DATA / "hourly_occupancy.csv", parse_dates=[0], index_col=0)
SER = {"anchorage__government_container": ("container ships", MAG), "anchorage__tanker": ("tankers", BERTH),
       "anchorage__other_cargo_150m": ("other large cargo", TRACK), "anchorage__other_or_unknown": ("tugs, barges, other", MUTED)}
lab = {"B1": "Jan", "B2": "Mar", "B3": "May", "B4": "Aug", "E1": "late Nov", "E2": "early Dec", "E3": "mid Dec"}
fig, axs = plt.subplots(2, 4, figsize=(18, 6.5), sharey=True); axs = axs.ravel()
for ax, (w, d) in zip(axs, occ.groupby("window")):
    for k, (n, c) in SER.items():
        ax.plot(d.index, d[k], color=c, lw=2 if "government" in k else 1, label=n)
    ax.set_title(f"{w} · {lab.get(w, '')}"); ax.tick_params(axis="x", labelrotation=45, labelsize=7)
axs[0].legend(fontsize=7); axs[-1].axis("off"); fig.suptitle("Vessels in harbour anchorages, hour by hour", fontweight="bold"); plt.tight_layout(); plt.show()
summary = occ.groupby("window")[[*SER]].mean().rename(columns={k: v[0] for k, v in SER.items()}).round(2)
summary["hours with ≥1 container ship anchored (%)"] = (occ.groupby("window")["anchorage__government_container"].apply(lambda s: (s >= 1).mean() * 100)).round(1)
display(summary)
'''))
    C.append(code(r'''
off = pd.read_csv(DATA / "offshore_waiting.csv")
off["waited_6h"] = off.pre_entry_stationary_outside_hours_24h >= 6
s = off.groupby("window").agg(entries=("visit_id", "size"), waited=("waited_6h", "sum")); s["share_%"] = (s.waited / s.entries * 100).round(1)
ax = s["share_%"].plot.bar(figsize=(9, 3.4), color=[MAG if w.startswith("E") else TRACK for w in s.index], rot=0)
ax.set_ylabel("% of container entries"); ax.set_title("Container ships that sat ≥ 6 h just outside the entry line before entering (exploratory)"); plt.show()
display(s.T)
'''))
    C.append(md(r'''
**Where the waiting is:**
* Inside the harbour, anchorages are dominated by tugs, barges and tankers. Container ships are rarely there; they appear mostly in December.
* About **5% of container ships (Jan–Aug) and 9% (late Nov–Dec) waited offshore** for six hours or more before crossing the entry line. That is exactly where the 2.3-hour transit clock cannot see them.

This offshore analysis was done *after* the planned analyses, so it is labelled exploratory: it is a lead for future work, not a confirmed finding.
'''))

    # ---------------- Part 9: predictions ----------------
    C.append(md(r'''
## 9. Predictions with the models we built

Under the pre-registered rule, the predictor to use for harbour transit is the **median (model A)**. No learned model improved on it. For comparison, LightGBM (model E) is shown alongside, and both get 90% intervals calibrated on August.

### 9.1 The test week, voyage by voyage
'''))
    C.append(code(r'''
from portpulse.evaluation.metrics import conformal_intervals
pc = P[P.split == "calibration"]
out = test[["visit_id", "vessel_identifier", "prediction_time_utc", "terminal_id", "pre_terminal_elapsed_hours"]].copy()
for m, tag in [("A_global_median", "median"), ("E_lightgbm", "lgbm")]:
    c, t = pc[pc.model == m], tp[tp.model == m].set_index("visit_id").loc[out.visit_id]
    lo, hi, _ = conformal_intervals(c.pre_terminal_elapsed_hours, c.prediction_hours, t.prediction_hours, .10, "log")
    out[f"{tag}_pred_h"], out[f"{tag}_lo_h"], out[f"{tag}_hi_h"] = t.prediction_hours.to_numpy(), lo, hi
out["median_abs_err_min"] = (out.pre_terminal_elapsed_hours - out.median_pred_h).abs() * 60
out["inside_median_90%"] = out.pre_terminal_elapsed_hours.between(out.median_lo_h, out.median_hi_h)
display(out.sort_values("prediction_time_utc").round(2).head(12))
fig, ax = plt.subplots(figsize=(14, 4))
o = out.sort_values("prediction_time_utc").reset_index(drop=True)
ax.fill_between(o.index, o.median_lo_h, o.median_hi_h, color=MAG, alpha=.12, label="90% interval (median model)")
ax.plot(o.index, o.median_pred_h, color=MAG, lw=2, label="median prediction"); ax.plot(o.index, o.lgbm_pred_h, color=TRACK, lw=1.2, label="LightGBM prediction")
ax.scatter(o.index, o.pre_terminal_elapsed_hours, color=INK, s=22, zorder=3, label="observed (AIS-inferred)")
ax.set_xlabel("test voyages in time order (14–20 Nov 2023)"); ax.set_ylabel("transit hours"); ax.legend(ncol=4, fontsize=8); ax.set_ylim(0, 4.5)
ax.set_title(f"Test week: median model off by {o.median_abs_err_min.mean():.0f} min on average; {o['inside_median_90%'].mean():.0%} inside its 90% interval"); plt.show()
'''))
    C.append(md(r'''
### 9.2 Predict a new arrival

Change the inputs and run the cell. In Colab the comments turn into a small form with sliders. Any feature not exposed here is set to its typical value from the training period. The output gives:
* the **recommended** median forecast;
* the LightGBM forecast, for comparison;
* a 90% interval for each.

*Reminder:* these are forecasts of AIS-inferred transit time from the entry line to the berth. They are not berth-waiting predictions.
'''))
    C.append(code(r'''
ship_length_m = 300          #@param {type:"slider", min:150, max:400, step:10}
local_hour = 14              #@param {type:"slider", min:0, max:23, step:1}
weekday = "Tue"              #@param ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
cargo_arrivals_last_6h = 2   #@param {type:"slider", min:0, max:10, step:1}
ships_in_harbour_now = 10    #@param {type:"slider", min:0, max:25, step:1}
ships_at_anchor_now = 1      #@param {type:"slider", min:0, max:6, step:1}

def predict_transit(**over):
    row = fit[FEATURES].median(numeric_only=True).to_frame().T              # typical values for everything else
    row["vessel_length_m"] = over["length"]
    row["arrival_hour_sin"], row["arrival_hour_cos"] = np.sin(2 * np.pi * over["hour"] / 24), np.cos(2 * np.pi * over["hour"] / 24)
    row["day_of_week"] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].index(over["weekday"])
    row["cargo150_arrivals_last_6h"] = over["arr6"]
    row["in_harbor_not_at_berth_count"], row["current_anchorage_vessel_count"] = over["harbour"], over["anchor"]
    row["length_band"] = pd.cut(row["vessel_length_m"], pm.LENGTH_BANDS, labels=pm.LENGTH_LABELS, right=False).astype(str)
    A = M.GlobalMedian().fit(fit, fit.pre_terminal_elapsed_hours)       # model A, fitted on the fit period as in the study
    res = {}
    for name, mdl, key in [("median (recommended)", A, "A_global_median"), ("LightGBM (comparison)", E, "E_lightgbm")]:
        p = float(np.clip(mdl.predict(row), 0, None)[0])
        c = pc[pc.model == key]; lo, hi, _ = conformal_intervals(c.pre_terminal_elapsed_hours, c.prediction_hours, [p], .10, "log")
        res[name] = {"predicted_hours": round(p, 2), "predicted": f"{int(p)} h {round(p % 1 * 60):02d} min", "90% interval (h)": f"{lo[0]:.2f} – {hi[0]:.2f}"}
    return pd.DataFrame(res).T

display(predict_transit(length=ship_length_m, hour=local_hour, weekday=weekday, arr6=cargo_arrivals_last_6h,
                        harbour=ships_in_harbour_now, anchor=ships_at_anchor_now))
'''))
    C.append(md(r'''
Try moving the sliders. LightGBM's answer drifts by a few minutes, while the median stays at about 2 h 17 min. On real held-out data that drift did not make the forecasts any better (Part 5).

**Why is there no dwell predictor here?** The pre-registered sample-size rule for the dwell experiment was not met (67 of 80 complete training stays), so no dwell model exists to make predictions with. See Part 7.2.
'''))

    # ---------------- Part 10: conclusions ----------------
    C.append(md(r'''
## 10. What it all means

| Outcome | Finding |
|---|---|
| **A. Reconstructing movements** | Free AIS pings can be turned into timed events (entry, anchorage, berth arrival, departure), each with a time window about a minute wide. Two independent detection methods agree on 195 of 200 first berth arrivals within 30 minutes. That shows consistency, not accuracy. |
| **B. Predicting transit** | Entry line → berth is a steady ~2.3-hour pilot-controlled trip. On a pre-registered test week, no model beat the median (MAE ≈ 0.25 h), and a leakage audit found 0 of 2,873 feature values changed. |
| **C. Dwell and waiting** | Time at the berth is about a day, varies widely by terminal, and must be analysed with censoring in mind. Waiting shows up offshore before entry and occasionally at harbour anchorages, not in the transit time. |

### Five kinds of evidence, kept separate

| Level | Status |
|---|---|
| 1. Fully evidence-verified vessel (two independent sources plus a named reviewer) | **0 vessels** |
| 2. Government-supported container type (USACE E&C, ICST 310) | 2023 only |
| 3. Probable container-terminal caller (self-declared AIS) | used as a cross-check |
| 4. AIS-reconstructed event (time window from the pings) | every event here |
| 5. Independently corroborated event (berth log, pilot record, VTS) | **0 records** |

### Limitations
* No reconstructed time has been checked against port records, so **no accuracy figure is claimed**.
* The study covers windows of 2023, not continuous years. The data box ends a few miles offshore.
* The project also contains a SimPy queue simulation. It is exploratory, runs on invented assumptions, and **does not demonstrate real operational improvements**.
* Nothing here identifies congestion or its causes.

### Possible follow-on research (not required for v1.0)
1. Obtain berth logs, pilot or VTS records for a sample of events, and measure event-time accuracy.
2. Predict dwell using several weeks of continuous AIS and a new, unused test period.
3. Define a pre-registered "approach-area" waiting outcome that starts offshore.

*Sources: NOAA/BOEM MarineCadastre AIS (public); USACE Vessel Entrances & Clearances 2023; NOAA Electronic Navigational Charts; 33 CFR 80.165 and 110.155; BTS Port Performance data. Project: PortPulse NYC v1.0.*
'''))
    return C


def main() -> None:
    b64 = base64.b64encode(bundle()).decode()
    nb = nbf.v4.new_notebook()
    nb.metadata = {"colab": {"provenance": [], "toc_visible": True, "name": "PortPulse_NYC_end_to_end.ipynb"},
                   "kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}}
    nb.cells = cells(b64)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    nbf.write(nb, OUT)
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB; bundle {len(b64) / 1e6:.2f} MB base64)")


if __name__ == "__main__":
    main()
