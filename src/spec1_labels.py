# @domain:   spec-1
# @module:   spec1_labels
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""Canonical label constants for SPEC-1.

All enum-like string values used across packages are defined here.
Every module should import from this file rather than hard-coding strings.
"""

# ── Source types ──────────────────────────────────────────────────────────────
SOURCE_RSS           = "RSS"
SOURCE_FARA          = "FARA"
SOURCE_CONGRESSIONAL = "CONGRESSIONAL"
SOURCE_NARRATIVE     = "NARRATIVE"

# ── Signal metadata keys ──────────────────────────────────────────────────────
# Set by the harvester when a feed entry carries no usable date; the scorer
# then scores velocity 0.0 so an undated item is never treated as fresh.
SIGNAL_DATE_MISSING_KEY = "date_missing"

# Listed in a gate decision's failed_gates when a standing roundup page (a link
# list or tracker, not one story) is held back. It is not a fifth gate.
BLOCKED_ROUNDUP = "roundup"

# ── Congressional record types ────────────────────────────────────────────────
RECORD_BILL       = "BILL"
RECORD_RESOLUTION = "RESOLUTION"
RECORD_HEARING    = "HEARING"
RECORD_AMENDMENT  = "AMENDMENT"

# ── Chamber ───────────────────────────────────────────────────────────────────
CHAMBER_HOUSE   = "HOUSE"
CHAMBER_SENATE  = "SENATE"
CHAMBER_UNKNOWN = "UNKNOWN"

# ── FARA registration status ──────────────────────────────────────────────────
FARA_STATUS_ACTIVE     = "ACTIVE"
FARA_STATUS_TERMINATED = "TERMINATED"

# ── Congressional bill status ─────────────────────────────────────────────────
CONGRESS_STATUS_INTRODUCED    = "INTRODUCED"
CONGRESS_STATUS_PASSED_HOUSE  = "PASSED_HOUSE"
CONGRESS_STATUS_PASSED_SENATE = "PASSED_SENATE"
CONGRESS_STATUS_ENACTED       = "ENACTED"
CONGRESS_STATUS_FAILED        = "FAILED"

# ── Narrative sentiment ───────────────────────────────────────────────────────
SENTIMENT_POSITIVE = "POSITIVE"
SENTIMENT_NEGATIVE = "NEGATIVE"
SENTIMENT_NEUTRAL  = "NEUTRAL"
SENTIMENT_MIXED    = "MIXED"

# ── Operator structured-output verdict ───────────────────────────────────────
OPERATOR_VERDICT_ESCALATE = "ESCALATE"
OPERATOR_VERDICT_ARCHIVE  = "ARCHIVE"
OPERATOR_VERDICT_HOLD     = "HOLD"

# ── Investigation outcome classification ──────────────────────────────────────
OUTCOME_CORROBORATED = "CORROBORATED"
OUTCOME_ESCALATE     = "ESCALATE"
OUTCOME_INVESTIGATE  = "INVESTIGATE"
OUTCOME_MONITOR      = "MONITOR"
OUTCOME_CONFLICTED   = "CONFLICTED"
OUTCOME_ARCHIVE      = "ARCHIVE"

# ── Data status (whether a record describes something real) ──────────────────
DATA_STATUS_LIVE   = "live"      # fetched from a real source
DATA_STATUS_SAMPLE = "sample"    # built-in demo data; never stored as live

# ── Lane run status (spec1_lanes) ─────────────────────────────────────────────
LANE_OK      = "ok"
LANE_PARTIAL = "partial"         # collected records, but something failed
LANE_NO_DATA = "no_data"         # ran cleanly and found nothing
LANE_FAILED  = "failed"

# ── Analysis tier (how a record's classification was produced) ──────────────
# llm_verified: a real model answered (local Ollama/OpenAI-compatible, or Claude).
# rule_based:   deterministic triage or the Tier 3 rule fallback. Never publishable.
ANALYSIS_TIER_LLM_VERIFIED = "llm_verified"
ANALYSIS_TIER_RULE_BASED   = "rule_based"
ANALYSIS_TIERS = (ANALYSIS_TIER_LLM_VERIFIED, ANALYSIS_TIER_RULE_BASED)
# Fallback-client tier names that count as a real model.
# claude_cli is Claude reached through `claude -p` on the operator's own plan.
LLM_TIER_CLAUDE_CLI = "claude_cli"
LLM_TIERS_REAL = frozenset({"claude", LLM_TIER_CLAUDE_CLI, "local", "ollama"})
# The deterministic Tier 3 rules backend. Older configs and logs call it
# "mock" or "tier3"; those names still mean this backend.
LLM_TIER_RULES = "rules"
LLM_TIER_RULES_ALIASES = frozenset({LLM_TIER_RULES, "mock", "tier3"})
# Who wrote a record's analysis_tier (intelligence_records.stamped_by).
STAMPED_BY_CYCLE    = "cycle"
STAMPED_BY_BACKFILL = "backfill"


def analysis_tier_for(tier_used: str | None) -> str:
    """The analysis_tier for a record, decided only by the backend that answered.

    Model output never decides this: a reply that says "llm_verified" counts
    for nothing unless a real model backend produced it.
    """
    return (ANALYSIS_TIER_LLM_VERIFIED if tier_used in LLM_TIERS_REAL
            else ANALYSIS_TIER_RULE_BASED)
# Where the text of a brief came from (recorded in briefs/*.meta.json).
BRIEF_SOURCE_MODEL        = "model"          # written by a model inside the cycle
BRIEF_SOURCE_RULES        = "rule_fallback"  # rule-based fallback brief
BRIEF_SOURCE_HAND_WRITTEN = "hand_written"   # written by hand (e.g. Claude in chat) from the handoff
# Sentence the rule-based fallback brief always carries; the publish guard refuses any brief containing it.
BRIEF_RULE_FALLBACK_NOTE = "Rule-based brief generated from cycle data"

# ── Cross-source verification classification ──────────────────────────────────
VERIF_CORROBORATED = "CORROBORATED"
VERIF_PARTIAL      = "PARTIAL"
VERIF_UNVERIFIED   = "UNVERIFIED"
VERIF_CONFLICTED   = "CONFLICTED"

# ── Psyop risk classification ─────────────────────────────────────────────────
PSYOP_HIGH_RISK   = "HIGH_RISK"
PSYOP_MEDIUM_RISK = "MEDIUM_RISK"
PSYOP_LOW_RISK    = "LOW_RISK"
PSYOP_CLEAN       = "CLEAN"

# The cycle scorer's label for a score under its own candidate threshold.
PSYOP_NOISE       = "NOISE"
# Its labels for a score at or over its thresholds. Stored as they are, but never
# sent to a brief: a pattern score confirms nothing. Briefs get BRIEF_PSYOP_WORDING.
PSYOP_CANDIDATE   = "PSYOP_CANDIDATE"
PSYOP_CONFIRMED   = "PSYOP_CONFIRMED"
BRIEF_PSYOP_WORDING = {
    PSYOP_CANDIDATE: "Pattern score above the review threshold",
    PSYOP_CONFIRMED: "Pattern score well above the review threshold; needs human review",
}

# ── Psyop pattern threat level ────────────────────────────────────────────────
THREAT_HIGH   = "HIGH"
THREAT_MEDIUM = "MEDIUM"
THREAT_LOW    = "LOW"

# ── Lead priority ─────────────────────────────────────────────────────────────
PRIORITY_CRITICAL = "CRITICAL"
PRIORITY_HIGH     = "HIGH"
PRIORITY_MEDIUM   = "MEDIUM"
PRIORITY_LOW      = "LOW"

# ── Lead category ─────────────────────────────────────────────────────────────
CATEGORY_MILITARY     = "MILITARY"
CATEGORY_CYBER        = "CYBER"
CATEGORY_GEOPOLITICAL = "GEOPOLITICAL"
CATEGORY_FARA         = "FARA"
CATEGORY_PSYOP        = "PSYOP"
CATEGORY_QUANT        = "QUANT"

# ── Legislative & Judicial Desk — source types ────────────────────────────────
SOURCE_JUDICIAL  = "JUDICIAL"
SOURCE_STATE_LEG = "STATE_LEG"

# ── Legislative & Judicial Desk — domain prefixes ─────────────────────────────
DOMAIN_CONGRESS_VOTE       = "congress.vote"
DOMAIN_CONGRESS_HEARING    = "congress.hearing"
DOMAIN_CONGRESS_SPONSOR    = "congress.sponsor"
DOMAIN_FARA_FILING         = "fara.filing"
DOMAIN_LDA_FILING          = "lda.filing"
DOMAIN_JUDICIAL_RULING     = "judicial.ruling"
DOMAIN_JUDICIAL_RECUSAL    = "judicial.recusal"
DOMAIN_JUDICIAL_DISCLOSURE = "judicial.disclosure"
DOMAIN_JUDICIAL_GIFT       = "judicial.gift"
DOMAIN_JUDICIAL_ENGAGEMENT = "judicial.speaking_engagement"
DOMAIN_STATE_LEG_BILL      = "state_leg.bill"
DOMAIN_STATE_LEG_VOTE      = "state_leg.vote"

# ── Disclosure regime ─────────────────────────────────────────────────────────
DISCLOSURE_FULL       = "FULL"
DISCLOSURE_PARTIAL    = "PARTIAL"
DISCLOSURE_NONE       = "NONE"
DISCLOSURE_GAP_MARKER = "DISCLOSURE GAP"

# ── Research Mode — dossier status ────────────────────────────────────────────
RESEARCH_STATUS_DRAFT     = "DRAFT"
RESEARCH_STATUS_FINAL     = "FINAL"
RESEARCH_GAP_MARKER       = "COLLECTION GAP"

# ── Research Mode — expansion rule tags ───────────────────────────────────────
EXPANSION_RULE_KEYWORD            = "keyword"
EXPANSION_RULE_ENTITY             = "entity"
EXPANSION_RULE_ALIAS              = "alias"
EXPANSION_RULE_SUBQUESTION        = "subquestion"
EXPANSION_RULE_KEYWORD_X_ENTITY   = "keyword_x_entity"
EXPANSION_RULE_KEYWORD_X_GEO      = "keyword_x_geography"
EXPANSION_RULE_ENTITY_X_GEO       = "entity_x_geography"

# ── Founder Brain — pattern categories ────────────────────────────────────────
FOUNDER_PATTERN_FAILURE      = "FAILURE"
FOUNDER_PATTERN_SUCCESS      = "SUCCESS"
FOUNDER_PATTERN_PIVOT        = "PIVOT"
FOUNDER_PATTERN_EXIT_SIGNAL  = "EXIT_SIGNAL"

# ── Founder Brain — conviction levels ─────────────────────────────────────────
FOUNDER_CONVICTION_HIGH   = "HIGH"
FOUNDER_CONVICTION_MEDIUM = "MEDIUM"
FOUNDER_CONVICTION_LOW    = "LOW"
FOUNDER_CONVICTION_NOISE  = "NOISE"

# ── Founder Brain — fire triage classifications ───────────────────────────────
FOUNDER_FIRE_IGNORE   = "IGNORE"
FOUNDER_FIRE_DELEGATE = "DELEGATE"
FOUNDER_FIRE_ATTACK   = "ATTACK"

# ── Type aliases ──────────────────────────────────────────────────────────────
from typing import Literal  # noqa: E402

PriorityT      = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
ThreatLevelT   = Literal["HIGH", "MEDIUM", "LOW"]
PsyopRiskT     = Literal["HIGH_RISK", "MEDIUM_RISK", "LOW_RISK", "CLEAN"]
VerificationT  = Literal["CORROBORATED", "PARTIAL", "UNVERIFIED", "CONFLICTED"]
ResearchStatusT = Literal["DRAFT", "FINAL"]
FounderConvictionT = Literal["HIGH", "MEDIUM", "LOW", "NOISE"]
FounderFireT       = Literal["IGNORE", "DELEGATE", "ATTACK"]
FounderPatternT    = Literal["FAILURE", "SUCCESS", "PIVOT", "EXIT_SIGNAL"]


def is_valid_priority(value: str) -> bool:
    return value in {PRIORITY_CRITICAL, PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW}


def is_valid_threat_level(value: str) -> bool:
    return value in {THREAT_HIGH, THREAT_MEDIUM, THREAT_LOW}


def is_valid_psyop_risk(value: str) -> bool:
    return value in {PSYOP_HIGH_RISK, PSYOP_MEDIUM_RISK, PSYOP_LOW_RISK, PSYOP_CLEAN}


def is_valid_verification(value: str) -> bool:
    return value in {VERIF_CORROBORATED, VERIF_PARTIAL, VERIF_UNVERIFIED, VERIF_CONFLICTED}


def is_valid_research_status(value: str) -> bool:
    return value in {RESEARCH_STATUS_DRAFT, RESEARCH_STATUS_FINAL}
