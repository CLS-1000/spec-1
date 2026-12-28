# @domain:   intelligence
# @module:   lanes_registry
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""The list of lanes. To add one, write ``collect(context) -> LaneResult`` and register it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from spec1_lanes import (
    bills,
    congress,
    courts,
    foreign_agents,
    history,
    legislature,
    lobbying,
    news,
    psyop,
    quant,
    threats,
)
from spec1_lanes.types import LaneContext, LaneResult

__all__ = ["LANES", "Lane", "LaneContext", "LaneResult"]


@dataclass(frozen=True)
class Lane:
    name: str
    description: str
    collect: Callable[[LaneContext], LaneResult] = field(repr=False)


LANES: dict[str, Lane] = {
    lane.name: lane
    for lane in (
        Lane("news", "RSS feeds, through the standard SPEC-1 cycle", news.collect),
        Lane("congress", "Stock trades reported by members of Congress", congress.collect),
        Lane("bills", "Federal bills, from GovInfo", bills.collect),
        Lane("legislature", "Oregon measures and interim committee agendas, from OLIS", legislature.collect),
        Lane("courts", "New opinions from five federal and Oregon courts, from CourtListener", courts.collect),
        Lane("foreign_agents", "New foreign agent registrations, from the Justice Department", foreign_agents.collect),
        Lane("lobbying", "New federal lobbying registrations, from the LDA service", lobbying.collect),
        Lane("threats", "Software flaws attackers are using, from CISA", threats.collect),
        Lane("history", "Portland and Oregon history articles from history publishers", history.collect),
        Lane("quant", "The day's move for each ticker on the market watchlist, from Yahoo Finance", quant.collect),
        Lane("psyop", "The cycle's psyop pattern measurements (rule-based, descriptive)", psyop.collect),
    )
}
