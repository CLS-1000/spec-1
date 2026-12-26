# @domain:   intelligence
# @module:   lanes_legislature
# @loc:      gh_main
# @status:   testing
# @depends:  cls_leg_jud

"""Legislature lane: Oregon measures and interim committee agendas, from OLIS.

The same collection as the legislative desk, stored as facts: no model, no
scoring and no cap. Other states join in when OPENSTATES_API_KEY is set.

The date OLIS gives for a measure is when its row was last edited, not when
anything happened to the bill: HB 4177 was vetoed on 2026-04-16 and its row was
edited on 2026-09-28. So a measure has no event date here, only ``record_edited``,
and it is one record per bill and session that updates when its row does.
"""

from __future__ import annotations

import os
from typing import Any

from cls_leg_jud.bridge import collect_candidates
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "legislature"


def collect(context: LaneContext) -> LaneResult:
    # Without a key the other-states source only has made-up samples to offer.
    other_states = {} if os.environ.get("OPENSTATES_API_KEY") else {"state_fetch": lambda: []}
    signals, report = collect_candidates(run_id=context.run_id, limit=None, **other_states)
    return LaneResult(
        records=[to_record(s) for s in signals], fetched=len(signals), source="olis",
        skipped={k.removeprefix("dropped_"): n for k, n in report["counts"].items() if n},
        errors=list(report["errors"]),
    )


def to_record(signal: Any) -> LaneRecord:
    meta = signal.metadata
    measure = meta["domain"].endswith((".measure", ".bill"))
    olis_measure = meta["domain"] == "state_leg.or.measure"
    when = signal.published_at.isoformat()
    title = f"{meta['bill']}: {meta['title']}" if measure else meta["title"]
    return LaneRecord(
        lane=LANE, key=stable_key(signal.url) if olis_measure else signal.signal_id, kind="measure" if measure else "committee_meeting",
        title=title[:300], source=signal.source, source_url=signal.url,
        occurred_at=None if olis_measure else when,
        entities=[{"type": "sponsor", "name": meta["sponsor"]}] if measure and meta["sponsor"] else [],
        facts={"state": meta["state"], "status": meta["status"],
               "measures": meta["bill"] if measure or meta["bill"] != f"{meta['sponsor']} agenda" else "",
               # The desk's sentence calls the edit date "last action", so it is left out.
               **({"record_edited": when[:10]} if olis_measure else {"text": signal.text[:1000]})},
    )
