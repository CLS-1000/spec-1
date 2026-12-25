# @domain:   intelligence
# @module:   lanes_bills
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Bills lane: federal bills as GovInfo, the government's own publisher, posts them.

Each version of a bill is one record: H.R. 1 as introduced and H.R. 1 as passed
are two texts. The date is when GovInfo posted that text, not when Congress acted.
"""

from __future__ import annotations

import re
from typing import Any

from spec1_core.signal.harvester import _entry_date
from spec1_lanes import web
from spec1_lanes.history import clean
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "bills"
URL = "https://www.govinfo.gov/rss/bills.xml"
_PACKAGE = re.compile(r"BILLS-(\d+)([a-z]+)(\d+)([a-z]+\d*)$")


def collect(context: LaneContext) -> LaneResult:
    entries = web.get_entries(URL)
    records = [r for r in map(to_record, entries) if r is not None]
    dropped = len(entries) - len(records)
    return LaneResult(records=records, fetched=len(entries), source="govinfo",
                      skipped={"not_a_bill": dropped} if dropped else {})


def to_record(entry: Any) -> LaneRecord | None:
    link = str(entry.get("link", ""))
    package = _PACKAGE.search(link)
    title = clean(entry.get("title"))
    if not package or not title:
        return None
    congress, bill_type, number, version = package.groups()
    posted = _entry_date(entry)
    return LaneRecord(
        lane=LANE, key=package.group(0), kind="bill", title=title[:300],
        source="govinfo", source_url=link,
        occurred_at=posted.isoformat() if posted else None,
        facts={"congress": int(congress), "bill_type": bill_type, "number": int(number),
               "version": version, "chamber": "Senate" if bill_type.startswith("s") else "House"},
    )
