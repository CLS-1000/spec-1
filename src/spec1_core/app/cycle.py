# @domain:   publisher
# @module:   app_cycle
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""SPEC-1 Full Pipeline Cycle.

Implements and runs the full loop:
  RSS fetch → parse → score (4 gates) → investigation → verify → intelligence → JSONL store

Usage:
    python -m spec1_core.app.cycle                 # full cycle (local model / Claude analysis)
    python -m spec1_core.app.cycle --triage-only   # harvest + 4 gates + deterministic triage

Every stored record carries ``analysis_tier``: ``llm_verified`` only when a
real model produced its classification, ``rule_based`` otherwise. Triage-only
runs (GitHub Actions) never call a model and never write a brief, handoff or
publication PDF, so rule-based output can't be mistaken for analysis.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
load_dotenv(encoding="utf-8-sig")  # utf-8-sig strips PowerShell BOM if present


from spec1_core.config.calibration import SIGNAL_EXCERPT_CHARS
from spec1_core.core.ids import run_id as new_run_id
from spec1_core.core.logging_utils import configure_root, get_logger
from spec1_core.schemas.models import (
    Opportunity,
    ParsedSignal,
    Signal,
)
from spec1_core.signal.harvester import harvest_all, DEFAULT_FEEDS
from spec1_core.signal.parser import parse_signal
from spec1_core.signal.scorer import evaluate_gates, score_signal
from spec1_core.signal.gate_log import (
    GateDecisionLog,
    build_decision,
    default_gate_log_path,
)
from spec1_core.investigation.generator import generate_investigation
from spec1_core.investigation.verifier import verify_investigation
from spec1_core.intelligence.analyzer import analyze
from spec1_core.intelligence.store import JsonlStore, resolve_db_path, resolve_store_path
from spec1_core.intelligence.verify_queue import (
    QueuedSignal,
    VerifyQueue,
    verify_queue_path,
    waiting_note,
)
from spec1_labels import ANALYSIS_TIER_LLM_VERIFIED, ANALYSIS_TIER_RULE_BASED, STAMPED_BY_CYCLE
# Model checks per full run. A 3B model on a laptop takes about 10-20 seconds per
# item, so 40 is roughly 7-13 minutes however many feeds are harvested.
DEFAULT_MAX_VERIFY = 40

try:
    from cls_db.dual_write import make_dual_writer as _make_dual_writer
    _DUAL_WRITE_AVAILABLE = True
except ImportError:
    _DUAL_WRITE_AVAILABLE = False

configure_root()
logger = get_logger(__name__)

DEFAULT_STORE_PATH = resolve_store_path()
LEGISLATIVE_STORE_PATH = resolve_store_path(filename="spec1_legislative.jsonl")
DESK_STANDARD = "standard"
DESK_LEGISLATIVE = "legislative"
DESKS = (DESK_STANDARD, DESK_LEGISLATIVE)

# Module-level state updated after every completed cycle — read by API routes.
last_run_state: dict = {
    "run_id": None,
    "timestamp": None,
    "signal_count": 0,
    "record_count": 0,
}


def _for_screen(key: str, value: object) -> object:
    """A run-summary value fit to print. Evidence chains hold every article's excerpt."""
    if key != "psyop_evidence_chains" or not isinstance(value, list):
        return value
    return "; ".join(
        f"{c.get('pattern_name', '?')} ({len(c.get('supporting_signals') or []):,} signals, "
        f"{len(c.get('source_metadata') or [])} sources)"
        for c in value
    ) or "none"


def _build_psyop_signal(
    signals: list[Signal],
    parsed_signals: list[ParsedSignal],
) -> dict:
    """Aggregate harvested signals into a psyop signal dict for scoring.

    Args:
        signals: List of Signal objects.
        parsed_signals: List of ParsedSignal objects.

    Returns:
        Dict with psyop signal structure for scoring.
    """
    # topic: most common keyword across parsed signals
    all_keywords = []
    for ps in parsed_signals:
        all_keywords.extend(ps.keywords)
    topic = max(set(all_keywords), key=all_keywords.count) if all_keywords else "unknown"

    # entities: deduplicated union of entities
    entities = list(set().union(*(ps.entities for ps in parsed_signals)))

    # sources: unique source names
    sources = list(set(sig.source for sig in signals))

    # narrative_markets: same as sources (each feed = one media market)
    narrative_markets = sources

    # fara_matches: [] — hook for future FARA integration
    fara_matches = []

    # legislation_matches: [] — hook for future legislation integration
    legislation_matches = []

    # consensus_velocity: average signal velocity
    velocities = [sig.velocity for sig in signals]
    consensus_velocity = sum(velocities) / len(velocities) if velocities else 0.0

    # origin_traceable: True (RSS sources are traceable by default)
    origin_traceable = True

    # signals_data: per-signal details for evidence chain construction
    signals_data = [
        {
            "signal_id": sig.signal_id,
            "source": sig.source,
            "text": sig.text[:280] if sig.text else "",
            "url": sig.url or "",
            "published_at": sig.published_at.isoformat() if sig.published_at else "",
        }
        for sig in signals
    ]

    return {
        "topic": topic,
        "entities": entities,
        "sources": sources,
        "fara_matches": fara_matches,
        "legislation_matches": legislation_matches,
        "narrative_markets": narrative_markets,
        "consensus_velocity": consensus_velocity,
        "origin_traceable": origin_traceable,
        "signals_data": signals_data,
    }


import hashlib as _hashlib
from importlib.metadata import PackageNotFoundError as _PackageNotFoundError, version as _pkg_version

SPEC1_RECORD_SCHEMA_VERSION = 2
try:
    _HARVESTER_VERSION = _pkg_version("spec1-core")
except _PackageNotFoundError:
    _HARVESTER_VERSION = "0.8.0"


def build_record_dict(record, *, sig, ps, opp, inv, outcome, run_id: str, environment: str) -> dict:
    """The stored form of one analyzed signal — shared by every desk."""
    raw_sha256 = _hashlib.sha256((sig.text or "").encode("utf-8")).hexdigest()
    published_at = (
        sig.published_at.isoformat()
        if isinstance(sig.published_at, datetime)
        else str(sig.published_at)
    )
    return {
        **record.to_dict(),
        "schema_version": SPEC1_RECORD_SCHEMA_VERSION,
        "harvester_version": _HARVESTER_VERSION,
        "raw_sha256": raw_sha256,
        "run_id": run_id,
        "signal_id": sig.signal_id,
        "signal_source": sig.source,
        "source_type": sig.source_type,
        "signal_url": sig.url,
        "signal_published_at": published_at,
        # JSONL only: the SQLite table has no column for it, and the writer skips it.
        "signal_title": str((getattr(sig, "metadata", None) or {}).get("title") or ""),
        "environment": environment,
        "opportunity_id": opp.opportunity_id,
        "opportunity_score": opp.score,
        "opportunity_priority": opp.priority,
        "gate_results": opp.gate_results,
        "investigation_id": inv.investigation_id,
        "hypothesis": inv.hypothesis,
        "outcome_classification": outcome.classification,
        "outcome_confidence": outcome.confidence,
        "signal_excerpt": " ".join(ps.cleaned_text.split())[:SIGNAL_EXCERPT_CHARS],
        "llm_reasoning": next(
            (e.split(":", 1)[1].strip()[:400] for e in outcome.evidence
             if e.startswith("LLM assessment:")), ""),
        "analysis_tier": outcome.analysis_tier,
        # Provenance (migration 013): which backend and model produced the
        # classification, the client session that ties it to
        # logs/llm_fallback.jsonl, and that the cycle (not a backfill) stamped it.
        "tier_used": getattr(outcome, "tier_used", None),
        "model": getattr(outcome, "model", None),
        "llm_session": getattr(outcome, "llm_session", None),
        "stamped_by": STAMPED_BY_CYCLE,
    }


def make_store(store_path: Path):
    """Dual-write store (JSONL + SQLite intelligence_records), or JSONL only."""
    if _DUAL_WRITE_AVAILABLE:
        return _make_dual_writer(
            jsonl_path=store_path,
            db_path=resolve_db_path(store_path=store_path),
            table="intelligence_records",
            pk_field="record_id",
        )
    return JsonlStore(store_path)


def resolve_max_verify(value: Optional[int] = None) -> int:
    """Return the per-run model budget: argument, SPEC1_MAX_VERIFY, then default. 0 = no limit."""
    if value is None:
        raw = os.environ.get("SPEC1_MAX_VERIFY", "").strip()
        try:
            value = int(raw) if raw else DEFAULT_MAX_VERIFY
        except ValueError:
            logger.warning("SPEC1_MAX_VERIFY=%r is not a number; using %d", raw, DEFAULT_MAX_VERIFY)
            value = DEFAULT_MAX_VERIFY
    return max(value, 0)


def resolve_coverage(value: Optional[bool] = None) -> bool:
    """Whether to count outlets with GDELT: argument, then SPEC1_COVERAGE. Off by default."""
    if value is not None:
        return value
    return os.environ.get("SPEC1_COVERAGE", "").strip().lower() in ("1", "true", "yes")


def _coverage_hours() -> int:
    from spec1_core.signal.coverage import DEFAULT_HOURS
    raw = os.environ.get("SPEC1_COVERAGE_HOURS", "").strip()
    try:
        return int(raw) if raw else DEFAULT_HOURS
    except ValueError:
        logger.warning("SPEC1_COVERAGE_HOURS=%r is not a number; using %d", raw, DEFAULT_HOURS)
        return DEFAULT_HOURS


def count_coverage(opportunities: list, stats: dict, verbose: bool = False) -> dict[str, dict]:
    """Return {signal_id: coverage} for this run's items. Never raises.

    Read-only as far as the cycle goes: it runs after the gates and the model
    budget, and nothing downstream uses it to score or classify.
    """
    from spec1_core.intelligence.store import spec1_home
    from spec1_core.signal.coverage import SOURCE_NAME, CoverageIndex, load_articles

    if not opportunities:
        return {}
    try:
        articles = load_articles(spec1_home() / "cache" / "gdelt", hours=_coverage_hours())
        stats["coverage_files_read"] = articles.files_read
        stats["coverage_files_expected"] = articles.files_expected
        stats["coverage_articles"] = len(articles.articles)
        if not articles.articles:
            stats["errors"].append("coverage:no GDELT files could be read")
            return {}
        # The newest file or two is often not published yet; more than that is a gap.
        if articles.files_missing > 4:
            stats["errors"].append(
                f"coverage:only {articles.files_read} of {articles.files_expected} GDELT files read")
        if verbose:
            print(f"\n[Coverage] {len(articles.articles)} headlines from the last {articles.hours} h "
                  f"({SOURCE_NAME}, {articles.files_read} of {articles.files_expected} files)")
        index = CoverageIndex(articles)
        return {
            sig.signal_id: index.lookup(title, sig.url)
            for sig, _, _ in opportunities
            if (title := (sig.metadata or {}).get("title"))
        }
    except Exception as exc:
        logger.error("Coverage count failed: %s", exc)
        stats["errors"].append(f"coverage:{exc}")
        return {}


def read_verify_queue(queue: VerifyQueue, stored: set[str], stats: dict) -> list[QueuedSignal]:
    """The signals waiting for a model check. Raises if the file can't be read."""
    waiting = queue.pending(stored)
    if queue.unreadable_lines:
        stats["errors"].append(f"verify_queue:{queue.unreadable_lines} line(s) could not be read")
    stats["signals_waiting"] = len(waiting)
    return waiting


def queue_for_model(queue: VerifyQueue, item: QueuedSignal, stats: dict) -> None:
    """Keep *item* for the next full run. A failed write is reported, never raised."""
    try:
        queue.append(item, run_id=stats["run_id"])
    except Exception as exc:
        logger.error("Could not queue %s: %s", item.signal.signal_id, exc)
        stats["errors"].append(f"verify_queue:{item.signal.signal_id}:{exc}")
        return
    stats["signals_queued"] += 1
    stats["signals_waiting"] += 1


def select_for_verification(opportunities: list, limit: int) -> tuple[list, list]:
    """Split opportunities into (this run, deferred), keeping harvest order.

    Each source's best item is taken before any source's second, so one busy
    feed cannot use up the budget. Ties go to the higher score.
    """
    if limit <= 0 or len(opportunities) <= limit:
        return opportunities, []
    by_source: dict[str, list[int]] = {}
    for i, (sig, _, _) in enumerate(opportunities):
        by_source.setdefault(sig.source, []).append(i)
    ranked: list[tuple[int, float, int]] = []
    for idxs in by_source.values():
        idxs.sort(key=lambda i: (-opportunities[i][2].score, i))
        ranked.extend((rank, -opportunities[i][2].score, i) for rank, i in enumerate(idxs))
    chosen = {i for _, _, i in sorted(ranked)[:limit]}
    return (
        [o for i, o in enumerate(opportunities) if i in chosen],
        [o for i, o in enumerate(opportunities) if i not in chosen],
    )


def refresh_other_lanes(verbose: bool = False) -> dict[str, str]:
    """Run every lane but news (news is this cycle). Returns each lane's status. Never raises."""
    try:
        from spec1_lanes.registry import LANES
        from spec1_lanes.runner import run_lanes

        runs = run_lanes([name for name in LANES if name != "news"])
    except Exception as exc:
        logger.error("Lane refresh failed: %s", exc)
        return {"all": f"failed: {type(exc).__name__}: {exc}"}
    result = {run["lane"]: run["status"] for run in runs}
    if verbose:
        print("\n[Lanes] " + " · ".join(f"{name} {status}" for name, status in result.items()))
    return result


def run_cycle(
    store_path: Optional[Path] = None,
    run_id: Optional[str] = None,
    environment: str = "production",
    feed_timeout: int = 15,
    feeds: Optional[dict] = None,
    max_signals: Optional[int] = None,
    verbose: bool = True,
    skip_seen: bool = True,
    triage_only: bool = False,
    desk: str = "standard",
    since_days: Optional[int] = None,
    max_verify: Optional[int] = None,
    coverage: Optional[bool] = None,
    refresh_lanes: bool = False,
) -> dict:
    """Execute one full SPEC-1 cycle and return a summary dict.

    ``refresh_lanes`` (full standard runs only; the command line turns it on)
    runs every lane but news before the brief is written, so the brief sees
    today's trades, bills, filings, flaws and market moves. A lane that fails
    is reported in ``stats["lanes"]`` and never stops the cycle.

    ``desk="legislative"`` runs the Legislative & Judicial Desk instead
    (``spec1_core.app.legislative_desk``): OLIS / state-legislature candidates,
    no 4-gate filter, stored to ``spec1_legislative.jsonl`` unless *store_path*
    is given, brief written with ``mode="legislative"``. ``since_days`` is its
    lookback window; *feeds* and *feed_timeout* only apply to the standard desk.

    With ``skip_seen`` (the default), signals whose ``signal_id`` is already in
    the store, or that appear twice in this harvest, are not scored or stored
    again. Parsing and psyop scoring still see the full harvest so cross-outlet
    narrative clustering is unaffected.

    With ``triage_only`` the cycle harvests, parses, scores the 4 gates and
    classifies with the deterministic Tier 3 rules only: no model is tried and
    no brief, handoff, publication PDF or case research is produced. Records are
    stamped ``analysis_tier = rule_based``.

    ``max_verify`` limits how many opportunities a full run sends to the model
    (default ``SPEC1_MAX_VERIFY``, else 40; 0 = no limit). The rest are deferred,
    not dropped: they are not stored, so the next run picks them up again while
    they are still fresh enough to pass the velocity gate.

    When no model answers for a signal, a full run does not store it. It waits in
    ``<store>_verify_queue.jsonl`` and the next full run takes it first, inside
    the same limit. A triage-only run leaves waiting signals alone.

    ``coverage`` (default ``SPEC1_COVERAGE``, else off) adds ``outlet_coverage``
    to each stored record: how many other outlets GDELT saw running the story.
    It is a note, not a check; it never changes a score or a classification.
    """
    run_id = run_id or new_run_id()
    from spec1_core.intelligence.store import spec1_home as _spec1_home
    from spec1_core.llm import model_config as _model_config
    logger.info(_model_config.load(_spec1_home()).format_cycle_summary())
    if desk == DESK_LEGISLATIVE:
        from spec1_core.app.legislative_desk import run_legislative_desk
        leg_store = (
            resolve_store_path(store_path)
            if store_path is not None
            else resolve_store_path(filename="spec1_legislative.jsonl")
        )
        logger.info("Resolved legislative store path: %s", leg_store)
        return run_legislative_desk(
            store_path=leg_store,
            run_id=run_id, environment=environment, max_signals=max_signals,
            verbose=verbose, skip_seen=skip_seen, triage_only=triage_only,
            since_days=since_days)
    if desk != DESK_STANDARD:
        raise ValueError(f"unknown desk {desk!r}; expected one of {DESKS}")
    resolved_store = resolve_store_path(store_path)
    logger.info("Resolved intelligence store path: %s", resolved_store)
    store = make_store(resolved_store)
    store_path = resolved_store
    started_at = datetime.now(timezone.utc).isoformat()

    if verbose:
        print(f"\n{'='*60}")
        print("  SPEC-1 Intelligence Engine — Cycle Start")
        print(f"  run_id    : {run_id}")
        print(f"  environment: {environment}")
        print(f"  store     : {store_path}")
        print(f"  started   : {started_at}")
        print(f"  mode      : {'triage-only (no model)' if triage_only else 'full'}")
        print(f"{'='*60}\n")

    stats: dict = {
        "run_id": run_id,
        "started_at": started_at,
        "signals_harvested": 0,
        "signals_parsed": 0,
        "opportunities_found": 0,
        "opportunities_deferred": 0,
        "investigations_generated": 0,
        "outcomes_verified": 0,
        "records_stored": 0,
        "signals_skipped_seen": 0,
        "signals_queued": 0,
        "signals_waiting": 0,
        "mirror_pending": store.mirror_pending_count() if hasattr(store, "mirror_pending_count") else 0,
        "store_path": str(store_path),
        "mode": "triage_only" if triage_only else "full",
        "analysis_tiers": {ANALYSIS_TIER_LLM_VERIFIED: 0, ANALYSIS_TIER_RULE_BASED: 0},
        "errors": [],
    }

    # ── Step 1: Harvest RSS signals ──────────────────────────────────────────
    if verbose:
        print("[1/7] Harvesting RSS feeds...")
        sources = feeds or DEFAULT_FEEDS
        for name, url in sources.items():
            print(f"      - {name}: {url}")

    try:
        result = harvest_all(
            feeds=feeds,
            run_id=run_id,
            environment=environment,
            timeout=feed_timeout,
        )
        signals: list[Signal] = result["signals"]
        if max_signals:
            signals = signals[:max_signals]
        stats["signals_harvested"] = len(signals)

        for src, err in result.get("errors", {}).items():
            stats["errors"].append(f"harvest:{src}:{err}")
            if verbose:
                print(f"      [WARN] Feed error — {src}: {err}")

        if verbose:
            print(f"      Harvested {len(signals)} signals from {len(sources)} feeds")
    except Exception as exc:
        stats["errors"].append(f"harvest_all:{exc}")
        if verbose:
            print(f"      [ERROR] Harvest failed: {exc}")
        stats["finished_at"] = datetime.now(timezone.utc).isoformat()
        if hasattr(store, "mirror_pending_count"):
            stats["mirror_pending"] = store.mirror_pending_count()
        return stats

    # ── Step 2: Parse signals ─────────────────────────────────────────────────
    if verbose:
        print(f"\n[2/7] Parsing {len(signals)} signals...")

    parsed_signals: list[ParsedSignal] = []
    parsed_signal_pairs: list[tuple[Signal, ParsedSignal]] = []
    for sig in signals:
        try:
            ps = parse_signal(sig)
            parsed_signals.append(ps)
            parsed_signal_pairs.append((sig, ps))
        except Exception as exc:
            stats["errors"].append(f"parse:{sig.signal_id}:{exc}")

    stats["signals_parsed"] = len(parsed_signals)
    if verbose:
        print(f"      Parsed {len(parsed_signals)} signals")

    # ── Psyop scoring ──────────────────────────────────────────────────────────
    if verbose:
        print("\n[Psyop] Scoring signal batch for psyop patterns...")
    try:
        from spec1_core.psyop.scorer import score_psyop
        psyop_signal = _build_psyop_signal(signals, parsed_signals)
        psyop_result = score_psyop(psyop_signal, run_id=run_id)
        stats["psyop_classification"] = psyop_result["classification"]
        stats["psyop_score"] = psyop_result["score"]
        stats["psyop_patterns_fired"] = psyop_result["patterns_fired"]
        stats["psyop_evidence_chains"] = psyop_result.get("evidence_chains", [])
        if verbose:
            print(f"      Psyop score={psyop_result['score']} "
                  f"class={psyop_result['classification']} "
                  f"patterns={psyop_result['patterns_fired']} "
                  f"evidence_chains={len(stats['psyop_evidence_chains'])}")
    except Exception as exc:
        logger.error("Psyop scoring failed: %s", exc)
        stats["errors"].append(f"psyop:{exc}")

    # ── Step 3: Score — 4 gates ───────────────────────────────────────────────
    if verbose:
        print("\n[3/7] Scoring through 4 gates (credibility/volume/velocity/novelty)...")

    seen: set[str] = set()
    stored: set[str] = set()
    waiting: list[QueuedSignal] = []
    queue = VerifyQueue(verify_queue_path(store_path))
    dedup_failed = False
    try:
        stored = JsonlStore(store_path).signal_ids()
        if skip_seen:
            seen = set(stored)
    except Exception as exc:
        # Fail closed: with an empty `seen` set every live feed item would be
        # re-scored and re-appended. A missing store is not an error here
        # (read_all returns nothing), so this only fires on a real read failure.
        stats["errors"].append(f"dedup:{exc}")
        dedup_failed = True
        if verbose:
            print(f"      [ERROR] Could not read stored signal IDs — skipping scoring and storage: {exc}")

    if not dedup_failed:
        try:
            waiting = read_verify_queue(queue, stored, stats)
        except Exception as exc:
            # Fail closed here too: a waiting signal could be stored unchecked, or twice.
            stats["errors"].append(f"verify_queue:{exc}")
            dedup_failed = True
            if verbose:
                print(f"      [ERROR] Could not read the verify queue — skipping scoring and storage: {exc}")
    waiting_ids = {item.signal.signal_id for item in waiting}

    opportunities: list[tuple[Signal, ParsedSignal, Opportunity]] = []
    blocked = 0
    gate_log = GateDecisionLog(default_gate_log_path(store_path))
    stats["gate_decisions_logged"] = 0
    stats["gate_log_path"] = str(gate_log.path)
    for sig, ps in ([] if dedup_failed else parsed_signal_pairs):
        if sig.signal_id in waiting_ids:
            continue  # already passed the gates; taken from the queue instead
        if skip_seen:
            if sig.signal_id in seen:
                stats["signals_skipped_seen"] += 1
                continue
            seen.add(sig.signal_id)
        try:
            opp = score_signal(sig, ps, run_id=run_id)
            if opp is not None:
                opportunities.append((sig, ps, opp))
            else:
                blocked += 1
        except Exception as exc:
            stats["errors"].append(f"score:{sig.signal_id}:{exc}")
            blocked += 1
            continue
        # Log every gate decision — passed and blocked — append-only.
        try:
            gate_log.append(build_decision(
                sig, evaluate_gates(sig, ps), run_id,
                opportunity_id=opp.opportunity_id if opp is not None else None,
            ))
            stats["gate_decisions_logged"] += 1
        except Exception as exc:
            stats["errors"].append(f"gate_log:{sig.signal_id}:{exc}")

    stats["opportunities_found"] = len(opportunities)
    if verbose:
        print(f"      Opportunities: {len(opportunities)} | Blocked: {blocked}"
              f" | Already stored: {stats['signals_skipped_seen']}")
        if opportunities:
            print("      Priority breakdown:")
            for prio in ("ELEVATED", "STANDARD", "MONITOR"):
                n = sum(1 for _, _, o in opportunities if o.priority == prio)
                if n:
                    print(f"        {prio}: {n}")

    pushed_out: list[tuple[Signal, ParsedSignal, Opportunity]] = []
    if not triage_only:
        limit = resolve_max_verify(max_verify)
        from_queue = waiting[:limit] if limit else waiting
        # Without the backlog, these are the new signals this run would have checked.
        chosen, deferred = select_for_verification(opportunities, limit)
        if from_queue and limit:
            room = limit - len(from_queue)
            kept, pushed_out = select_for_verification(chosen, room) if room else ([], chosen)
            chosen, deferred = kept, deferred + pushed_out
        opportunities = [
            (item.signal, parse_signal(item.signal), item.opportunity) for item in from_queue
        ] + chosen
        stats["opportunities_deferred"] = len(deferred)
        stats["opportunities_found"] += len(from_queue)  # they cleared the gates in an earlier run
        if verbose and waiting:
            print(f"      Waiting since an earlier model outage: {len(waiting)} "
                  f"({len(from_queue)} taken first this run)")
        if verbose and deferred:
            print(f"      Model budget: {len(opportunities)} this run, "
                  f"{len(deferred)} deferred to the next (SPEC1_MAX_VERIFY)")

    outlet_coverage: dict[str, dict] = {}
    if resolve_coverage(coverage):
        outlet_coverage = count_coverage(opportunities, stats, verbose=verbose)
        stats["coverage_items_checked"] = len(outlet_coverage)
        stats["coverage_items_found"] = sum(1 for c in outlet_coverage.values() if c["outlets"])

    # ── Steps 4–7: Investigate → Verify → Analyze → Store ───────────────────
    if verbose:
        print("\n[4/7] Generating investigations...")
        print("[5/7] Verifying investigations...")
        print("[6/7] Analyzing into intelligence records...")
        print(f"[7/7] Writing to JSONL store: {store_path}\n")

    records_stored = 0
    answered = 0
    stored_records: list[dict] = []
    for sig, ps, opp in opportunities:
        try:
            # Step 4: Generate investigation
            inv = generate_investigation(opp, sig, ps)
            stats["investigations_generated"] += 1

            # Step 5: Verify
            outcome = verify_investigation(
                inv, article=ps.cleaned_text, source=sig.source, use_llm=not triage_only)
            if outcome.model_outage:
                if sig.signal_id in stored:
                    stats["errors"].append(f"verify:{sig.signal_id}:no model answered; stored row kept")
                elif sig.signal_id not in waiting_ids:
                    queue_for_model(queue, QueuedSignal(sig, opp), stats)
                    waiting_ids.add(sig.signal_id)
                continue
            answered += 1
            stats["outcomes_verified"] += 1

            # Step 6: Analyze
            record = analyze(opp, inv, outcome, sig)

            # Step 7: Store
            record_dict = build_record_dict(
                record, sig=sig, ps=ps, opp=opp, inv=inv, outcome=outcome,
                run_id=run_id, environment=environment)
            if sig.signal_id in outlet_coverage:
                record_dict["outlet_coverage"] = outlet_coverage[sig.signal_id]
            store.append(record_dict)
            if sig.signal_id in waiting_ids:
                waiting_ids.discard(sig.signal_id)
                stats["signals_waiting"] -= 1
            stored_records.append(record_dict)
            records_stored += 1
            stats["analysis_tiers"][outcome.analysis_tier] = (
                stats["analysis_tiers"].get(outcome.analysis_tier, 0) + 1)

            if verbose:
                print(
                    f"  [{records_stored:03d}] [{opp.priority:8s}] score={opp.score:.3f} "
                    f"class={outcome.classification:14s} conf={outcome.confidence:.2f} "
                    f"tier={outcome.analysis_tier} src={sig.source}"
                )
                if sig.signal_id in outlet_coverage:
                    from spec1_core.signal.coverage import describe
                    print(f"        also seen: {describe(outlet_coverage[sig.signal_id])}")
        except Exception as exc:
            stats["errors"].append(f"pipeline:{opp.opportunity_id}:{exc}")
            if verbose:
                print(f"  [ERR] {opp.opportunity_id}: {exc}")

    # A long outage: the backlog uses up the limit, so new signals are never even
    # tried and would age out. Keep them too. Once a model answers, the overflow is
    # deferred as usual, or the queue would refill on every run.
    if not answered:
        for sig, _, opp in pushed_out:
            if sig.signal_id not in stored | waiting_ids:
                queue_for_model(queue, QueuedSignal(sig, opp), stats)
                waiting_ids.add(sig.signal_id)
    if verbose and stats["signals_waiting"]:
        print(f"  Waiting for a model check: {stats['signals_waiting']} ({queue.path})")

    stats["records_stored"] = records_stored
    stats["finished_at"] = datetime.now(timezone.utc).isoformat()

    # Update module-level state for API consumption
    last_run_state["run_id"] = run_id
    last_run_state["timestamp"] = stats["finished_at"]
    last_run_state["signal_count"] = stats["signals_harvested"]
    last_run_state["record_count"] = records_stored

    # Records count as analysis only if every one of them was model-verified.
    stats["records_tier"] = (
        ANALYSIS_TIER_LLM_VERIFIED
        if stored_records and stats["analysis_tiers"].get(ANALYSIS_TIER_RULE_BASED, 0) == 0
        else ANALYSIS_TIER_RULE_BASED
    )

    if triage_only:
        stats["cases_updated"] = 0
        if verbose:
            tiers = stats["analysis_tiers"]
            print(f"\n[Triage-only] {records_stored} record(s) stored, all rule_based "
                  f"({tiers}). No brief, handoff, PDF or case research in this mode.")
            print(f"\n{'='*60}\n  Cycle Complete (triage-only)\n  Records stored : {records_stored}"
                  f"\n  Errors         : {len(stats['errors'])}\n{'='*60}\n")
        if hasattr(store, "mirror_pending_count"):
            stats["mirror_pending"] = store.mirror_pending_count()
        return stats

    # ── Other lanes, so the brief sees today's official records ──────────────
    if refresh_lanes:
        stats["lanes"] = refresh_other_lanes(verbose=verbose)

    # ── Briefing ──────────────────────────────────────────────────────────────
    brief_md = ''
    # Picked before the brief is written, so its masthead and the PDF agree.
    try:
        from spec1_core.tools.publication_generator import next_issue_number
        stats["issue_number"] = next_issue_number()
    except Exception as exc:
        logger.warning("Could not pick an issue number: %s", exc)
    try:
        from spec1_core.briefing.generator import generate_brief
        from spec1_core.briefing.writer import write_brief
        if verbose:
            print("\n[Briefing] Generating daily intelligence brief...")
        brief_md, _ = generate_brief(stored_records, stats)
        if (note := waiting_note(stats)) and note not in brief_md:
            brief_md = f"{brief_md.rstrip()}\n\n*{note}*\n"
        brief_path = write_brief(brief_md, run_id, stats["finished_at"])
        try:
            from spec1_core.briefing.writer import write_brief_meta
            from spec1_labels import BRIEF_SOURCE_MODEL, BRIEF_SOURCE_RULES
            meta_path = write_brief_meta(
                brief_path,
                run_id=run_id,
                records_tier=stats["records_tier"],
                brief_source=BRIEF_SOURCE_RULES if stats.get("brief_fallback") or not brief_md
                else BRIEF_SOURCE_MODEL,
                record_tiers=stats["analysis_tiers"],
            )
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            stats["brief_analysis_tier"] = meta["analysis_tier"]
            stats["brief_meta_path"] = str(meta_path)
        except Exception as exc:
            logger.error("Brief provenance sidecar failed: %s", exc)
            stats["errors"].append(f"brief_meta:{exc}")
            stats["brief_analysis_tier"] = ANALYSIS_TIER_RULE_BASED
        try:
            from spec1_core.briefing.generator import handoff_doc
            from spec1_core.briefing.writer import write_handoff
            stats["handoff_path"] = write_handoff(
                handoff_doc(stored_records, stats), stats["finished_at"])
            if verbose:
                print(f"  Claude handoff: {stats['handoff_path']}")
        except Exception as exc:
            logger.error("Handoff write failed: %s", exc)
            stats["errors"].append(f"handoff:{exc}")
        brief_word_count = len(brief_md.split())
        stats["brief_path"] = brief_path
        stats["brief_word_count"] = brief_word_count
        if verbose:
            print(f"  Brief written: {brief_path} ({brief_word_count} words)")
    except Exception as exc:
        logger.error("Briefing step failed: %s — trying rule-based fallback", exc)
        stats["errors"].append(f"briefing:{exc}")
        try:
            from cls_world_brief.producer import produce_brief
            from cls_world_brief.formatter import to_markdown
            if verbose:
                print("\n[Briefing] Claude API unavailable — using rule-based brief fallback...")
            fallback_brief = produce_brief(stored_records)
            brief_md = to_markdown(fallback_brief)
            stats["brief_word_count"] = len(brief_md.split())
            stats["brief_fallback"] = True
            if verbose:
                print(f"  Rule-based brief produced ({stats['brief_word_count']} words, "
                      f"confidence={fallback_brief.confidence:.2f})")
        except Exception as fallback_exc:
            logger.error("Rule-based brief fallback failed: %s", fallback_exc)
            stats["errors"].append(f"briefing_fallback:{fallback_exc}")

    # ── Auto-generate publication PDF (non-fatal: errors are caught) ─────────
    try:
        from spec1_core.tools.publication_generator import generate_publication
        top_records = sorted(
            stored_records, key=lambda r: r.get('opportunity_score', 0.0), reverse=True
        )[:5]
        # Compute confidence_avg from this cycle's records so the radar chart
        # reflects real signal quality rather than always defaulting to 0.6.
        confidences = [r.get('outcome_confidence', 0.0) for r in stored_records]
        stats['confidence_avg'] = (
            sum(confidences) / len(confidences) if confidences else 0.0
        )
        # Use brief_md already in memory (covers both normal and fallback paths).
        pub_path = generate_publication(
            records=top_records,
            brief_text=brief_md,
            cycle_stats=stats,
            issue_number=stats.get("issue_number"),
        )
        stats['publication_path'] = pub_path
        logger.info('Publication PDF generated: %s', pub_path)
        if verbose:
            print(f'\n[Publication] PDF generated: {pub_path}')
    except Exception as _pub_exc:
        logger.warning('Publication PDF generation failed: %s', _pub_exc)
        stats['errors'].append(f'publication:{_pub_exc}')

    # ── Case workspace: Match signals to open cases and run research ──────────
    try:
        from spec1_core.workspace.tracker import match_signals_to_cases
        from spec1_core.workspace.researcher import run_research
        from spec1_core.workspace.case import update_case, list_cases as list_open_cases

        if verbose:
            print("\n[Workspace] Processing investigation cases...")

        open_cases = list_open_cases(status="OPEN")
        cases_updated = 0

        if open_cases and signals:
            matches = match_signals_to_cases(signals)
            for case in open_cases:
                matched = matches.get(case.case_id, [])
                if matched:
                    finding = run_research(case, matched)
                    if finding:
                        update_case(case.case_id, matched, finding)
                        cases_updated += 1
                        if verbose:
                            print(f"  [{case.case_id}] {case.title} - {len(matched)} signal(s) matched")

        stats["cases_updated"] = cases_updated
        if verbose and cases_updated:
            print(f"  {cases_updated} case(s) updated with research findings")
    except ImportError:
        # Workspace not available, continue gracefully
        stats["cases_updated"] = 0
    except Exception as exc:
        logger.error("Workspace processing failed: %s", exc)
        stats["errors"].append(f"workspace:{exc}")
        stats["cases_updated"] = 0

    if verbose:
        print(f"\n{'='*60}")
        print("  Cycle Complete")
        print(f"  Records stored : {records_stored}")
        print(f"  Errors         : {len(stats['errors'])}")
        print(f"  Store file     : {store_path}")
        print(f"  Finished       : {stats['finished_at']}")
        print(f"{'='*60}\n")

    if hasattr(store, "mirror_pending_count"):
        stats["mirror_pending"] = store.mirror_pending_count()
    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="SPEC-1 Intelligence Engine")
    parser.add_argument("--store", default=None,
                        help="JSONL output path (default spec1_intelligence.jsonl; "
                             "spec1_legislative.jsonl with --desk legislative)")
    parser.add_argument("--desk", choices=DESKS, default=DESK_STANDARD,
                        help="standard: RSS + 4 gates (default). legislative: OLIS measures, "
                             "interim committees and state bills; no 4 gates.")
    parser.add_argument("--since-days", type=int, default=None,
                        help="Legislative desk lookback window in days (default 90)")
    parser.add_argument("--env", default="production", help="Environment label")
    parser.add_argument("--timeout", type=int, default=15, help="Feed fetch timeout (seconds)")
    parser.add_argument("--max-signals", type=int, default=None, help="Cap signals processed")
    parser.add_argument("--max-verify", type=int, default=None,
                        help="Most items sent to the model per full run; the rest wait for the next "
                             f"run (default SPEC1_MAX_VERIFY or {DEFAULT_MAX_VERIFY}; 0 = no limit)")
    parser.add_argument("--coverage", action="store_true", default=None,
                        help="Count how many other outlets are running each story, from GDELT "
                             "(also SPEC1_COVERAGE=true). About 420 MB for the first 24 hours; "
                             "later runs fetch only new files")
    parser.add_argument("--reprocess-seen", action="store_true",
                        help="Score and store signals even if their signal_id is already in the store")
    parser.add_argument("--triage-only", action="store_true",
                        default=os.environ.get("SPEC1_TRIAGE_ONLY", "").lower() == "true",
                        help="Harvest + 4 gates + deterministic triage only: no model, no brief/PDF "
                             "(also SPEC1_TRIAGE_ONLY=true). Used by the GitHub Actions cycle.")
    parser.add_argument("--no-lanes", action="store_true",
                        default=os.environ.get("SPEC1_CYCLE_LANES", "").lower() == "false",
                        help="Do not run the other lanes before the brief (also SPEC1_CYCLE_LANES=false). "
                             "By default a full run refreshes them so the brief sees today's records.")
    args = parser.parse_args()

    summary = run_cycle(
        store_path=Path(args.store) if args.store else None,
        environment=args.env,
        feed_timeout=args.timeout,
        max_signals=args.max_signals,
        verbose=True,
        skip_seen=not args.reprocess_seen,
        triage_only=args.triage_only,
        desk=args.desk,
        since_days=args.since_days,
        max_verify=args.max_verify,
        coverage=args.coverage,
        refresh_lanes=not args.no_lanes,
    )

    print("\nRun Summary:")
    for k, v in summary.items():
        if k != "errors":
            print(f"  {k}: {_for_screen(k, v)}")
    if summary.get("errors"):
        print(f"\n  Errors ({len(summary['errors'])}):")
        for e in summary["errors"][:10]:
            print(f"    - {e}")

    sys.exit(0 if summary["records_stored"] >= 0 else 1)
