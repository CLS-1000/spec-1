# @domain:   intelligence
# @module:   lanes_runner
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Run lanes one at a time or all together, and report how each one is doing."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from spec1_core.core.ids import run_id as new_run_id
from spec1_labels import LANE_FAILED, LANE_NO_DATA, LANE_OK, LANE_PARTIAL
from spec1_lanes import store
from spec1_lanes.registry import LANES, LaneContext

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(hours=36)     # a daily lane that missed a day


def run_lanes(names: Iterable[str] | None = None, *, triage_only: bool = False) -> list[dict[str, Any]]:
    """Run the named lanes, or all of them. A lane that fails never stops the next one.

    Raises:
        KeyError: If a name is not a registered lane (before anything runs).
    """
    chosen = list(dict.fromkeys(names)) if names else default_order()
    unknown = [n for n in chosen if n not in LANES]
    if unknown:
        raise KeyError(f"no lane named {', '.join(unknown)}; lanes are {', '.join(LANES)}")
    return [_run_one(name, triage_only) for name in chosen]


def default_order() -> list[str]:
    """Every lane, with news after the record lanes and psyop last.

    News runs the cycle, whose brief reads the other lanes, so they go first.
    Psyop reads the measurement that cycle writes, so it goes after news.
    """
    tail = [name for name in ("news", "psyop") if name in LANES]
    return [name for name in LANES if name not in tail] + tail


def _run_one(name: str, triage_only: bool) -> dict[str, Any]:
    run: dict[str, Any] = {
        "run_id": new_run_id(), "lane": name, "started_at": _now().isoformat(),
        "source": "", "fetched": 0, "new": 0, "updated": 0, "known": 0,
        "sample_refused": 0, "skipped": {}, "errors": [],
    }
    try:
        result = LANES[name].collect(LaneContext(run_id=run["run_id"], triage_only=triage_only))
        run.update(source=result.source, fetched=result.fetched,
                   skipped=result.skipped, errors=list(result.errors))
        run.update(store.save_records(name, result.records))
        if run["errors"]:
            run["status"] = LANE_PARTIAL if result.fetched else LANE_FAILED
        else:
            run["status"] = LANE_OK if result.fetched else LANE_NO_DATA
    except Exception as exc:
        logger.exception("Lane %s failed", name)
        run["errors"].append(f"{type(exc).__name__}: {exc}")
        run["status"] = LANE_FAILED
    run["finished_at"] = _now().isoformat()
    store.save_run(run)
    return run


def lane_status() -> list[dict[str, Any]]:
    """One row per lane: its last run, its last success, and what it holds."""
    runs = store.read_runs()
    rows = []
    for name, lane in LANES.items():
        mine = [r for r in runs if r.get("lane") == name]
        good = [r for r in mine if r.get("status") != LANE_FAILED]
        last_good = good[-1]["finished_at"] if good else None
        rows.append({
            "lane": name,
            "description": lane.description,
            "last_run": mine[-1] if mine else None,
            "last_success": last_good,
            "stale": last_good is None or _now() - datetime.fromisoformat(last_good) > STALE_AFTER,
            "records": len(store.latest_records(name)),
        })
    return rows


def _now() -> datetime:
    return datetime.now(timezone.utc)
