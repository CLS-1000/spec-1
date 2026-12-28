# @domain:   intelligence
# @module:   lanes_psyop
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Psyop lane: the cycle's psyop pattern measurements, kept as dated records.

Every cycle (the triage-only GitHub run too) scores its harvest for psyop
patterns and appends the result to ``data/psyop_signals.jsonl``. This lane
reads the measurements of the last ``WINDOW`` and stores one record per run, so
they show in lane status and reach anything that reads the lanes. It scores
nothing itself and fetches nothing.

These are rule-based measurements. The scorer's label (``PSYOP_CANDIDATE`` and
so on) is a threshold on a pattern count, not a finding that an influence
operation exists; the record says so, and a human makes that call.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from spec1_core.intelligence.store import JsonlStore, anchor_to_home
from spec1_labels import ANALYSIS_TIER_RULE_BASED
from spec1_lanes import web
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "psyop"
MEASUREMENTS = Path("data/psyop_signals.jsonl")
WINDOW = timedelta(hours=36)


def collect(context: LaneContext) -> LaneResult:
    path = anchor_to_home(MEASUREMENTS)
    rows = list(JsonlStore(Path(path)).read_all()) if Path(path).exists() else []
    since = web.now() - WINDOW
    recent, undated = [], 0
    for row in rows:
        when = _when(row.get("timestamp"))
        if when is None:
            undated += 1
        elif when >= since:
            recent.append(row)
    skipped = {"older_than_36_hours": len(rows) - len(recent) - undated}
    if undated:
        skipped["no_timestamp"] = undated
    return LaneResult(records=[to_record(row) for row in recent], fetched=len(recent),
                      source="cycle_psyop_scorer", skipped=skipped)


def to_record(row: dict[str, Any]) -> LaneRecord:
    patterns = [str(p) for p in row.get("patterns_fired") or []]
    chains = row.get("evidence_chains") or []
    return LaneRecord(
        lane=LANE,
        key=stable_key(row.get("run_id") or "", row.get("timestamp") or ""),
        kind="pattern_measurement",
        title=(f"Psyop pattern measurement: score {row.get('score', 0)}, "
               f"{', '.join(patterns) if patterns else 'no patterns'}")[:300],
        source="cycle_psyop_scorer", source_url="",
        occurred_at=_when(row.get("timestamp")).isoformat() if _when(row.get("timestamp")) else None,
        analysis_tier=ANALYSIS_TIER_RULE_BASED,
        facts={
            "run_id": row.get("run_id", ""),
            "topic": row.get("topic", ""),
            "score": row.get("score", 0),
            "scorer_label": row.get("classification", ""),
            "label_is": "a threshold on how many patterns fired, not a finding",
            "patterns_fired": patterns,
            "evidence": [{"pattern": c.get("pattern_name", ""), "summary": c.get("summary", "")}
                         for c in chains[:5]],
        },
    )


def _when(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
