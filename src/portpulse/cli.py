"""Command-line entry point:  portpulse run <step|all> [--config configs/demo.yaml]"""

from __future__ import annotations

import argparse
import logging

from portpulse.config import load_config
from portpulse.pipeline import EXTRA_STEPS, STEPS, run_all


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="portpulse", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run one pipeline step, or all of them in order")
    run.add_argument("step", choices=[*STEPS, *EXTRA_STEPS, "all"])
    run.add_argument("--config", default="configs/demo.yaml")
    ins = sub.add_parser("inspect", help="report the schema of a raw AIS file against the adapter")
    ins.add_argument("file")
    ins.add_argument("--out", help="write the report as JSON here")
    clp = sub.add_parser("clip", help="keep only rows inside the pilot bounding box")
    clp.add_argument("file")
    clp.add_argument("out")
    pk = sub.add_parser("vessel-packet", help="list vessels for MANUAL registry look-up (no source is contacted)")
    pk.add_argument("--config", action="append", required=True,
                    help="real-data config(s); each contributes its raw_ais window")
    pk.add_argument("--out", required=True)
    rg = sub.add_parser("register-evidence", help="record one manual look-up capture in the evidence ledger")
    rg.add_argument("--config", default="configs/research.yaml")
    rg.add_argument("--capture", required=True, help="PDF/PNG the reviewer saved from the source page")
    rg.add_argument("--kind", required=True, choices=["vessel_type", "identifier_link"])
    rg.add_argument("--source-name", required=True)
    rg.add_argument("--source-record", required=True, help="https URL of the record on the source's own domain")
    rg.add_argument("--retrieved-date", required=True)
    rg.add_argument("--imo", required=True)
    rg.add_argument("--mmsi", default="")
    rg.add_argument("--observed-value", required=True,
                    help="ship type exactly as shown, or MMSI=<mmsi>;IMO=<imo> for a link")
    rg.add_argument("--valid-from", default="")
    rg.add_argument("--valid-to", default="")
    rg.add_argument("--reviewer", required=True, help="the named person who did the look-up")
    rg.add_argument("--notes", default="")
    ar = sub.add_parser("add-registry-row", help="append a registry row citing two ledger records (manual look-ups)")
    ar.add_argument("--config", default="configs/research.yaml")
    for a in ("imo", "mmsi", "vessel-name", "category", "type-evidence", "link-evidence", "valid-from", "valid-to",
              "reviewer", "verification-date"):
        ar.add_argument(f"--{a}", required=True)
    for a in ("length", "beam", "teu", "draft", "notes"):
        ar.add_argument(f"--{a}", default="")
    ck = sub.add_parser("check-registry", help="check the registry + ledger against the evidence rule and AIS spans")
    ck.add_argument("--config", default="configs/research.yaml")
    er = sub.add_parser("event-review-check", help="validate a filled structured event-review packet (read-only)")
    er.add_argument("--labels", required=True)
    rv = sub.add_parser("review-check", help="validate a human event-review labels file (read-only)")
    rv.add_argument("--labels", required=True)
    args = parser.parse_args(argv)
    if args.command == "event-review-check":
        import json

        import pandas as pd

        from portpulse.reporting import event_review as erv
        labels = pd.read_csv(args.labels, dtype=str).fillna("")
        problems = erv.validate(labels)
        print(json.dumps(erv.summarise(labels), indent=2, default=str))
        if len(problems):
            print(problems.to_string(index=False))
            raise SystemExit(1)
        return
    if args.command == "review-check":
        import json

        import pandas as pd

        from portpulse.reporting import human_review as hr
        labels = pd.read_csv(args.labels, dtype=str)
        problems = hr.validate_labels(labels)
        print(json.dumps({**hr.summarise(labels), "reference_accuracy": hr.reference_accuracy(labels)}, indent=2,
                         default=str))
        if len(problems):
            print(problems.to_string(index=False))
            raise SystemExit(1)
        return
    if args.command in ("vessel-packet", "register-evidence", "check-registry", "add-registry-row"):
        _vessel_command(args)
        return
    if args.command in ("inspect", "clip"):
        import json
        from pathlib import Path

        from portpulse.ingestion.clip import clip_file, inspect_file
        result = inspect_file(args.file) if args.command == "inspect" else clip_file(args.file, args.out)
        text = json.dumps(result, indent=2, default=str)
        if args.command == "inspect" and args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(text)
        print(text)
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s | %(message)s")
    cfg = load_config(args.config)
    logging.getLogger("portpulse").info("mode=%s (%s)", cfg["mode"], cfg.data_label)
    if args.step == "all":
        from portpulse.pipeline import PipelineFailed
        try:
            results = run_all(cfg)
        except PipelineFailed as exc:
            raise SystemExit(f"pipeline failed: {exc}") from exc
        for name, r in results.items():
            print(f"{name:16s} {r['state']:30s} {r.get('reason', '')}")
    else:
        {**STEPS, **EXTRA_STEPS}[args.step](cfg)


def _vessel_command(args) -> None:
    import glob
    from pathlib import Path

    from portpulse.geography.geofences import GeofenceSet
    from portpulse.vessels.lookup import build_lookup_packet, register_evidence

    if args.command == "vessel-packet":
        cfgs = [load_config(c) for c in args.config]
        if any(c.is_synthetic for c in cfgs):
            raise SystemExit("vessel-packet is for real-data configs only")
        windows = {}
        for c in cfgs:
            files = sorted(Path(f) for f in glob.glob(str(c.path("raw_ais"))))
            if not files:
                raise SystemExit(f"no AIS files match {c.path('raw_ais')}")
            windows[f"{files[0].stem.removeprefix('ais-')}..{files[-1].stem.removeprefix('ais-')}"] = files
        packet = build_lookup_packet(windows, GeofenceSet.load(cfgs[0].path("geofences")))
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        packet.to_csv(args.out, index=False)
        print(f"{len(packet)} vessels; tiers {packet['tier'].value_counts().sort_index().to_dict()}; -> {args.out}")
        return
    cfg = load_config(args.config)
    ledger = cfg.root / cfg["paths"].get("vessel_evidence", "data/raw/vessel_evidence.csv")
    edir = cfg.root / cfg["paths"].get("vessel_evidence_dir", "data/raw/vessel_evidence")
    if args.command == "add-registry-row":
        from portpulse.vessels.lookup import add_registry_row
        try:
            row = add_registry_row(cfg.path("registry"), ledger, imo=args.imo, mmsi=args.mmsi,
                                   vessel_name=args.vessel_name, vessel_category=args.category,
                                   type_evidence_id=args.type_evidence, link_evidence_id=args.link_evidence,
                                   valid_from_utc=args.valid_from, valid_to_utc=args.valid_to, reviewer=args.reviewer,
                                   verification_date=args.verification_date, length_overall_m=args.length,
                                   beam_m=args.beam, capacity_teu=args.teu, draft_m=args.draft, notes=args.notes)
        except ValueError as exc:
            raise SystemExit(f"refused: {exc}") from exc
        print(f"appended registry row for IMO {row['imo']} / MMSI {row['mmsi']} to {cfg.path('registry')}; "
              "now run: portpulse check-registry")
        return
    if args.command == "register-evidence":
        try:
            eid, problems = register_evidence(
                ledger, edir, Path(args.capture), kind=args.kind, source_name=args.source_name,
                source_record=args.source_record, retrieved_date=args.retrieved_date, imo=args.imo, mmsi=args.mmsi,
                observed_value=args.observed_value, reviewer=args.reviewer, valid_from_utc=args.valid_from,
                valid_to_utc=args.valid_to, notes=args.notes)
        except ValueError as exc:
            raise SystemExit(f"refused: {exc}") from exc
        print(f"recorded {eid} in {ledger}")
        for p in problems:
            print("  PROBLEM:", p)
        return
    from portpulse.ingestion.adapters import get_adapter
    from portpulse.vessels.cohort import build_real_cohort
    ais = get_adapter(cfg["ingestion"]["adapter"]).load(cfg.path("raw_ais"))
    ais["excluded"] = False
    result = build_real_cohort(cfg, ais)
    print(result.info)
    if len(result.problems):
        print(result.problems.to_string(index=False))


if __name__ == "__main__":
    main()
