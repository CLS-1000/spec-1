# @domain:   intelligence
# @module:   lanes_congress
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Congress lane: stock trades reported by members of Congress, as facts.

It records the trade and where it was published. It does not judge it: the
conflict-of-interest scoring stays in ``spec1_core.congressional.cycle``.

It also records each trade report a House member files, from the Clerk of the
House. That index says who filed and when, and links the report. The trades
themselves are inside the linked PDF, which this lane does not read.
"""

from __future__ import annotations

import io
import zipfile
from datetime import timedelta
from typing import Any
from xml.etree import ElementTree

from spec1_core.congressional.collector import collect_trades
from spec1_labels import DATA_STATUS_LIVE, DATA_STATUS_SAMPLE
from spec1_lanes import web
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "congress"


HOUSE_INDEX = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{year}FD.zip"
HOUSE_REPORT = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{doc_id}.pdf"
TRADE_REPORT = "P"      # the Clerk's code for a periodic transaction report
REPORT_WINDOW = timedelta(days=45)


def collect(context: LaneContext) -> LaneResult:
    found = collect_trades()
    result = LaneResult(
        records=[to_record(t) for t in found.trades],
        fetched=len(found.trades),
        source=found.source,
        # A skipped source only matters when no other trade source answered.
        errors=[] if found.trades else list(found.errors),
    )
    try:
        reports = house_trade_reports()
    except Exception as exc:
        result.errors.append(f"house_clerk: {type(exc).__name__}: {exc}")
        return result
    result.records += reports
    result.fetched += len(reports)
    result.source = "+".join(filter(None, (found.source, "house_clerk" if reports else "")))
    return result


def house_trade_reports() -> list[LaneRecord]:
    """Trade reports House members filed in the last 45 days."""
    today = web.now()
    since = today - REPORT_WINDOW
    records = []
    for year in sorted({since.year, today.year}):
        with zipfile.ZipFile(io.BytesIO(web.get(HOUSE_INDEX.format(year=year)).content)) as archive:
            tree = ElementTree.fromstring(archive.read(f"{year}FD.xml"))
        for member in tree.iter("Member"):
            row = {child.tag: (child.text or "").strip() for child in member}
            filed = web.day_iso(row.get("FilingDate"), "%m/%d/%Y")
            if row.get("FilingType") == TRADE_REPORT and filed and filed[:10] >= since.date().isoformat():
                records.append(report_record(row, filed, year))
    return records


def report_record(row: dict[str, str], filed: str, year: int) -> LaneRecord:
    name = " ".join(filter(None, (row["First"], row["Last"], row.get("Suffix"))))
    return LaneRecord(
        lane=LANE, key=f"house-{row['DocID']}", kind="trade_report",
        title=f"{name} ({row['StateDst']}) filed a stock trade report",
        source="house_clerk", source_url=HOUSE_REPORT.format(year=year, doc_id=row["DocID"]),
        occurred_at=filed, entities=[{"type": "person", "name": name}],
        facts={"chamber": "House", "district": row["StateDst"],
               "date_is": "when the report was filed, not when the trade was made"},
    )


def to_record(trade: dict[str, Any]) -> LaneRecord:
    owner = trade.get("owner", "")
    return LaneRecord(
        lane=LANE,
        key=stable_key(trade["politician"], trade["ticker"], trade["trade_date"],
                       trade["trade_type"], trade["amount"], owner),
        kind="trade",
        title=f"{trade['politician']}: {trade['trade_type']} {trade['ticker']}",
        source=trade["source"],
        source_url=trade.get("source_url", ""),
        occurred_at=f"{trade['trade_date']}T00:00:00+00:00",
        data_status=DATA_STATUS_SAMPLE if trade["source"] == "sample" else DATA_STATUS_LIVE,
        entities=[{"type": "person", "name": trade["politician"]},
                  {"type": "ticker", "name": trade["ticker"]}],
        facts={
            "trade_type": trade["trade_type"],
            "amount_reported": trade.get("amount_text", ""),
            "amount_midpoint": trade["amount"],
            "owner": owner,
            "issuer": trade.get("issuer", ""),
            "party": trade.get("party", ""),
            "chamber": trade.get("chamber", ""),
            "state": trade.get("state", ""),
        },
    )
