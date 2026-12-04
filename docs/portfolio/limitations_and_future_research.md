# Limitations and future research

## Limitations of v1.0

* **No independent timestamps.** Event times are AIS reconstructions. Whether "stopped in a 250 m charted-berth zone"
  is "all fast" has never been checked against a berth log, pilot record or VTS record. **No accuracy figure exists.**
* **Identity.** No vessel meets the strict two-source evidence rule. Government type support (2023 only) relies on the
  IMO the vessel itself broadcasts. One MMSI shared by two transmitters was found, and others may exist.
* **Coverage.**
  * Nine days of 2024 and 38 + 28 days of 2023, in windows rather than continuous years.
  * The clip box ends a few miles offshore, so offshore waiting is undercounted.
  * The USACE inventory covers foreign-trade calls only, and has no 2024 release.
* **The transit target.** It starts at the COLREGS line, so it cannot see waiting that happens before entry. Its
  negative prediction result says nothing about whether waiting is predictable.
* **Dwell.** It is AIS stationary time, not berth occupancy. The predictive experiment did not run (gate closed), and
  the late November–December window's outcome distribution has now been seen.
* **Processing.** One detector run needs about 2 GB of memory per week of AIS, which caps a run at about 14 days.
* **Simulation.** Exploratory, on synthetic, simplified assumptions. It demonstrates no actual improvement.

The full list is in [`../research_limitations.md`](../research_limitations.md).

## Optional follow-on research (not required for v1.0)

1. **Independent operational validation.** Obtain berth logs, pilot-boarding or VTS records for a sample of events.
   Record them with `independent_record_*` fields and measure event-time accuracy. This is the only route to an
   accuracy statement, and to opening the strict modelling gate.
2. **Dwell prediction.** Process long continuous training windows by chunking the detector or using more memory.
   Pre-register a new, unused evaluation period (late November–December 2023 has been described already). Keep the
   censoring handling (Kaplan–Meier and IPCW).
3. **An approach-area waiting outcome.** Define a new, versioned event start at the offshore anchorage grounds or a
   fixed radius, use a wider clip box, and pre-register it before analysis.
4. **More vessel evidence.** Complete registry captures for the strict tier, and add CBP CF-1400/1401 records for 2024
   vessel type.
