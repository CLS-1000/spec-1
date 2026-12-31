# @domain:   publisher
# @module:   producer
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""World brief producer.

Assembles a WorldBrief from IntelligenceRecords and OSINTRecords
using a rule-based approach (no LLM required; LLM path is optional).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

from cls_world_brief.schemas import BriefSection, WorldBrief
from spec1_core.intelligence.ranking import reading_order

# Topic clusters used to build brief sections
_SECTION_TOPICS: list[tuple[str, list[str]]] = [
    ("Military & Defense", ["defense", "military", "army", "navy", "air force", "nato", "pentagon"]),
    ("Intelligence & Cyber", ["intelligence", "cyber", "espionage", "hack", "cia", "nsa", "spying"]),
    ("Geopolitics", ["china", "russia", "iran", "north korea", "ukraine", "taiwan", "sanctions"]),
    ("Terrorism & Extremism", ["terrorism", "isis", "jihad", "extremism", "insurgency", "al-qaeda"]),
    ("US Congress & Policy", ["congress", "senate", "house", "legislation", "bill", "budget", "ndaa"]),
    ("Foreign Agents (FARA)", ["fara", "foreign agent", "lobbying", "registrant", "foreign principal"]),
    ("Influence Operations", ["narrative", "disinformation", "influence", "propaganda", "psyop"]),
]


def _score_text_for_topic(text: str, keywords: list[str]) -> int:
    text_lower = text.lower()
    return sum(1 for kw in keywords if kw in text_lower)


def _build_headline(records: list[dict]) -> str:
    """Derive a headline from the highest-scoring records."""
    if not records:
        return "No significant intelligence activity detected."
    # Use the first high-confidence record text as basis
    top = sorted(records, key=lambda r: reading_order(r, 0.5), reverse=True)
    for r in top[:3]:
        text = r.get("content", r.get("pattern", r.get("theme", "")))
        if text and len(text) > 20:
            # Truncate to ~120 chars
            return text[:120].rstrip() + ("..." if len(text) > 120 else "")
    return "Multiple intelligence signals detected across sources."


def _build_summary(sections: list[BriefSection], total_records: int) -> str:
    """Executive summary: what the first items say, then what is not known.

    Rule-based, so it quotes the sections below it and judges nothing.
    """
    firsts = []
    for sec in sections:
        line = next((ln.lstrip("• ").strip() for ln in sec.body.splitlines() if ln.strip()), "")
        if line:
            firsts.append(f"{sec.title}: {line}")
    if not firsts:
        return f"No story to write from these {total_records} records: none matched a section of the brief."
    return "\n\n".join([
        "What happened: the first item in each section reads as follows. " + " | ".join(firsts[:3]),
        "What it means: not assessed. Fixed rules picked these items by topic and rank.",
        "What is uncertain: whether other sources confirm them. Open each source before writing from it.",
    ])


def _records_for_section(
    records: list[dict], keywords: list[str], max_items: int = 5
) -> tuple[list[str], list[str]]:
    """Return (body_lines, source_urls) for records matching keywords."""
    matching = []
    for rec in records:
        text = rec.get("content", rec.get("pattern", rec.get("theme", "")))
        if _score_text_for_topic(text, keywords) >= 1:
            matching.append(rec)

    matching.sort(
        key=lambda r: reading_order(r, 0.5),
        reverse=True,
    )
    lines: list[str] = []
    urls: list[str] = []
    ids: list[str] = []
    for rec in matching[:max_items]:
        text = rec.get("content", rec.get("pattern", ""))
        if text:
            lines.append(f"• {text[:200].rstrip()}")
        url = rec.get("url", rec.get("doc_url", ""))
        if url:
            urls.append(url)
        rid = rec.get("record_id", rec.get("signal_id", ""))
        if rid:
            ids.append(rid)
    return lines, urls, ids


def produce_brief(
    records: Sequence[dict],
    date: str | None = None,
) -> WorldBrief:
    """Produce a WorldBrief from a list of record dicts.

    Works with IntelligenceRecord, OSINTRecord, or any dict with a 'content' key.
    """
    records_list = list(records)
    if date is None:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    brief_id = WorldBrief.make_id(date)
    all_sources: list[str] = []
    sections: list[BriefSection] = []

    for section_title, keywords in _SECTION_TOPICS:
        lines, urls, ids = _records_for_section(records_list, keywords)
        all_sources.extend(urls)
        if lines:
            body = "\n".join(lines)
            sections.append(BriefSection(title=section_title, body=body, source_record_ids=ids))

    headline = _build_headline(records_list)
    summary = _build_summary(sections, len(records_list))
    confidence = min(1.0, len(records_list) / 20) if records_list else 0.0
    confidence = round(confidence, 3)

    return WorldBrief(
        brief_id=brief_id,
        date=date,
        headline=headline,
        summary=summary,
        sections=sections,
        sources=list(dict.fromkeys(all_sources))[:20],  # deduplicate, keep order
        confidence=confidence,
        produced_at=datetime.now(timezone.utc),
        metadata={"total_records_processed": len(records_list)},
    )
