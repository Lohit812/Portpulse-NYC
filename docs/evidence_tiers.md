# Evidence tiers in PortPulse NYC

The tiers below answer **different questions**. None of them implies another. A number is always reported with the
tier it rests on.

## Vessel tiers: is this a container ship?

| Tier | Rule | What it supports | What it does NOT support | Where |
|---|---|---|---|---|
| `verified_container` (fully evidence-verified vessel) | The strict two-source rule: an evidence ledger with saved captures for vessel type and the MMSI↔IMO link over the analysis period, plus a named human reviewer. Recomputed from evidence on every gate check. | The vessel is a container ship, and this MMSI was this hull during the period. | Any event time. | `portpulse.vessels.verification`, `vessels.cohort`; **currently 0 vessels** |
| `government_supported_container` | Unambiguous IMO match to the USACE Entrances & Clearances record with ICST 310, at port 398, within ±3 days of the visit. The IMO is the one the vessel broadcast in AIS. | The government inventory lists this IMO as a container ship that made a foreign-trade call here around these dates. | That the MMSI↔IMO link is correct beyond the AIS broadcast; any event time; 2024 (no E&C release). | `portpulse.proxy.usace_ec`; 2023 only |
| `probable_container_terminal_caller` | Self-declared AIS type 70–79, length ≥ 150 m, ≥ 2 h stopped in a container-terminal zone, seaward crossing. | Behaviour consistent with a large cargo ship calling at a container terminal. | Container-ship status: the tier admits bulk and Ro/Ro ships, about 1 visit in 9 in 2023. | `portpulse.proxy.analysis` |

## Event tiers: when did it happen?

| Tier | Rule | What it supports | What it does NOT support |
|---|---|---|---|
| AIS-reconstructed event | Frozen polygon detector on AIS. The time comes with an explicit plausible interval that reflects AIS sampling only. | When the AIS track crossed a line or stopped in a zone, to within the stated sampling interval. | That the vessel was "all fast" or "first line ashore" at that time; positional error; MMSI sharing (see protocol §10.9). |
| Consistency checks (not a tier of accuracy) | Polygon vs stop-cluster detector agreement; cluster stability; aggregate agreement with BTS counts; human review agreement | That two methods reading the **same AIS** agree, or that aggregate counts are plausible. | Individual timestamp accuracy. Both detectors share the AIS and its errors, and BTS statistics are aggregates. |
| Independently corroborated operational event | An independent record of the **same event** (berth log, pilot boarding record, VTS or terminal record), retained with its own timestamp and resolution, agreeing within tolerance (`independent_record_confirmed`). Disagreement keeps the event unconfirmed. | Accuracy statements about those events. | Anything about events without such a record. **Currently 0 records.** |

## Rules enforced in code

* Nothing in the proxy track can produce `verified_container`. `tests/unit/test_usace_ec.py` and
  `tests/integration/test_real_pipeline_evidence.py` enforce this.
* The real-data modelling gate is recomputed from evidence. It fails closed if any upstream artifact or
  configuration changed after it was produced (`portpulse.datasets.lineage`;
  `tests/integration/test_validation_lineage.py`).
* An event becomes independently corroborated only through an agreeing independent record of the same event type
  (`portpulse.reporting.event_review.independent_status`). Detector agreement and BTS statistics never set it.
* Proxy experiments (§10, §11) report on `government_supported_container` rows under the proxy-track label. They
  never open or replace the strict gate.
