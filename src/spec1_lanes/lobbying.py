# @domain:   intelligence
# @module:   lanes_lobbying
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Lobbying lane: new federal lobbying registrations: who was hired, by whom, about what.

From the public Lobbying Disclosure Act service. Registrations only: the
quarterly reports number in the tens of thousands and would bury them.
"""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from spec1_lanes import web
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "lobbying"
URL = "https://lda.gov/api/v1/filings/"
WINDOW = timedelta(days=14)
PAGE_SIZE = 25
MAX_PAGES = 20
PAUSE = 4.5         # seconds between pages: 15 requests a minute without a key


def collect(context: LaneContext) -> LaneResult:
    result = LaneResult(source="lda")
    since = (web.now() - WINDOW).date().isoformat()
    for page in range(1, MAX_PAGES + 1):
        if page > 1:
            time.sleep(PAUSE)
        try:
            answer = web.get_json(URL, filing_type="RR", filing_dt_posted_after=since,
                                  page_size=PAGE_SIZE, page=page)
        except Exception as exc:
            result.errors.append(f"page {page}: {type(exc).__name__}: {exc}")
            return result
        result.fetched += len(answer["results"])
        result.records += [to_record(row) for row in answer["results"]]
        if not answer.get("next"):
            return result
    result.errors.append(f"stopped after {MAX_PAGES} pages; {answer['count'] - result.fetched} filings not read")
    return result


def to_record(row: dict[str, Any]) -> LaneRecord:
    firm, client = row["registrant"]["name"].strip(), row["client"]["name"].strip()
    activities = row.get("lobbying_activities") or []
    return LaneRecord(
        lane=LANE, key=row["filing_uuid"], kind="registration", title=f"{firm} registered to lobby for {client}"[:300],
        source="lda", source_url=row.get("filing_document_url") or row["url"], occurred_at=row.get("dt_posted"),
        entities=[{"type": "registrant", "name": firm}, {"type": "client", "name": client}],
        facts={"client_description": row["client"].get("general_description") or "",
               "issues": [{"area": a.get("general_issue_code_display") or "",
                           "detail": (a.get("description") or "")[:500]} for a in activities]},
    )
