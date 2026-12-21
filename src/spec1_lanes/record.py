# @domain:   intelligence
# @module:   lanes_record
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""The record every lane produces.

On disk and on the wire it is an Exchange v1 envelope, the format the newsroom
already validates (``schemas/exchange-v1.schema.json`` in
CLS-1000/notitia-civica-newsroom): producer, record_type, record_id, created_at
and payload, and nothing else. What a lane saw goes in the payload.

The record_id is stable. The same article or trade gets the same ID on every
run, so anything that counts records counts things, not sightings.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from spec1_labels import DATA_STATUS_LIVE, DATA_STATUS_SAMPLE

PRODUCER = "spec-1"
RECORD_TYPE = "lane_record"
SCHEMA_VERSION = "1"


def stable_key(*parts: object) -> str:
    """A short ID built only from what identifies the thing, ignoring case and spacing."""
    text = "::".join(" ".join(str(p).split()).casefold() for p in parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class LaneRecord:
    """One thing a lane saw: who or what, when, where it came from, and whether it is real."""

    lane: str
    key: str                              # stable within the lane; see stable_key()
    kind: str                             # "article", "trade", ...
    title: str
    source: str
    source_url: str
    occurred_at: str | None               # ISO 8601; None when the source gave no date
    data_status: str = DATA_STATUS_LIVE
    analysis_tier: str | None = None      # llm_verified | rule_based | None (no analysis was done)
    entities: list[dict[str, str]] = field(default_factory=list)   # {"type": ..., "name": ...}
    facts: dict[str, Any] = field(default_factory=dict)            # lane-specific detail

    def __post_init__(self) -> None:
        for name in ("lane", "key", "kind", "title", "source"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"lane record needs a {name}")
        if self.data_status not in (DATA_STATUS_LIVE, DATA_STATUS_SAMPLE):
            raise ValueError(f"unknown data_status {self.data_status!r}")

    @property
    def record_id(self) -> str:
        return f"{self.lane}:{self.key}"

    def to_envelope(self, created_at: datetime | None = None) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "producer": PRODUCER,
            "record_type": RECORD_TYPE,
            "record_id": self.record_id,
            "created_at": (created_at or datetime.now(timezone.utc)).isoformat(),
            "payload": {
                "lane": self.lane,
                "kind": self.kind,
                "title": self.title,
                "source": self.source,
                "source_url": self.source_url,
                "occurred_at": self.occurred_at,
                "data_status": self.data_status,
                "analysis_tier": self.analysis_tier,
                "entities": self.entities,
                "facts": self.facts,
            },
        }
