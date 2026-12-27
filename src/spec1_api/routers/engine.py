# @domain:   machine
# @module:   routers_engine
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core

"""Engine routes moved from the removed legacy ``spec1_core.api`` app.

- ``GET    /api/v1/intelligence/latest`` — last N records in the intelligence store
- ``POST   /api/v1/kill``                — create the kill file (scheduled cycles skip)
- ``DELETE /api/v1/kill``                — remove the kill file

Same paths and response shapes as before; they now sit behind ApiKeyMiddleware.
The kill file is ``spec1_api.scheduler.KILL_FILE``, the one this app's scheduler checks.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Query

from spec1_api import scheduler
from spec1_api.dependencies import IntelStoreDep

router = APIRouter(tags=["engine"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/intelligence/latest")
def intelligence_latest(
    intel_store: IntelStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict]:
    """Return the last N intelligence records from the JSONL store."""
    return list(intel_store.read_all())[-limit:]


@router.post("/kill")
def engage_kill() -> dict:
    """Create the kill file to halt scheduled cycle runs."""
    scheduler.KILL_FILE.touch()
    return {"status": "kill_switch_engaged", "timestamp": _now_iso()}


@router.delete("/kill")
def clear_kill() -> dict:
    """Remove the kill file to resume scheduled cycle runs."""
    scheduler.KILL_FILE.unlink(missing_ok=True)
    return {"status": "kill_switch_cleared", "timestamp": _now_iso()}
