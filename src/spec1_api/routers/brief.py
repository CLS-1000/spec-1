# @domain:   machine
# @module:   routers_brief
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core, cls_db

"""World brief router — GET /brief."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

import spec1_core.briefing.writer as _brief_writer

from spec1_api.dependencies import BriefStoreDep, IntelStoreDep
from cls_world_brief.producer import produce_brief

router = APIRouter(prefix="/brief", tags=["brief"])


@router.get("")
def get_latest_brief(brief_store: BriefStoreDep) -> dict:
    """Return the most recently produced world brief."""
    brief = brief_store.latest()
    if brief is None:
        return {"message": "No brief available yet"}
    return brief


@router.get("/history")
def list_briefs(
    brief_store: BriefStoreDep,
    limit: int = Query(10, ge=1, le=50),
) -> dict:
    """Return brief history."""
    all_briefs = list(brief_store.read_all())
    return {"total": len(all_briefs), "items": all_briefs[-limit:]}


@router.get("/index")
def get_brief_index(brief_store: BriefStoreDep) -> dict:
    """Return all briefs sorted newest first with summary metadata."""
    all_briefs = list(brief_store.read_all())
    items = []
    for b in reversed(all_briefs):
        text = b.get("headline", "") + " " + b.get("summary", "")
        for section in b.get("sections", []):
            text += " " + section.get("body", "")
        items.append({
            "brief_id": b.get("brief_id"),
            "date": b.get("date"),
            "headline": b.get("headline"),
            "word_count": len(text.split()),
            "confidence": b.get("confidence"),
            "produced_at": b.get("produced_at"),
        })
    return {"total": len(items), "items": items}


@router.get("/latest")
def get_latest_brief_named(brief_store: BriefStoreDep) -> dict:
    """Return the most recently produced world brief (named endpoint)."""
    brief = brief_store.latest()
    if brief is None:
        return {"message": "No brief available yet"}
    return brief


@router.post("/generate")
def generate_brief(
    intel_store: IntelStoreDep,
    brief_store: BriefStoreDep,
    date: Optional[str] = Query(None, description="ISO date YYYY-MM-DD"),
) -> dict:
    """Generate a new world brief from current intelligence records."""
    records = list(intel_store.read_all())
    brief = produce_brief(records, date=date)
    entry = brief_store.save(brief, write_markdown=False)
    return entry


# ── Daily markdown brief (briefs/spec1_brief_*.md) ────────────────────────────
# Moved from the removed legacy spec1_core.api app, where they sat at
# /brief/latest|index|{date}. Those paths serve the world brief store here, so
# the daily brief moved under /brief/daily/; response shapes are unchanged.

def _read_index(briefs_dir) -> list[dict]:
    index_path = briefs_dir / "brief_index.jsonl"
    if not index_path.exists():
        return []
    entries = []
    for line in index_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


@router.get("/daily/latest")
def daily_brief_latest() -> dict:
    """Return ``briefs/spec1_brief_latest.md`` with the last index entry's run_id and timestamp."""
    briefs_dir = _brief_writer.BRIEFS_DIR
    latest = briefs_dir / "spec1_brief_latest.md"
    if not latest.exists():
        raise HTTPException(status_code=404, detail="No brief generated yet.")
    entries = _read_index(briefs_dir)
    last = entries[-1] if entries else {}
    return {
        "brief": latest.read_text(encoding="utf-8"),
        "run_id": last.get("run_id"),
        "generated_at": last.get("timestamp"),
    }


@router.get("/daily/index")
def daily_brief_index() -> list[dict]:
    """Return the daily brief index (``briefs/brief_index.jsonl``), newest first."""
    return list(reversed(_read_index(_brief_writer.BRIEFS_DIR)))


@router.get("/daily/{date}")
def daily_brief_by_date(date: str) -> dict:
    """Return ``briefs/spec1_brief_<YYYY-MM-DD>.md``."""
    try:
        safe_date = datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")
    brief_path = _brief_writer.BRIEFS_DIR / f"spec1_brief_{safe_date}.md"
    if not brief_path.exists():
        raise HTTPException(status_code=404, detail=f"No brief found for {safe_date}.")
    return {"brief": brief_path.read_text(encoding="utf-8"), "date": safe_date}


@router.get("/prompts/latest")
def brief_prompts_latest() -> dict:
    """Return the latest daily-brief investigation prompts (``briefs/spec1_prompts_latest.md``).

    Moved from the removed legacy ``spec1_core.api`` app (same path and shape):
    ``{"prompts": markdown, "date": str | None, "lead_count": int}``; 404 when none exist.
    """
    briefs_dir = _brief_writer.BRIEFS_DIR
    latest = briefs_dir / "spec1_prompts_latest.md"
    if not latest.exists():
        raise HTTPException(status_code=404, detail="No prompts file generated yet.")
    prompts_text = latest.read_text(encoding="utf-8")
    entries = _read_index(briefs_dir)
    return {
        "prompts": prompts_text,
        "date": entries[-1].get("date") if entries else None,
        "lead_count": prompts_text.count("**CLAUDE PROMPT:**"),
    }


@router.get("/{date}")
def get_brief_by_date(date: str, brief_store: BriefStoreDep) -> dict:
    """Return the brief for a specific date (YYYY-MM-DD)."""
    brief = brief_store.get_by_date(date)
    if brief is None:
        return {"message": f"No brief found for date {date}"}
    return brief
