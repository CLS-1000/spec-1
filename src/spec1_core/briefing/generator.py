# @domain:   publisher
# @module:   briefing_generator
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core/schemas

"""Daily intelligence brief generator.

Local-first: the brief is written by the local model on the Ollama server,
then Claude Sonnet if Ollama is unavailable, then a rule-based raw-stats brief
if both fail — never crashes the cycle.
"""

import os
try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv()

import logging
import re
from datetime import datetime, timedelta, timezone


from spec1_labels import BRIEF_PSYOP_WORDING, BRIEF_RULE_FALLBACK_NOTE, LLM_TIER_CLAUDE_CLI, VERIF_CORROBORATED
from spec1_core.briefing.templates import (
    RULE_LEAD_PROMPT_TEMPLATE,
    TANGIBLE_GEO_SYSTEM_PROMPT,
    TANGIBLE_GEO_USER_PROMPT_TEMPLATE,
    TANGIBLE_LEG_SYSTEM_PROMPT,
    TANGIBLE_LEG_USER_PROMPT_TEMPLATE,
    TANGIBLE_SYSTEM_PROMPT,
    TANGIBLE_USER_PROMPT_TEMPLATE,
)
from spec1_core.config.calibration import SIGNAL_EXCERPT_CHARS
from spec1_core.intelligence.ranking import is_archived, reading_order

try:
    from zoneinfo import ZoneInfo
    _PT_ZONE: object = ZoneInfo("America/Los_Angeles")
except Exception:
    _PT_ZONE = timezone(timedelta(hours=-7))

logger = logging.getLogger(__name__)

from spec1_core.intelligence.store import spec1_home
from spec1_core.llm import model_config

MODEL = model_config.DEFAULT_CLAUDE_WRITER_MODEL
MAX_TOKENS = 4000

# Sources that map to Cyber / Info Ops domain
_CYBER_SOURCES = {
    "cipher_brief", "just_security", "lawfare",
    "cyberscoop", "recordedfuture", "krebs",
}

# Sources that map to Geopolitics domain
_GEO_SOURCES = {
    "war_on_the_rocks", "rand", "atlantic_council",
    "defense_one", "foreign_affairs", "bellingcat",
}


def _classify_domain(record: dict) -> str:
    """Return 'cyber' or 'geo' based on signal source."""
    src = str(record.get("signal_source", "")).lower()
    if src in _CYBER_SOURCES:
        return "cyber"
    return "geo"


def _format_record(record: dict) -> str:
    """Format a single record for the prompt — readable, not raw JSON."""
    source = record.get("signal_source", record.get("source", "unknown"))
    pattern = record.get("pattern", "—")
    classification = record.get("outcome_classification", record.get("classification", "—"))
    scores = [f"check_confidence={_record_conf(record):.2f}"]
    if record.get("outcome_confidence") is not None and record.get("confidence") is not None:
        scores.append(f"blended_score={float(record['confidence']):.2f}")
    url = record.get("signal_url", "")
    url_str = f" | {url}" if url else ""
    # The priority word is left out: its "ELEVATED" is a gate-score band, not the
    # check's CORROBORATED/ESCALATE, which is what the brief calls elevated.
    gate_score = record.get("opportunity_score")
    gate_str = f" | gate_score={float(gate_score):.2f}" if gate_score is not None else ""
    published = str(record.get("signal_published_at") or "")[:10]
    published_str = f" | published={published}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", published) else ""
    line = (
        f"{source.upper()} | {pattern} | "
        f"{' | '.join(scores)} | classification={classification}{gate_str}{published_str}{url_str}"
    )
    excerpt = str(record.get("signal_excerpt") or "").strip()
    reasoning = str(record.get("llm_reasoning") or "").strip()
    if excerpt:
        cut = " … (cut off here)" if len(excerpt) >= SIGNAL_EXCERPT_CHARS - 1 else ""
        line += f"\n    Excerpt: {excerpt}{cut}"
    if reasoning:
        line += f"\n    Model assessment: {reasoning}"
    return line


def _build_prompt(records: list[dict], cycle_stats: dict, mode: str = "standard") -> str:
    """Build the filled prompt template string for the given mode."""
    elevated = [
        r for r in records
        if r.get("outcome_classification", r.get("classification", "")) in (VERIF_CORROBORATED, "ESCALATE")
    ]
    remaining = [r for r in records if r not in elevated]
    standard_top10 = sorted(remaining, key=reading_order, reverse=True)[:10]

    geo_count = sum(1 for r in records if _classify_domain(r) == "geo")
    cyber_count = sum(1 for r in records if _classify_domain(r) == "cyber")

    elevated_block = (
        "\n".join(_format_record(r) for r in elevated)
        if elevated else "(none)"
    )
    standard_block = (
        "\n".join(_format_record(r) for r in standard_top10)
        if standard_top10 else "(none)"
    )

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pt_now = datetime.now(_PT_ZONE)
    date_long = pt_now.strftime("%A, %d %B %Y")
    time_pt = pt_now.strftime("%H:%M")
    window_start = pt_now.strftime("%Y-%m-%d %H:%M")
    window_end = (pt_now + timedelta(hours=48)).strftime("%Y-%m-%d %H:%M")
    _doms = []
    if geo_count > 0:
        _doms.append("Geopolitics")
    if cyber_count > 0:
        _doms.append("Cyber · Info Ops")
    active_domains = " · ".join(_doms) if _doms else "—"
    issue_number = cycle_stats.get("issue_number", "—")

    # Format evidence chains for the template
    raw_chains: list[dict] = cycle_stats.get("psyop_evidence_chains", [])
    if raw_chains:
        chain_blocks = []
        for ec in raw_chains:
            sources_str = ", ".join(
                m.get("source", "") for m in ec.get("source_metadata", [])
            ) or "—"
            excerpts = ec.get("raw_excerpts", [])
            excerpts_str = " | ".join(
                f"[{x.get('source', '')}] {x.get('text_snippet', '')[:200]}"
                for x in excerpts[:3]
            ) or "—"
            xrefs = ec.get("cross_references", [])
            xrefs_str = ", ".join(xrefs[:5]) or "none"
            block = (
                f"  Pattern: {ec.get('pattern_name', '—')} | "
                f"Confidence: {ec.get('confidence', 0.0):.2f}\n"
                f"  Summary: {ec.get('summary', '—')}\n"
                f"  Sources: {sources_str}\n"
                f"  Excerpts: {excerpts_str}\n"
                f"  Cross-references: {xrefs_str}"
            )
            chain_blocks.append(block)
        evidence_chains_str = "\n\n".join(chain_blocks)
    else:
        evidence_chains_str = "(none)"

    lane_records, psyop_measurement = _lane_blocks(cycle_stats) if mode == "standard" else ("", "")

    if mode == "geopolitics":
        tmpl = _tangible_part(TANGIBLE_GEO_USER_PROMPT_TEMPLATE, "tangible_geopolitics_user_prompt_template.md")
    elif mode == "legislative":
        tmpl = _tangible_part(TANGIBLE_LEG_USER_PROMPT_TEMPLATE, "tangible_legislative_user_prompt_template.md")
    else:
        tmpl = _tangible_part(TANGIBLE_USER_PROMPT_TEMPLATE, "tangible_brief_user_prompt_template.md")

    return tmpl.format(
        run_id=cycle_stats.get("run_id", "—"),
        timestamp=cycle_stats.get("finished_at", cycle_stats.get("timestamp", "—")),
        signal_count=cycle_stats.get("signals_harvested", cycle_stats.get("signal_count", 0)),
        opportunity_count=cycle_stats.get("opportunities_found", 0),
        record_count=cycle_stats.get("records_stored", cycle_stats.get("record_count", len(records))),
        elevated_count=len(elevated),
        elevated_records=elevated_block,
        standard_records=standard_block,
        geo_count=geo_count,
        cyber_count=cyber_count,
        date=date_str,
        date_long=date_long,
        time_pt=time_pt,
        window_start=window_start,
        window_end=window_end,
        active_domains=active_domains,
        issue_number=issue_number,
        psyop_classification=_psyop_wording(cycle_stats),
        psyop_score=cycle_stats.get("psyop_score", "—"),
        psyop_patterns_fired=cycle_stats.get("psyop_patterns_fired", []),
        evidence_count=len(raw_chains),
        evidence_chains=evidence_chains_str,
        lane_records=lane_records,
        psyop_measurement=psyop_measurement,
    )


def _psyop_wording(cycle_stats: dict) -> str:
    """The scorer's label in the words a brief may use. Other values pass through."""
    label = cycle_stats.get("psyop_classification", "—")
    return BRIEF_PSYOP_WORDING.get(label, label)


def _lane_blocks(cycle_stats: dict) -> tuple[str, str]:
    """The other lanes' new records and the psyop measurement, as prompt text. Never raises.

    Records how many new records each lane brought in ``cycle_stats["brief_lanes"]``.
    """
    from spec1_core.briefing.lane_digest import (
        collect_lane_digest,
        format_lane_digest,
        format_psyop_measurement,
    )

    try:
        digest = collect_lane_digest()
        cycle_stats["brief_lanes"] = {name: entry["total_new"] for name, entry in digest.items()}
        lanes_text = format_lane_digest(digest)
    except Exception as exc:
        logger.warning("Lane digest for the brief failed: %s", exc)
        lanes_text = f"(lanes could not be read this run: {type(exc).__name__})"
    return lanes_text, format_psyop_measurement(cycle_stats)


def _record_conf(record: dict) -> float:
    """How sure the check is of its label. ``confidence`` on a stored record is a
    blend with source and analyst weights, so it is only the fallback."""
    value = record.get("outcome_confidence")
    if value is None:
        value = record.get("confidence", 0.0)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _record_summary(record: dict, limit: int = 160) -> str:
    """One-line human-readable summary of a record's pattern text."""
    text = str(record.get("pattern", "—")).split(" | gates=")[0]
    text = " ".join(re.sub(r"^\s*\[[A-Z]+\]\s*", "", text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _record_opening(record: dict, limit: int = 160) -> str:
    """What the item says, in the publisher's words: its title, or the opening of its excerpt.

    ``pattern`` is a sentence SPEC-1 builds from keywords and cuts at 80
    characters, so it is only used when a record holds no text of its own.
    """
    title = " ".join(str(record.get("signal_title") or record.get("title") or "").split())
    excerpt = " ".join(str(record.get("signal_excerpt") or "").split())
    text = title or excerpt
    if not text:
        return _record_summary(record, limit)
    if len(text) <= limit:
        return text
    # End on a sentence when one closes in range ("U.S." does not), else on a whole word.
    ends = [m.end() for m in re.finditer(r"(?:(?<![A-Z.])\.|[?!])[\"'”’)]?(?=\s)", text[:limit])]
    if ends and ends[-1] >= 40:
        return text[: ends[-1]]
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _published(record: dict) -> str:
    """The day the item ran, or "" when the record holds no usable date."""
    day = str(record.get("signal_published_at") or record.get("published_at") or "")[:10]
    return day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""


def _source_name(record: dict) -> str:
    return str(record.get("signal_source") or "unknown").replace("_", " ").upper()


def _fallback_summary(lead_pool: list[dict]) -> list[str]:
    """The four summary lines, from the leads below them. Rules can quote; they cannot judge."""
    if not lead_pool:
        return ["No story to write from this run: nothing in it is worth a lead."]
    items = "; ".join(
        f"“{_record_opening(r)}” ({_source_name(r)}{', ' + _published(r) if _published(r) else ''})"
        for r in lead_pool
    )
    return [
        f"**What happened:** The items to read first, in their publishers' words: {items}.",
        "",
        "**What it means:** Not assessed. No model read these items together, and fixed rules cannot judge meaning.",
        "",
        "**What is uncertain:** Whether other sources confirm them. SPEC-1 holds only the opening of each "
        "item, and the dates are when the items ran, not when the events happened.",
        "",
        f"**Where to start:** The first lead below, from {_source_name(lead_pool[0])}. It ranks first by its "
        "check result, not by news value, so read it before choosing it.",
    ]


def _fallback_lead(record: dict) -> list[str]:
    """One lead with everything the rules can fill in, and a prompt to do the rest."""
    title = _record_opening(record, 120)
    link = record.get("signal_url") or "no link stored"
    conf = _record_conf(record)
    question = "What does this item report as fact, and which record or second source confirms it?"
    lines = [
        "",
        f"**LEAD: [{title}]**",
        f"Signal: {_source_name(record)}, published {_published(record) or 'date not stored'}, "
        f"check confidence {conf:.2f}",
        f"The question: {question}",
        "Who to call: The author, then the people and agencies the full article names.",
        f"Documents to request: The records the article cites. Start from {link}",
        "Window: Not assessed. Check that the story is still open before you pitch it.",
        f"Confidence: {'HIGH' if conf >= 0.7 else 'MEDIUM' if conf >= 0.4 else 'LOW'} "
        "(in the check's label, not in the story)",
    ]
    if RULE_LEAD_PROMPT_TEMPLATE.strip():
        excerpt = " ".join(str(record.get("signal_excerpt") or "").split())
        lines += ["", RULE_LEAD_PROMPT_TEMPLATE.strip().format(
            title=title, source=_source_name(record), published=_published(record) or "on a date not stored",
            link=link, excerpt=f"“{excerpt}”" if excerpt else "none stored; open the link.", question=question,
        )]
    return lines


def _fallback_brief(
    cycle_stats: dict,
    records: list[dict] | None = None,
    reason: str = "API key not configured",
) -> str:
    """Rule-based brief in the canonical layout. No LLM required.

    Marks ``cycle_stats["brief_fallback"] = True`` so the caller (and the
    publish guard) know this brief is rule-based, not model output.
    """
    cycle_stats["brief_fallback"] = True
    records = records or []
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    run_id = cycle_stats.get("run_id", "—")
    harvested = cycle_stats.get("signals_harvested", 0)
    opportunities = cycle_stats.get("opportunities_found", 0)
    stored = cycle_stats.get("records_stored", 0)
    errors = cycle_stats.get("errors", [])
    finished = cycle_stats.get("finished_at", "—")

    elevated = [
        r for r in records
        if r.get("outcome_classification", r.get("classification", "")) in (VERIF_CORROBORATED, "ESCALATE")
    ]
    remaining = sorted(
        (r for r in records if r not in elevated), key=reading_order, reverse=True
    )
    geo = [r for r in remaining if _classify_domain(r) == "geo"][:5]
    cyber = [r for r in remaining if _classify_domain(r) == "cyber"][:5]

    lead_pool = [r for r in sorted(elevated, key=_record_conf, reverse=True) + remaining if not is_archived(r)][:3]

    def _bullet(r: dict) -> str:
        url = r.get("signal_url", "")
        url_str = f" <{url}>" if url else ""
        return (
            f"- **{_source_name(r)}** — {_record_opening(r)} "
            f"(confidence {_record_conf(r):.2f}){url_str}"
        )

    lines = [
        f"## [SPEC-1 DAILY BRIEF — {date_str}]",
        "",
        f"*AI brief unavailable — {reason}. {BRIEF_RULE_FALLBACK_NOTE}.*",
        "",
        "### [Executive Summary]",
        *_fallback_summary(lead_pool),
        "",
        "### [Elevated Signals]",
    ]
    if elevated:
        lines += [_bullet(r) for r in sorted(elevated, key=_record_conf, reverse=True)]
    else:
        lines.append("No signals cleared the elevated threshold this cycle.")

    lines += ["", "### [Domain Briefings]", "", "**[Geopolitics]**"]
    lines += [_bullet(r) for r in geo] or ["No geopolitics signals this cycle."]
    lines += ["", "**[Cyber / Info Ops]**"]
    lines += [_bullet(r) for r in cyber] or ["No cyber / info-ops signals this cycle."]

    patterns = cycle_stats.get("psyop_patterns_fired", [])
    chains = cycle_stats.get("psyop_evidence_chains", [])
    lines += ["", "**[Psyop / Narrative Analysis]**"]
    if chains:
        for ec in chains:
            lines.append(
                f"- {ec.get('pattern_name', '—')} "
                f"(confidence {float(ec.get('confidence', 0.0)):.2f}): {ec.get('summary', '—')}"
            )
    else:
        lines.append("No psyop patterns detected this cycle.")

    lines += ["", "### [Story Leads]"]
    for r in lead_pool:
        lines += _fallback_lead(r)
    if not lead_pool:
        lines.append("No leads this cycle.")

    lines += ["", "### [Watch List — Tomorrow]"]
    lines += [f"- {_source_name(r)}: any follow-up to “{_record_opening(r, 100)}”" for r in lead_pool] \
        or ["- Nothing to monitor."]

    lines += [
        "",
        "### [Psyop Assessment]",
        f"Classification: {_psyop_wording(cycle_stats)} · "
        f"Score: {cycle_stats.get('psyop_score', '—')} · "
        f"Patterns fired: {', '.join(patterns) if patterns else 'none'}",
        "",
        "### [Signal Notes]",
        f"Run {run_id}, completed {finished}. {harvested} signals harvested, {opportunities} cleared all four "
        f"gates, {stored} records stored, {len(elevated)} elevated (CORROBORATED or ESCALATE).",
        "",
    ]
    if errors:
        lines.append(f"**Harvest errors ({len(errors)}):**")
        lines += [f"  - {e}" for e in errors]
    else:
        lines.append("No harvest errors this cycle.")
    return "\n".join(lines)


def build_brief_prompts(records: list[dict], cycle_stats: dict, mode: str = "standard") -> tuple[str, str]:
    """(system prompt, filled user prompt) for a run — exactly what the API would get."""
    if mode == "geopolitics":
        sys_prompt = _tangible_part(TANGIBLE_GEO_SYSTEM_PROMPT, "tangible_geopolitics_system_prompt.md")
    elif mode == "legislative":
        sys_prompt = _tangible_part(TANGIBLE_LEG_SYSTEM_PROMPT, "tangible_legislative_system_prompt.md")
    else:
        sys_prompt = _tangible_part(TANGIBLE_SYSTEM_PROMPT, "tangible_brief_system_prompt.md")
    return sys_prompt, _build_prompt(records, cycle_stats, mode=mode)


def _tangible_part(text: str, filename: str) -> str:
    """Return a Tangible prompt file's text, or raise if it did not load.

    Every brief (standard and desks) follows the Tangible shape. With the file missing there is no
    format to follow, so the prompt build fails and the caller writes the
    rule-based brief, which is marked as not written by a model.
    """
    if not text.strip():
        raise RuntimeError(f"Tangible prompt file core/prompts/{filename} is missing or empty")
    return text


def handoff_doc(records: list[dict], cycle_stats: dict, mode: str = "standard") -> str:
    """One file to hand to Claude by hand (chat, not API) to write the brief.

    Contains the same system and user prompt the API path sends, so a brief
    written from it follows the same house rules. No API key needed.
    """
    sys_prompt, user_prompt = build_brief_prompts(records, cycle_stats, mode=mode)
    run_id = cycle_stats.get("run_id", "unknown")
    return (
        f"# SPEC-1 brief handoff — {run_id}\n\n"
        f"Records: {len(records)} · Mode: {mode} · "
        f"Analysis tier: {cycle_stats.get('records_tier', 'unknown')} "
        f"{cycle_stats.get('analysis_tiers', {})}\n\n"
        "If the tier is rule_based, these records were not checked by a model: "
        "do not write a publishable brief from them.\n\n"
        "How to use: give this whole file to Claude and ask for the brief. "
        "Section 1 is the standing instruction set; section 2 is this run's data.\n\n"
        "---\n\n"
        f"## 1. Instructions\n\n{sys_prompt.strip()}\n\n"
        "---\n\n"
        f"## 2. This run\n\n{user_prompt.strip()}\n"
        + "\nThe Story Leads use the LEAD block the instructions in section 1 set.\n"
    )


def _require_content(brief: str, backend: str) -> None:
    """Raise if *brief* is below the content floor, so the caller falls through a tier."""
    from spec1_core.briefing.writer import BRIEF_MIN_WORDS, brief_content_words

    words = brief_content_words(brief)
    if words < BRIEF_MIN_WORDS:
        raise ValueError(f"{backend} returned a degenerate brief ({words} words, minimum {BRIEF_MIN_WORDS})")


def generate_brief(records: list[dict], cycle_stats: dict, mode: str = "standard") -> tuple[str, str]:
    """Generate the daily intelligence brief: Claude on the operator's plan, then
    the local model, then the Claude API, then rules.

    Claude on the plan (``claude -p``) goes first by the operator's rule
    (2026-12-23); a brief route without ``claude_cli``
    (``SPEC1_LLM_ROUTE_BRIEF=local,rules``) skips it.
    ``cycle_stats["brief_backend"]`` records which model wrote it ("claude_cli",
    "local" or "claude"); the rule-based path sets ``brief_fallback`` instead.

    Returns a (brief, prompts_text) tuple where *brief* is the generated
    markdown and *prompts_text* is the full prompts payload (system + user)
    that was sent to the model.  On any failure the brief is a fallback
    string; prompts_text is still populated when available.
    Never raises.

    mode: "standard" (default SPEC-1 brief), "geopolitics" (Geopolitics & Policy Desk),
          or "legislative" (Legislative & Judicial Desk). Every mode follows the
          Tangible shape: core/prompts/tangible_brief_system_prompt.md for the
          standard brief, and the tangible_geopolitics_* / tangible_legislative_*
          files adapted to each desk's scope.
          Legislative mode is triggered by cls_legislative when that module
          feeds into the brief pipeline. Not yet auto-triggered by cycle.py.
    """
    # Failure-first: with nothing past the gates there is nothing to synthesise.
    # Never hand a model an empty record set — write the explicit empty brief.
    if not records:
        from spec1_core.intelligence.verify_queue import waiting_note

        reason = waiting_note(cycle_stats).rstrip(".") or "no records cleared the gates this cycle"
        return _fallback_brief(cycle_stats, [], reason=reason), ""

    try:
        sys_prompt, user_prompt = build_brief_prompts(records, cycle_stats, mode=mode)
        prompts_text = f"## SYSTEM PROMPT\n\n{sys_prompt.strip()}\n\n---\n\n## USER PROMPT\n\n{user_prompt.strip()}\n"
    except Exception as exc:
        logger.error("Brief prompt build failed: %s", exc)
        return _fallback_brief(cycle_stats, records, reason="prompt build failed"), ""

    # Tier 0: Claude on the operator's own plan, the default writer.
    from spec1_core.llm.fallback_client import FallbackLLMClient, LocalTier3Client, resolve_route

    if LLM_TIER_CLAUDE_CLI in resolve_route("brief"):
        try:
            writer_model = model_config.load(spec1_home()).claude_writer_model
            brief = FallbackLLMClient(task="brief").complete_with(
                LLM_TIER_CLAUDE_CLI, user_prompt, system=sys_prompt, model=writer_model)
            _require_content(brief, "Claude on the plan")
            cycle_stats["brief_backend"] = LLM_TIER_CLAUDE_CLI
            logger.info("Brief generated via claude -p (mode=%s) — %d words", mode, len(brief.split()))
            return brief, prompts_text
        except Exception as exc:
            print(f"[briefing] Claude on the plan unavailable: {type(exc).__name__}: {exc}")
            logger.warning("claude -p brief generation failed: %s", exc)

    # Tier 1: the local model via Ollama.
    try:

        brief = LocalTier3Client().chat(user_prompt, system_prompt=sys_prompt)
        _require_content(brief, "local model")
        cycle_stats["brief_backend"] = "local"
        logger.info("Brief generated via local model (mode=%s) — %d words", mode, len(brief.split()))
        return brief, prompts_text
    except Exception as exc:
        print(f"[briefing] Local model unavailable: {type(exc).__name__}: {exc}")
        logger.warning("Local brief generation failed: %s", exc)

    # Tier 2: Anthropic Claude.
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip().lstrip('\ufeff')
    if not api_key:
        print("[briefing] ANTHROPIC_API_KEY not set in environment — returning fallback brief")
        logger.warning("ANTHROPIC_API_KEY not set — returning fallback brief")
        return _fallback_brief(
            cycle_stats, records, reason="local model unavailable and API key not configured"
        ), prompts_text

    try:
        import anthropic  # only needed when Claude is called from here

        client = anthropic.Anthropic(api_key=api_key)
        writer_model = model_config.load(spec1_home()).claude_writer_model
        message = client.messages.create(
            model=writer_model,
            max_tokens=MAX_TOKENS,
            system=sys_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        brief = message.content[0].text.strip()
        _require_content(brief, "Claude")
        cycle_stats["brief_backend"] = "claude"
        logger.info("Brief generated via Claude (mode=%s) — %d words", mode, len(brief.split()))
        return brief, prompts_text
    except Exception as exc:
        print(f"[briefing] API call failed: {type(exc).__name__}: {exc}")
        logger.error("Brief generation failed: %s", exc)
        return _fallback_brief(
            cycle_stats, records, reason="local model unavailable and API call failed"
        ), prompts_text
