# @domain:   intelligence
# @module:   investigation_verifier
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""Investigation Verifier.

Uses the three-tier LLM fallback client (Claude → Ollama → rule-based mock)
to assess the investigation hypothesis and produce an Outcome record.
Falls back gracefully on any error.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid

from spec1_core.schemas.models import Investigation, Outcome
from spec1_labels import (
    ANALYSIS_TIER_RULE_BASED,
    LLM_TIER_RULES,
    VERIF_CONFLICTED,
    VERIF_CORROBORATED,
    analysis_tier_for,
)

logger = logging.getLogger(__name__)

from spec1_core.llm import model_config

MODEL = model_config.DEFAULT_CLAUDE_MODEL
VALID_CLASSIFICATIONS = {
    VERIF_CORROBORATED, "ESCALATE", "INVESTIGATE", "MONITOR", VERIF_CONFLICTED, "ARCHIVE"
}

RULES_BACKENDS = (LLM_TIER_RULES, "mock", "tier3")  # the last two are old names

_SYSTEM_PROMPT = (
    "You are an intelligence analyst verifying a hypothesis. "
    "Respond with JSON only — no prose, no markdown fences. "
    'Schema: {"verified": bool, "confidence": float, "reasoning": str, '
    '"classification": "' + VERIF_CORROBORATED + '"|"ESCALATE"|"INVESTIGATE"|"MONITOR"|"' + VERIF_CONFLICTED + '"|"ARCHIVE"} '
    '"confidence" is how sure you are that the classification you chose is the right one, '
    "from 0.0 (a guess) to 1.0 (certain). It is not how true, credible or important the story "
    "is: if you are sure an item belongs in ARCHIVE, its confidence is high."
)


ARTICLE_CHARS = 2000


def _build_user_prompt(investigation: Investigation, article: str = "", source: str = "") -> str:
    lines: list[str] = []
    if article.strip():
        text = " ".join(article.split())
        if len(text) > ARTICLE_CHARS:
            text = text[:ARTICLE_CHARS].rsplit(" ", 1)[0] + " …"
        lines += [f"Article ({source or 'unknown source'}):", text, ""]
    lines += [
        f"Hypothesis: {investigation.hypothesis}",
        "",
        "Queries raised:",
    ]
    for q in investigation.queries:
        lines.append(f"  - {q}")
    lines.append("")
    lines.append("Sources to check:")
    for s in investigation.sources_to_check:
        lines.append(f"  - {s}")
    if investigation.analyst_leads:
        lines.append("")
        lines.append("Analyst leads:")
        for a in investigation.analyst_leads:
            lines.append(f"  - {a}")
    lines.append("")
    lines.append(
        "Based on the article (if given), hypothesis, queries, and sources, choose the classification. "
        "Return JSON only."
    )
    return "\n".join(lines)


def _fallback_outcome(llm_session: str | None = None, model_outage: bool = False) -> Outcome:
    return Outcome(
        outcome_id=f"out-{uuid.uuid4().hex[:12]}",
        classification="INVESTIGATE",
        confidence=0.0,
        evidence=["Fallback: API error or parse failure — manual review required."],
        analysis_tier=ANALYSIS_TIER_RULE_BASED,
        tier_used=LLM_TIER_RULES,
        llm_session=llm_session,
        model_outage=model_outage,
    )


_FIELD_PATTERNS = {
    "classification": re.compile(r'"classification"\s*:\s*"([A-Za-z_]+)"'),
    "verified": re.compile(r'"verified"\s*:\s*(true|false)', re.IGNORECASE),
    "confidence": re.compile(r'"confidence"\s*:\s*"?(\d*\.?\d+)'),
    # Non-greedy up to the quote that closes the value: the one followed by
    # another known key or the closing brace, so inner unescaped quotes survive.
    "reasoning": re.compile(
        r'"reasoning"\s*:\s*"(.*?)"\s*(?:,\s*"(?:classification|verified|confidence)"\s*:|\})',
        re.DOTALL,
    ),
}


def _regex_fields(raw: str) -> dict:
    """Pull verifier fields out of almost-JSON (e.g. unescaped quotes in reasoning).

    Returns {} unless a classification or confidence was found.
    """
    data: dict = {}
    for key, pattern in _FIELD_PATTERNS.items():
        m = pattern.search(raw)
        if not m:
            continue
        value = m.group(1)
        if key == "verified":
            data[key] = value.lower() == "true"
        elif key == "classification":
            data[key] = value.upper()
        else:
            data[key] = value
    if "classification" not in data and "confidence" not in data:
        return {}
    return data


def _extract_json(raw: str) -> dict:
    """Parse the reply as JSON, or the first {...} object in it.

    Small local models often add a sentence before or after the JSON, or leave
    quotes unescaped inside "reasoning"; the last resort is a per-field regex.
    """
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        start = raw.find("{")
        while start != -1:
            depth = 0
            for i in range(start, len(raw)):
                if raw[i] == "{":
                    depth += 1
                elif raw[i] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            data = json.loads(raw[start:i + 1])
                            if isinstance(data, dict):
                                return data
                        except json.JSONDecodeError:
                            pass
                        break
            start = raw.find("{", start + 1)
        data = _regex_fields(raw)
        if data:
            logger.warning("Verifier reply was not valid JSON; recovered fields by regex: %s",
                           sorted(data))
            return data
        raise exc


def verify_investigation(
    investigation: Investigation,
    article: str = "",
    source: str = "",
    use_llm: bool = True,
) -> Outcome:
    """Verify an investigation hypothesis via 3-tier LLM fallback. Never raises.

    ``article`` is the signal's cleaned text; without it the model sees only
    the templated hypothesis and can't do more than guess.

    ``use_llm=False`` is deterministic triage: the Tier 3 rules answer directly
    and no model is tried. Every Outcome carries ``analysis_tier`` —
    ``llm_verified`` only when a real model produced the classification.
    ``model_outage`` is set when the route has a model and none of them answered;
    a reply that arrived but could not be read is not an outage.
    """
    from spec1_core.llm import tier3_rules
    from spec1_core.llm.fallback_client import FallbackLLMClient, resolve_route

    tier = LLM_TIER_RULES
    model = None
    session = None
    dev_mode = os.environ.get("SPEC1_DEV_MODE", "").lower() == "true"
    expects_model = use_llm and any(b not in RULES_BACKENDS for b in resolve_route("analyze", dev_mode))
    try:
        prompt = _build_user_prompt(investigation, article, source)
        if use_llm:
            llm = FallbackLLMClient(task="analyze")
            session = getattr(llm, "session_id", None)
            raw = llm.complete(prompt=prompt, system=_SYSTEM_PROMPT)
            tier = getattr(llm, "get_active_tier", lambda: LLM_TIER_RULES)()
            model = getattr(llm, "get_active_model", lambda: None)()
        else:
            raw = tier3_rules.to_verifier_json(prompt)
        # Strip markdown fences that some tiers may include.
        if raw.startswith("```"):
            parts = raw.split("```")
            inner = parts[1] if len(parts) >= 2 else raw
            if "\n" in inner:
                tag, body = inner.split("\n", 1)
                raw = body.strip() if tag.strip().isalpha() else inner.strip()
            else:
                raw = inner.strip()
    except Exception as exc:
        logger.error("LLM fallback chain error: %s", exc)
        return _fallback_outcome(session, model_outage=expects_model and tier == LLM_TIER_RULES)

    outage = expects_model and tier == LLM_TIER_RULES
    try:
        data = _extract_json(raw)
        classification = data.get("classification", "INVESTIGATE")
        if classification not in VALID_CLASSIFICATIONS:
            classification = "INVESTIGATE"
        confidence = float(data.get("confidence", 0.0))
        confidence = round(min(max(confidence, 0.0), 1.0), 4)
        verified = bool(data.get("verified", False))
        reasoning = str(data.get("reasoning", ""))
        evidence = [
            f"LLM assessment: {reasoning}",
            f"Verified: {verified}",
            f"Confidence: {confidence}",
            f"Hypothesis: {investigation.hypothesis}",
        ]
        return Outcome(
            outcome_id=f"out-{uuid.uuid4().hex[:12]}",
            classification=classification,
            confidence=confidence,
            evidence=evidence,
            analysis_tier=analysis_tier_for(tier),
            tier_used=tier,
            model=model,
            llm_session=session,
            model_outage=outage,
        )
    except Exception as exc:
        logger.error("Failed to parse Claude response %r: %s", raw, exc)
        return _fallback_outcome(session, model_outage=outage)
