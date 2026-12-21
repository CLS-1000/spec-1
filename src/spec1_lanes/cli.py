# @domain:   intelligence
# @module:   lanes_cli
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_lanes

"""The ``spec1`` command.

    spec1 lanes run                  every lane
    spec1 lanes run congress         one lane
    spec1 lanes run news --triage-only
    spec1 lanes status               when each lane last ran and what it holds
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from typing import Any

from spec1_core.intelligence.store import spec1_home
from spec1_labels import LANE_FAILED
from spec1_lanes.registry import LANES
from spec1_lanes.runner import lane_status, run_lanes


def main(argv: list[str] | None = None) -> int:
    _load_env()      # first: .env may set SPEC1_TRIAGE_ONLY and API keys
    parser = argparse.ArgumentParser(prog="spec1", description="SPEC-1 Intelligence Engine")
    groups = parser.add_subparsers(dest="group", required=True)
    lanes = groups.add_parser("lanes", help="run signal lanes, or see how they are doing")
    actions = lanes.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="run every lane, or only the ones you name")
    run.add_argument("names", nargs="*", metavar="LANE", help=f"one or more of: {', '.join(LANES)}")
    run.add_argument("--triage-only", action="store_true",
                     default=os.environ.get("SPEC1_TRIAGE_ONLY", "").lower() == "true",
                     help="news lane: gates and rules only, no model and no brief")
    actions.add_parser("status", help="when each lane last ran, and what it holds")
    args = parser.parse_args(argv)

    if args.action == "status":
        _print_status(lane_status())
        return 0
    try:
        results = run_lanes(args.names, triage_only=args.triage_only)
    except KeyError as exc:
        print(f"Error: {exc.args[0]}", file=sys.stderr)
        return 2
    for r in results:
        _print_run(r)
    print("\nNext: spec1 lanes status")
    return 1 if any(r["status"] == LANE_FAILED for r in results) else 0


def _load_env() -> None:
    from dotenv import load_dotenv

    load_dotenv(spec1_home() / ".env")


def _print_run(r: dict[str, Any]) -> None:
    via = f" from {r['source']}" if r["source"] else ""
    print(f"[{r['lane']}] {r['status']}: {r['fetched']} fetched{via}, {r['new']} new, "
          f"{r['updated']} updated, {r['known']} already known")
    if r["sample_refused"]:
        print(f"    {r['sample_refused']} sample records refused")
    for reason, count in r["skipped"].items():
        print(f"    skipped {count}: {reason.replace('_', ' ')}")
    for error in r["errors"][:5]:
        print(f"    error: {error}")
    if len(r["errors"]) > 5:
        print(f"    and {len(r['errors']) - 5} more errors")


def _print_status(rows: list[dict[str, Any]]) -> None:
    for row in rows:
        last = row["last_run"]
        if last is None:
            print(f"[{row['lane']}] never run. Next: spec1 lanes run {row['lane']}")
        else:
            when = datetime.fromisoformat(last["finished_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
            stale = "  STALE: no good run in 36 hours" if row["stale"] else ""
            print(f"[{row['lane']}] {last['status']} at {when}, {last['new']} new, "
                  f"{row['records']} records held{stale}")
            for error in last["errors"][:2]:
                print(f"    error: {error}")
        print(f"    {row['description']}")


if __name__ == "__main__":
    raise SystemExit(main())
