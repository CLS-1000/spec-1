# @domain:   intelligence
# @module:   lanes_threats
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Threats lane: software flaws CISA says attackers are using, from its public catalog.

The catalog holds years of entries. The lane keeps the ones added recently.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from spec1_lanes import web
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "threats"
URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
PAGE = "https://nvd.nist.gov/vuln/detail/{cve}"
WINDOW = timedelta(days=90)


def collect(context: LaneContext) -> LaneResult:
    rows = web.get_json(URL)["vulnerabilities"]
    since = (web.now() - WINDOW).date().isoformat()
    recent = [row for row in rows if str(row.get("dateAdded", "")) >= since]
    return LaneResult(records=[to_record(row) for row in recent], fetched=len(rows), source="cisa_kev",
                      skipped={"added_over_90_days_ago": len(rows) - len(recent)})


def to_record(row: dict[str, Any]) -> LaneRecord:
    cve = row["cveID"]
    return LaneRecord(
        lane=LANE, key=cve, kind="exploited_flaw", title=f"{cve}: {row['vulnerabilityName']}"[:300],
        source="cisa_kev", source_url=PAGE.format(cve=cve), occurred_at=web.day_iso(row["dateAdded"]),
        entities=[{"type": "vendor", "name": row["vendorProject"]}, {"type": "product", "name": row["product"]}],
        facts={"description": row.get("shortDescription", ""), "fix_due": row.get("dueDate", ""),
               "used_in_ransomware": row.get("knownRansomwareCampaignUse", "Unknown"),
               "date_is": "when CISA added it to the catalog"},
    )
