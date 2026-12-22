# @domain:   intelligence
# @module:   lanes_types
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""What a lane is given and what it hands back."""

from __future__ import annotations

from dataclasses import dataclass, field

from spec1_lanes.record import LaneRecord


@dataclass(frozen=True)
class LaneContext:
    run_id: str
    triage_only: bool = False


@dataclass
class LaneResult:
    records: list[LaneRecord] = field(default_factory=list)
    fetched: int = 0                                  # items the source returned this run
    source: str = ""
    skipped: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
