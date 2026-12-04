# Geofences

| Field | Meaning |
|---|---|
| `name` | Boundary name |
| `zone_type` | `harbor`, `anchorage`, `terminal_approach`, `terminal_berth`, `exclusion` |
| `terminal_id` | Terminal a zone belongs to (approach/berth zones) |
| `purpose` | What the zone is used for in event detection |
| `source` | Where the geometry came from |
| `crs` | Always `EPSG:4326` for interchange; distances are computed geodesically |
| `version` | Geofence-set version; stamped on every detected event |
| `review_status` | `provisional_unreviewed` or `reviewed` |
| `created` / `modified` | ISO dates |

## `v0.1.0-provisional` — NOT REVIEWED (synthetic demo only; preserved unchanged)

Every polygon in `versions/v0.1.0-provisional.geojson` is a **hand-drawn approximation**
(rectangles plus a coarse harbour outline) written by `scripts/build_provisional_geofences.py`.
They are adequate for the synthetic demo, whose vessel tracks were generated to fit them.
They are **not** adequate for real AIS: terminal rectangles include land and neighbouring
berths, the three Newark–Elizabeth terminals are merged into one zone, and anchorage
rectangles do not follow the regulated anchorage limits.

The pipeline logs a warning whenever it runs in real mode with unreviewed geofences, and
the research report must state the review status.

## `v0.2.0-cfr` — regulatory references, NOT YET REVIEWED (used by `configs/research.yaml`)

Built by `scripts/build_cfr_geofences.py`; check figure `v0.2.0-cfr_check.png`.

| Element | Source | Status |
|---|---|---|
| Harbour-entry boundary (seaward edge of `harbor_area`) | 33 CFR 80.165 COLREGS demarcation line, East Rockaway Inlet Breakwater Light → Sandy Hook Light (80 FR 44280, 2015). Two copies compared (Cornell LII, govinfo 2024 CFR) | Authoritative coordinates; review pending |
| Other edges of `harbor_area` | Closures over land and across the Hudson, East River and Raritan at chosen cut-offs | Provisional: vessels arriving down the Hudson or East River would register an "entry" there |
| 14 anchorage grounds 20-A … 25 | 33 CFR 110.155 (d)(1)–(d)(15), (e)(1); coordinates stored verbatim in each feature's `cfr_text`; Cornell LII and customsmobile.com copies agreed exactly (accessed 2026-11-12) | `transcribed_two_sources_agree_unreviewed`. Only 20-F states a datum (NAD 83) |
| Anchorage 20-B | As above | `source_coordinate_suspect`: vertex 2 (74°01′02.0″ W) is ~1.5 km east of the others in both copies. Stored as `exclusion`, not used for detection, until checked against the current eCFR text |
| Terminal approach and berth zones | Carried over from v0.1.0 | `provisional_unreviewed`. No authoritative terminal polygons obtained |

Known issue: `approach_bayonne` covers 90–100 % of anchorages 20-F and 20-G and part of 20-E.
Berth zones overlap no anchorage, and anchorage labelling still applies inside approach zones,
so detection is unaffected, but terminal zones must be redrawn before real results are used.

eCFR (ecfr.gov) refuses automated retrieval, so it was not compared; a reviewer must compare
each `cfr_text` against the current eCFR section and record the result.

## `v0.3.0-usace` — terminal zones from USACE dock records, NOT YET REVIEWED (used by `configs/research.yaml`)

Built by `scripts/build_usace_terminal_geofences.py`; check figure `v0.3.0-usace_check.png`.

| Element | Source | Status |
|---|---|---|
| Harbour polygon, entry line | Unchanged from v0.2.0-cfr; the entry line is now declared (`entry_edge_indices: [0]`) | As v0.2.0 |
| Anchorages | Unchanged from v0.2.0-cfr (33 CFR 110.155; 20-B still excluded) | As v0.2.0 |
| 13 terminal berth zones, 13 approach zones | USACE Navigation Data Center dock records (USACE/BTS NTAD *Navigation Facilities*, public domain), PORT = 398, PURPOSE stating containerized cargo. Retrieved 2026-11-12 twice (attributes as JSON, geometry as GeoJSON); IDs and coordinates agreed | `derived_from_authoritative_points_unreviewed` |
| Terminals covered | newark_elizabeth (9 docks), bayonne (Global Terminal wharf, Jersey City), howland_hook, **red_hook** (new) | |

**Construction rule** (fixed in code before any comparison with AIS; no trajectory is read):
- berth zone = geodesic disc around the USACE dock point, radius max(250 m, half the documented total berthing length);
- approach zone = the same disc + 1 km, clipped to the harbour polygon;
- the one PORT 398 record whose PURPOSE is ship repair (0QFR) is excluded.

**Known limitations.**
- USACE operator and service-date fields are outdated (mostly `01-JAN-1990`).
- A dock point is a facility location, not a quay line.
- Berth zones overlap no anchorage. The Red Hook approach zone overlaps the excluded Anchorage 20-B.

**Validation result on the reserved pilot window** (2024-06-11..13; `reports/research/pilot_r2/`).
v0.3.0 detects 22 terminal arrivals for the 40 unverified candidate visits, against 27 with the v0.2.0 boxes.
- Gained: one arrival at Red Hook.
- Lost: six arrivals.
  - Four were stationary 300–600 m from a USACE container dock point, outside their discs; a fifth (MUKADDES KALKAVAN) was 602 m away.
  - One stopped 1.4 km from any container dock, probably at a different, non-container facility.
- ZIM OPAL, missed by v0.2.0, is still missed: 511 m from dock 0Y5T, whose disc radius is 480 m.

A point-and-disc rule does not capture kilometre-long quays. The discs were **not** enlarged after
this comparison, because that would tune on the validation sample. The fix is quay geometry from
NOAA ENC (S-57 `BERTHS` / shoreline construction), evaluated on a fresh, non-reserved window.

**Correction (2026-11-12).** The machine download of the USACE records shows that record 0QFR's
full PURPOSE includes "receipt of roll-off containerized cargo", so the fixed rule should have
included it. The web-fetch transcription had truncated the text, and v0.3.0 excluded it. v0.3.0
is preserved as released; v0.4.0 corrects this.

## `v0.4.0-enc` — USACE container records matched to NOAA ENC charted berths, NOT YET REVIEWED (current research version)

Built by `scripts/build_enc_terminal_geofences.py` from the machine-downloaded USACE records and
eight NOAA ENC harbour cells (US5NYCCD…DG). Construction log: `v0.4.0-enc_construction_log.csv`;
check figure: `v0.4.0-enc_check.png`. The rule is fixed in the script; no AIS is read.

1. Container facility = USACE record whose **full** PURPOSE says "containerized": 14 records, including 0QFR.
2. Berth/pier identifiers are parsed from the USACE name and matched to ENC `BERTHS` points with the
   same name within 3 km. All 36 Newark–Elizabeth berth numbers named in USACE container records
   matched a charted berth, as did Red Hook Pier 9A.
3. Berth zone = 250 m buffer of the matched charted berths. 250 m is v0.3.0's existing minimum
   radius, so no new parameter is added.
4. No match (Global Terminal, Howland Hook, Port Newark berths 4/6, Red Hook berths 1–2, 0QFR):
   250 m buffer of the ENC quay/wharf/pier lines inside the record's v0.3.0 disc.
5. Approach = berth zone + 1 km, clipped to the harbour.

No berth zone overlaps an anchorage or another terminal's zone. Rebuilding from the recorded raw
inputs reproduces the file byte for byte (tested).

**Evaluation on a fresh, non-reserved window** (2024-06-25..27; `reports/research/pilot_r3_eval/`).
This is a diagnostic only, with no labels. Figures are for 42 unverified large cargo-type vessels:

| Version | Terminal arrivals | Sustained stops in a berth zone | Stops ≤ 1.5 km from a container dock but uncovered |
|---|---|---|---|
| v0.2.0 (provisional boxes) | 28 | 29 | 5 |
| v0.3.0 (USACE discs) | 20 | 21 | 13 |
| v0.4.0 (USACE + ENC) | 23 | 26 | 8 |

Of v0.4.0's 8 uncovered stops:
- 4 are at other facilities: the east Port Newark berths around 22–36, and 1.4 km from Global Terminal.
- 2 are at the Bayonne waterfront. v0.2.0's boxes wrongly counted them as terminal stops; they are
  about 1.2–1.4 km from the only container dock there.
- 2 are at charted berths 72–76. USACE describes those berths only as "mooring vessels"; the record
  dates from about 1990 and may be out of date. This is unresolved.

On the reserved window (reporting only) v0.4.0 detects ZIM OPAL's berth stay at charted berth 78,
which v0.2.0 and v0.3.0 missed. That location was known before v0.4.0 was written, so the
reserved-window result is not a blind test; the fresh window is.

## Before a real-data study

1. ~~Replace anchorage rectangles with polygons from 33 CFR 110.155~~ — done in v0.2.0-cfr;
   compare against the current eCFR text and NOAA charts, and resolve Anchorage 20-B.
2. Draw berth zones per terminal operator from NOAA ENC shoreline/berth features and
   Port Authority of NY & NJ facility maps; split Newark–Elizabeth by terminal.
3. Decide and justify the harbour-entry line. v0.2.0-cfr uses the COLREGS demarcation line
   (33 CFR 80.165), which is documented but is a navigation-rules boundary, not a port-operations
   one; alternatives are the Ambrose pilot area and the Verrazzano-Narrows Bridge. The choice changes
   the target, because offshore waiting happens seaward of all three.
4. Have a second person review each polygon over a chart, record the reviewer and date,
   set `review_status: reviewed`, and save as a new file under `versions/` (never edit a
   released version in place).
