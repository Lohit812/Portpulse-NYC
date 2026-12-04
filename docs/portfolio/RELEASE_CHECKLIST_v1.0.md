# PortPulse NYC v1.0 release checklist

Release date: 2026-11-13. All items were checked on the release commit. Results are recorded in §3.

## 1. Scope (v1.0)

- [x] Outcome A: AIS reconstruction of container-vessel movements, with evidence tiers kept separate.
- [x] Outcome B: chronological prediction of pre-terminal elapsed time. Pre-registered; the negative result is
      reported; a leakage audit was done.
- [x] Outcome C: descriptive terminal dwell and anchorage activity, with censoring handled (Kaplan–Meier and IPCW).
      Dwell prediction was not performed because its gate stayed closed.
- [x] The SimPy simulation is labelled exploratory everywhere; no operational improvement is claimed.
- [x] Not in v1.0 (optional follow-on research): independent operational validation, and dwell-prediction
      experiments on new long windows.

## 2. Release checks

| Check | How | Result |
|---|---|---|
| Full local test suite | `uv run pytest` | see §3 |
| Lint | `uv run ruff check src scripts tests app` | see §3 |
| Synthetic demo runs and is unchanged | `uv run portpulse run all`, then `git status reports/tables reports/figures reports/generated_results.md` | see §3 |
| Dashboard pages render (all 9 scripts) | `tests/integration/test_dashboard_smoke.py` (Streamlit AppTest) | see §3 |
| Dashboard server launches | `uv run streamlit run app/Home.py --server.headless true` returns HTTP 200 on `/`, `/_stcore/health` and `/Empirical_findings` | see §3 |
| Empirical report pages present | Every report linked from README and the portfolio exists (link checker) | see §3 |
| No broken links or anchors, no missing referenced artifacts | `uv run python scripts/check_links.py` (also run as a test) | see §3 |
| Synthetic figures labelled | Every `reports/figures/*.png` carries "SYNTHETIC DEMO DATA — not real observations" (`reporting.figures._save`) | see §3 |
| Real-AIS dashboard pages labelled | Pages 7–8 show the "NOT THE SYNTHETIC DEMO … AIS-inferred" banner (tested) | see §3 |
| No misleading accuracy or improvement claims | Text search of README, docs and reports for accuracy/improvement wording; every hit is a negation or is labelled synthetic | see §3 |
| Frozen results preserved | §10 model outputs, 2023 pilot, 2024 proxy track and synthetic outputs unchanged by this release | see §3 |
| Dwell-feature availability (v1.0 fix) | Anchorage and elapsed features use only events available by t0; regression tests; saved §11 feature values recomputed with the fix are identical | see §3 |

## 3. Results on the release commit

| Check | Result |
|---|---|
| Full local test suite | **425 passed, 0 failed, 0 skipped, 0 errors** |
| Lint (`ruff`) | **All checks passed** |
| Synthetic demo | `portpulse run all` exits 0. `reports/tables`, `reports/figures`, `generated_results.md` and `research_report.md` are byte-identical (0 changed files). |
| Dashboard pages | All 9 page scripts render without exception (AppTest). Pages 1–6 carry the SYNTHETIC banner in demo mode; pages 7–8 carry the real-AIS "AIS-inferred" banner. The findings page shows 2.28 h, the negative transit result and the closed dwell gate (test). |
| Dashboard server | Headless launch: HTTP 200 on `/`, `/_stcore/health` (`ok`) and `/Empirical_findings` |
| Links and artifacts | 41 Markdown files; 0 broken links, 0 missing anchors, 0 missing referenced paths |
| Synthetic figures | All 5 PNGs in `reports/figures` are stamped "SYNTHETIC DEMO DATA — not real observations" |
| Accuracy and improvement wording | Every hit is a negation, a requirement for future records, or labelled synthetic. No claim of real event accuracy or congestion reduction. |
| Frozen results | 0 changed files under the §10 model outputs, B1–B5, 2023 pilot, 2024 proxy track and §11 dwell outputs |
| Dwell-feature fix | Recomputed anchorage and elapsed features equal the saved §11 values for all 177 stays (0 differences). 2 new regression tests. |

**Defects fixed during QA:**
* Pages 7–8 showed the generic synthetic-demo banner in demo mode, although they display real-AIS reports. They now
  use a dedicated banner, and the smoke test checks it.
* One lint finding in the new page.

## 4. Declaration

**PortPulse NYC v1.0 is complete.** All release checks above pass.

v1.0 does not claim independently validated real-world event timestamps, fully verified vessel identities, a
congestion finding, or any real operational improvement from the simulation.

Independent operational validation and further dwell-prediction experiments are optional follow-on research. They are
not v1.0 requirements; see [limitations_and_future_research.md](limitations_and_future_research.md).
