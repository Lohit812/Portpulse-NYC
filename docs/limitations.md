# Limitations statement

**Status of this repository: a working synthetic demonstration. The empirical study has not
been carried out.** No real AIS, registry, weather or port data have been collected.

1. **Synthetic results are not findings.** Every number in `reports/` comes from generated
   data. The generator was written alongside the detector and the geofences, so event-detection
   scores are optimistic by construction.
2. **AIS coverage and gaps.** Real AIS has receiver outages, shadowing near terminals, delayed
   and duplicated messages, and transponders switched off or misconfigured. Gaps widen event
   intervals and remove visits from the primary analysis; in the demo about 13 % of verified
   visits are excluded for this reason. If gaps correlate with location or weather, the
   retained sample is not representative.
3. **Vessel metadata.** Results depend on an external registry being right about type, size and
   MMSI history. No such registry has been acquired. Nominal TEU is not the load carried.
4. **Geofences.** The shipped polygons are hand-drawn and unreviewed. Moving the harbour-entry
   line changes the target directly; berth rectangles covering several berths or terminals will
   mislabel events on real tracks.
5. **Ambiguous terminal events.** A vessel stationary in a berth zone may be at a lay berth,
   waiting, bunkering or under repair. Shifts between berths, double calls and adjacent
   terminals are only partly handled (first arrival is used; multi-terminal visits are flagged).
6. **Elapsed time is not congestion.** The target mixes sailing, pilot boarding, tug and tide
   windows, anchorage for any reason, and holds. Waiting offshore before the entry line is not
   measured at all.
7. **No berth schedules or terminal data.** Without berth windows, planned arrival times, crane
   and labour records, neither the cause of a long elapsed time nor true service time is known.
8. **Unobserved intentions.** The destination terminal, slow steaming to meet a berth window,
   and scheduled versus unscheduled calls are invisible in AIS.
9. **Weather.** One station is not the harbour; visibility and waves may not be recorded where
   needed; the experiments use historical observations, not the forecasts available at the time.
10. **Temporal shift.** The demo's own test period shows it: prediction intervals calibrated on
    one month under-cover the next. A pilot window of months cannot establish seasonal behaviour.
11. **Non-causal interpretation.** Feature importance and SHAP values describe a fitted model.
    In the demo a feature with no effect in the generator (wind direction) ranks among the top
    five, a reminder that importance is not causation.
12. **Simulation.** First-come-first-served, identical berths within a terminal, no tides,
    pilots, tugs, channel rules, yard or labour, and only verified container vessels as
    arrivals. Berth counts are a lower bound inferred from data. Service time is AIS-inferred
    berth occupancy. Scenario results are conditional on all of this and are not evidence about
    what an intervention would do.
13. **External validity.** Nothing here transfers to another port, period or vessel class
    without repeating the validation.
14. **Small samples.** 77 test visits in five calendar weeks: bootstrap intervals are wide and
    the cluster count is small.
