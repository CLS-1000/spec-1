# @domain:   intelligence
# @module:   lanes_registry
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""The list of lanes. To add one, write ``collect(context) -> LaneResult`` and register it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from spec1_lanes import congress, history, news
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
        Lane("history", "Portland and Oregon history articles from history publishers", history.collect),
    )
}
