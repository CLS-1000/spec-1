# @domain:   intelligence
# @module:   lanes_news
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""News lane: run the standard cycle, then read its store as one record per article.

The store can hold the same article many times (older cycles re-stored whatever
was still in a feed), so rows are folded by signal_id. That also brings the
existing history in on the first run, without changing the store.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from spec1_core.intelligence.store import JsonlStore, resolve_store_path
from spec1_core.signal.parser import _extract_entities
from spec1_labels import ANALYSIS_TIER_LLM_VERIFIED, ANALYSIS_TIERS
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "news"


def collect(context: LaneContext) -> LaneResult:
    from spec1_core.app.cycle import run_cycle

    stats = run_cycle(run_id=context.run_id, triage_only=context.triage_only, verbose=False)
    records, skipped = read_store()
    return LaneResult(
        records=records,
        fetched=stats.get("signals_harvested", 0),
        source="rss",
        skipped=skipped,
        errors=[str(e) for e in stats.get("errors", [])],
    )


def read_store() -> tuple[list[LaneRecord], dict[str, int]]:
    """The intelligence store as one LaneRecord per article, plus what could not be used."""
    best: dict[str, dict[str, Any]] = {}
    unusable = 0
    for row in JsonlStore(resolve_store_path()).read_all():
        signal_id = row.get("signal_id")
        if not signal_id or not row.get("signal_source"):
            unusable += 1
            continue
        # Latest row wins, except that a rule-based repeat never replaces a model-checked one.
        held = best.get(signal_id)
        if held and _tier(held) == ANALYSIS_TIER_LLM_VERIFIED != _tier(row):
            continue
        best[signal_id] = row
    records = [_to_record(signal_id, row) for signal_id, row in best.items()]
    return records, {"rows_without_article": unusable} if unusable else {}


def _tier(row: dict[str, Any]) -> str | None:
    tier = row.get("analysis_tier")
    return tier if tier in ANALYSIS_TIERS else None


def _to_record(signal_id: str, row: dict[str, Any]) -> LaneRecord:
    excerpt = " ".join(str(row.get("signal_excerpt") or "").split())
    return LaneRecord(
        lane=LANE,
        key=str(signal_id),
        kind="article",
        title=excerpt[:200] or str(row.get("pattern") or row.get("hypothesis") or signal_id)[:200],
        source=str(row["signal_source"]),
        source_url=str(row.get("signal_url") or ""),
        occurred_at=_iso(row.get("signal_published_at")),
        analysis_tier=_tier(row),
        entities=[{"type": "mention", "name": name} for name in _extract_entities(excerpt)],
        facts={
            "intelligence_record_id": row.get("record_id"),
            "classification": row.get("classification"),
            "confidence": _number(row.get("confidence")),
        },
    )


def _number(value: Any) -> float | None:
    """The store holds confidence as a number or, in rows exported from SQLite, as text."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _iso(value: Any) -> str | None:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()
