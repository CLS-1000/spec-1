# @domain:   publisher
# @module:   briefing_lane_digest
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_lanes

"""What the official-record lanes saw lately, as one block for the brief prompt.

The news lane is the cycle itself, so its records already reach the brief.
Every other lane stores facts from official records (trades, bills, court
opinions, filings, exploited flaws, market moves) with no model analysis. This
module reads each lane's store and hands the brief the records first stored in
the last ``LANE_WINDOW_HOURS``, newest first, a few per lane, with the lane's
last run status so a partial lane says so instead of looking quiet.

Nothing here judges a record. The psyop lane is left out: the brief takes the
cycle's own psyop measurement from the run's stats instead.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from spec1_labels import BRIEF_PSYOP_WORDING, PSYOP_NOISE

logger = logging.getLogger(__name__)

LANE_WINDOW_HOURS = 36
PER_LANE = 6
LEFT_OUT = ("news", "psyop")      # news is the cycle; psyop comes from the run's stats

# Facts worth a line in the prompt, per lane, in this order. Others stay in the store.
_FACT_KEYS: dict[str, tuple[str, ...]] = {
    "congress": ("trade_type", "amount_reported", "owner", "chamber", "party", "state", "district", "date_is"),
    "bills": ("chamber", "bill_type", "number", "version"),
    "legislature": ("state", "status", "measures", "record_edited"),
    "courts": ("court",),
    "foreign_agents": ("registration_number", "foreign_principals"),
    "lobbying": ("client_description", "issues"),
    "threats": ("used_in_ransomware", "fix_due", "description", "date_is"),
    "quant": ("sector", "change_from_prior_close_pct", "open_to_close_pct", "relative_volume", "rsi",
              "gates_cleared", "pattern", "date_is"),
    "history": ("publisher", "years_mentioned", "topics"),
}


def _window_hours() -> int:
    try:
        return max(1, int(os.environ.get("SPEC1_BRIEF_LANE_HOURS", LANE_WINDOW_HOURS)))
    except ValueError:
        return LANE_WINDOW_HOURS


def _when(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def due_window(due: Any, now: datetime | None = None) -> str:
    """Where a due date falls against the brief's 48-hour window, in Pacific time."""
    from spec1_lanes import web

    try:
        day = date.fromisoformat(str(due)[:10])
    except ValueError:
        return ""
    start = (now or web.now()).astimezone(ZoneInfo("America/Los_Angeles"))
    if day < start.date():
        return "already passed"
    if day <= (start + timedelta(hours=48)).date():
        return "inside the 48-hour window"
    return "after the 48-hour window"


def _fact_text(lane: str, facts: dict[str, Any]) -> str:
    parts = []
    for key in _FACT_KEYS.get(lane, ()):
        value = facts.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, (list, tuple)):
            value = "; ".join(
                " · ".join(str(x) for x in v.values() if x not in (None, "")) if isinstance(v, dict) else str(v)
                for v in value[:5]
            )
        text = f"{key}={' '.join(str(value).split())[:160]}"
        if key == "fix_due" and (where := due_window(value)):
            text += f" ({where})"
        parts.append(text)
    return " | ".join(parts)


def _line(lane: str, envelope: dict[str, Any]) -> str:
    p = envelope.get("payload", {})
    occurred = str(p.get("occurred_at") or "")[:10] or "no date"
    line = f"[{lane.upper()}] {p.get('title', '')} | {p.get('source', '')} | {occurred}"
    facts = _fact_text(lane, p.get("facts") or {})
    if facts:
        line += f"\n    {facts}"
    if p.get("source_url"):
        line += f"\n    {p['source_url']}"
    return line


def collect_lane_digest(now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Per lane: its last run status and the records first stored inside the window.

    Never raises: a lane that cannot be read is reported as unreadable.
    """
    from spec1_lanes import store, web
    from spec1_lanes.registry import LANES

    now = now or web.now()
    since = now - timedelta(hours=_window_hours())
    try:
        runs = store.read_runs()
    except Exception as exc:
        logger.warning("Lane runs unreadable: %s", exc)
        runs = []
    digest: dict[str, dict[str, Any]] = {}
    for name in LANES:
        if name in LEFT_OUT:
            continue
        last = next((r for r in reversed(runs) if r.get("lane") == name), None)
        entry: dict[str, Any] = {
            "status": (last or {}).get("status", "never_run"),
            "last_run": (last or {}).get("finished_at"),
            "errors": list((last or {}).get("errors") or []),
            "records": [],
            "total_new": 0,
        }
        try:
            first_seen: dict[str, datetime] = {}
            latest: dict[str, dict[str, Any]] = {}
            for row in store.read_lane(name):
                rid = row.get("record_id")
                created = _when(row.get("created_at"))
                if not rid or created is None:
                    continue
                first_seen.setdefault(rid, created)
                latest[rid] = row
            fresh = [latest[rid] for rid, seen in first_seen.items() if seen >= since]
            fresh.sort(key=lambda r: str(r.get("payload", {}).get("occurred_at") or ""), reverse=True)
            entry["total_new"] = len(fresh)
            entry["records"] = fresh[:PER_LANE]
        except Exception as exc:
            logger.warning("Lane %s unreadable for the brief: %s", name, exc)
            entry["status"] = "unreadable"
            entry["errors"].append(f"{type(exc).__name__}: {exc}")
        digest[name] = entry
    return digest


def format_lane_digest(digest: dict[str, dict[str, Any]]) -> str:
    """The digest as prompt text: one header per lane, then its newest records."""
    if not digest:
        return "(no lanes)"
    blocks = []
    for name, entry in digest.items():
        header = (f"{name.upper()} — last run {entry['status']}"
                  f" · {entry['total_new']} new in the last {_window_hours()} h")
        if entry["total_new"] > len(entry["records"]):
            header += f" (newest {len(entry['records'])} shown)"
        if entry["errors"] and entry["status"] != "ok":
            header += f"\n    Not reached this run: {'; '.join(e[:140] for e in entry['errors'][:3])}"
        lines = [_line(name, r) for r in entry["records"]] or ["(nothing new)"]
        blocks.append("\n".join([header, *lines]))
    return "\n\n".join(blocks)


def format_psyop_measurement(cycle_stats: dict[str, Any]) -> str:
    """The cycle's own psyop pattern measurement, stated as a measurement.

    A NOISE result is under the scorer's own threshold, so the brief gets nothing
    to print. The psyop lane still stores it. The scorer's own labels are put in
    plain words, because one of them says "confirmed" and a score confirms nothing.
    """
    if "psyop_classification" not in cycle_stats:
        return "(not measured this run)"
    label = cycle_stats["psyop_classification"]
    if label == PSYOP_NOISE:
        return "(below the reporting threshold this run: leave psyop out of the brief)"
    chains = cycle_stats.get("psyop_evidence_chains") or []
    lines = [
        f"Result: {BRIEF_PSYOP_WORDING.get(label, label)} · score {cycle_stats.get('psyop_score')}"
        f" · patterns: {', '.join(cycle_stats.get('psyop_patterns_fired') or []) or 'none'}",
    ]
    for chain in chains[:3]:
        lines.append(f"  {chain.get('pattern_name', '—')}: {chain.get('summary', '—')}")
    return "\n".join(lines)
