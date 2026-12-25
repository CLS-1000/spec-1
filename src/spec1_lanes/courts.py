# @domain:   intelligence
# @module:   lanes_courts
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Courts lane: new opinions from the courts we follow, from CourtListener's public feeds.

It stores the case name, court, date and link, and none of the opinion's text.
Many people named in opinions are private, so reading one is a step the editor takes.
"""

from __future__ import annotations

from typing import Any

from spec1_core.signal.harvester import _entry_date
from spec1_lanes import web
from spec1_lanes.history import clean
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "courts"
FEED = "https://www.courtlistener.com/feed/court/{court}/"
COURTS: dict[str, str] = {
    "scotus": "U.S. Supreme Court",
    "ca9": "U.S. Court of Appeals, Ninth Circuit",
    "cadc": "U.S. Court of Appeals, D.C. Circuit",
    "ord": "U.S. District Court, Oregon",
    "or": "Oregon Supreme Court",
}


def collect(context: LaneContext) -> LaneResult:
    result = LaneResult(source="courtlistener")
    for court in COURTS:
        try:
            entries = web.get_entries(FEED.format(court=court))
        except Exception as exc:
            result.errors.append(f"{court}: {type(exc).__name__}: {exc}")
            continue
        result.fetched += len(entries)
        result.records += [r for r in (to_record(court, e) for e in entries) if r is not None]
    return result


def to_record(court: str, entry: Any) -> LaneRecord | None:
    title, link = clean(entry.get("title")), str(entry.get("link", ""))
    if not title or not link.startswith("https://"):
        return None
    filed = _entry_date(entry)
    return LaneRecord(
        lane=LANE, key=stable_key(link), kind="opinion", title=title[:300],
        source="courtlistener", source_url=link,
        occurred_at=filed.isoformat() if filed else None,
        entities=[{"type": "court", "name": COURTS[court]}],
        facts={"court": COURTS[court], "court_id": court},
    )
