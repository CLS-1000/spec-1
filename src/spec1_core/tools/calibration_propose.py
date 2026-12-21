# @domain:   publisher
# @module:   tools_calibration_propose
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""Calibration proposal CLI — surfaces drift for human review.

Reads intel records + verdicts, produces a descriptive ProposalReport,
and writes it to --out-dir as both Markdown and JSONL.

Per governance (CLAUDE.md rule 11): calibration is descriptive only.
This tool never changes thresholds automatically — it surfaces drift
so a human can decide whether to act.

Usage:
    python -m spec1_core.tools.calibration_propose --out-dir generated/

Without --intel / --verdicts it reads the stores SPEC-1 itself writes.

"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import fields
from pathlib import Path

from cls_calibration.aggregator import produce_report
from cls_calibration.formatter import to_markdown
from cls_calibration.proposer import propose_adjustments
from cls_calibration.schemas import CalibrationReport
from cls_verdicts.schemas import Verdict
from spec1_core.intelligence.store import anchor_to_home, resolve_store_path

_VERDICT_FIELDS = {f.name for f in fields(Verdict)}


def default_verdicts_path() -> Path:
    """Where the API and MCP server file verdicts: $SPEC1_VERDICTS_PATH or <home>/verdicts.jsonl."""
    return anchor_to_home(os.environ.get("SPEC1_VERDICTS_PATH", "").strip() or "verdicts.jsonl")


def _load_records(path: Path) -> list[dict]:
    records = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _load_verdicts(path: Path) -> list[Verdict]:
    verdicts = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                raw = json.loads(line)
                if "verdict_id" not in raw:
                    raw["verdict_id"] = Verdict.make_id(
                        raw.get("record_id", ""),
                        raw.get("reviewer", "anonymous"),
                        raw.get("reviewed_at", ""),
                    )
                # The store adds bookkeeping such as written_at that a Verdict does not take.
                verdicts.append(Verdict(**{k: v for k, v in raw.items() if k in _VERDICT_FIELDS}))
    return verdicts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Produce a descriptive calibration proposal from intel + verdicts."
    )
    parser.add_argument("--intel", default=None,
                        help="Intelligence store (default: the one the daily cycle writes)")
    parser.add_argument("--verdicts", default=None,
                        help="Verdict store (default: the one the API and MCP server write)")
    parser.add_argument("--out-dir", required=True, help="Directory for output files")
    parser.add_argument("--sample-floor", type=int, default=10,
                        help="Min verdicts per bucket to include in report (default: 10)")
    parser.add_argument("--delta-floor", type=float, default=0.10,
                        help="Min accuracy delta to flag as a suggested adjustment (default: 0.10)")
    args = parser.parse_args(argv)

    intel_path = Path(args.intel) if args.intel else resolve_store_path()
    verdicts_path = Path(args.verdicts) if args.verdicts else default_verdicts_path()
    out_dir = Path(args.out_dir)

    if not intel_path.exists():
        print(f"ERROR: intel file not found: {intel_path}", file=sys.stderr)
        return 1
    if not verdicts_path.exists():
        print(f"No verdicts filed yet ({verdicts_path} does not exist).\n"
              "Next: start the API with `make run` and file one at /verdicts/.", file=sys.stderr)
        return 1

    records = _load_records(intel_path)
    verdict_objs = _load_verdicts(verdicts_path)
    verdict_dicts = [v.to_dict() for v in verdict_objs]

    report: CalibrationReport = produce_report(records, verdict_dicts)
    proposal = propose_adjustments(
        report,
        sample_floor=args.sample_floor,
        delta_floor=args.delta_floor,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "calibration_report.md"
    jsonl_path = out_dir / "calibration_report.jsonl"

    md_path.write_text(to_markdown(proposal), encoding="utf-8")
    with jsonl_path.open("a", encoding="utf-8") as f:
        entry = {
            "calibration": report.to_dict(),
            "proposal": proposal.to_dict(),
        }
        f.write(json.dumps(entry, default=str) + "\n")

    print(f"Calibration report written to {out_dir}")
    print(to_markdown(proposal))
    return 0


if __name__ == "__main__":
    sys.exit(main())
