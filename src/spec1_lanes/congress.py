# @domain:   intelligence
# @module:   lanes_congress
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Congress lane: stock trades reported by members of Congress, as facts.

It records the trade and where it was published. It does not judge it: the
conflict-of-interest scoring stays in ``spec1_core.congressional.cycle``.
"""

from __future__ import annotations

from typing import Any

from spec1_core.congressional.collector import collect_trades
from spec1_labels import DATA_STATUS_LIVE, DATA_STATUS_SAMPLE
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "congress"


def collect(context: LaneContext) -> LaneResult:
    found = collect_trades()
    return LaneResult(
        records=[to_record(t) for t in found.trades],
        fetched=len(found.trades),
        source=found.source,
        # A skipped source only matters when nothing else answered.
        errors=[] if found.trades else found.errors,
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
