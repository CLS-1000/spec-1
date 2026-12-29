# @domain:   intelligence
# @module:   test_verify_queue
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""A model outage must not cost a signal its model check (CLS-1000 F-06).

A full run that gets no model answer used to store the signal as rule_based, and
every later run then skipped it as already stored. Now it waits in a queue file
beside the store until a model answers.

These tests run the real verifier and break only the model call under it.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

import feedparser
import pytest

from spec1_core.app import cycle, legislative_desk
from spec1_core.app.cycle import run_cycle
from spec1_core.intelligence.store import JsonlStore
from spec1_core.intelligence.verify_queue import QueuedSignal, VerifyQueue, verify_queue_path
from spec1_core.investigation.verifier import verify_investigation
from spec1_core.llm.fallback_client import FallbackLLMClient
from spec1_core.schemas.models import Investigation, Opportunity, Signal
from spec1_labels import ANALYSIS_TIER_LLM_VERIFIED, ANALYSIS_TIER_RULE_BASED

_VERDICT = json.dumps({"verified": True, "confidence": 0.8, "reasoning": "Named official.",
                       "classification": "ESCALATE"})
_ITEM = """
    <item>
      <title>{title}</title>
      <link>https://example.com/{slug}</link>
      <description>{title}. Analysis of Russian military intelligence operations in Ukraine. NATO
      alliance defense strategy and nuclear deterrence reviewed. Cyber warfare threat assessment
      confirmed by Pentagon officials in a detailed security report on operations.</description>
      <pubDate>{pub}</pubDate>
    </item>"""
ALPHA, BRAVO, CHARLIE = "Alpha Intelligence Update", "Bravo Defense Review", "Charlie Security Notice"


class Model:
    """Stands in for every model backend. ``down`` is True, False, or titles it won't answer."""

    def __init__(self) -> None:
        self.down: bool | set[str] = False
        self.reply = _VERDICT
        self.asked: list[str] = []

    def __call__(self, _client, _backend, prompt, _system):
        self.asked.append(prompt)
        if self.down is True or (self.down and any(t in prompt for t in self.down)):
            raise ConnectionError("model down (test)")
        return self.reply


@pytest.fixture
def model(monkeypatch):
    fake = Model()
    monkeypatch.setenv("SPEC1_LLM_ROUTE_ANALYZE", "local")  # one try per signal
    monkeypatch.setattr(FallbackLLMClient, "_backend_complete",
                        lambda self, b, p, s: fake(self, b, p, s))
    return fake


@pytest.fixture
def store(tmp_path) -> Path:
    return tmp_path / "intel.jsonl"


def _run(store_path: Path, *titles: str, hours_old: float = 1, **kw) -> dict:
    pub = format_datetime(datetime.now(timezone.utc) - timedelta(hours=hours_old))
    body = "".join(_ITEM.format(title=t, slug=t.replace(" ", "-"), pub=pub) for t in titles)
    feed = feedparser.parse(
        f'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>{body}</channel></rss>')
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=feed):
        return run_cycle(store_path=store_path, environment="test", verbose=False,
                         feeds={"rand": "https://example.com/feed"}, **kw)


def _rows(store_path: Path) -> list[dict]:
    return list(JsonlStore(store_path).read_all())


def _assert_each_verified_once(store_path: Path, count: int) -> None:
    rows = _rows(store_path)
    assert len(rows) == count
    assert set(Counter(r["signal_id"] for r in rows).values()) == {1}
    assert {r["analysis_tier"] for r in rows} == {ANALYSIS_TIER_LLM_VERIFIED}


# ── Verifier: telling an outage from everything else ─────────────────────────

def _inv() -> Investigation:
    return Investigation(investigation_id="i", opportunity_id="o", hypothesis="h",
                         queries=[], sources_to_check=[], analyst_leads=[])


def test_no_answer_is_an_outage(model):
    model.down = True
    assert verify_investigation(_inv()).model_outage is True


def test_an_answer_is_not_an_outage(model):
    assert verify_investigation(_inv()).model_outage is False


def test_an_unreadable_reply_is_not_an_outage(model):
    model.reply = "I would rather not say."
    out = verify_investigation(_inv())
    assert out.analysis_tier == ANALYSIS_TIER_RULE_BASED
    assert out.model_outage is False


def test_triage_and_a_rules_only_route_are_not_outages(model, monkeypatch):
    model.down = True
    assert verify_investigation(_inv(), use_llm=False).model_outage is False
    monkeypatch.setenv("SPEC1_LLM_ROUTE_ANALYZE", "rules")
    assert verify_investigation(_inv()).model_outage is False


def test_a_client_that_cannot_start_is_an_outage(model):
    with patch("spec1_core.llm.fallback_client.FallbackLLMClient", side_effect=ValueError("bad model")):
        assert verify_investigation(_inv()).model_outage is True


# ── Standard desk ─────────────────────────────────────────────────────────────

def test_full_outage_then_recovery_verifies_each_signal_once(model, store):
    model.down = True
    stats = _run(store, ALPHA, BRAVO)
    assert _rows(store) == []
    assert stats["records_stored"] == 0
    assert (stats["signals_queued"], stats["signals_waiting"]) == (2, 2)

    model.down = False
    stats = _run(store, ALPHA, BRAVO)
    assert (stats["records_stored"], stats["signals_waiting"]) == (2, 0)
    _assert_each_verified_once(store, 2)

    model.asked.clear()
    assert _run(store, ALPHA, BRAVO)["records_stored"] == 0
    assert model.asked == []


def test_partial_outage_stores_the_answered_and_queues_the_rest(model, store):
    model.down = {BRAVO}
    stats = _run(store, ALPHA, BRAVO)
    assert (stats["records_stored"], stats["signals_waiting"]) == (1, 1)
    _assert_each_verified_once(store, 1)

    model.down = False
    _run(store, ALPHA, BRAVO)
    _assert_each_verified_once(store, 2)


@pytest.mark.parametrize("later", [(), (ALPHA, BRAVO)], ids=["left the feed", "too old for the gate"])
def test_recovery_after_the_freshness_window(model, store, later):
    model.down = True
    _run(store, ALPHA, BRAVO)
    model.down = False
    _run(store, *later, hours_old=200)
    _assert_each_verified_once(store, 2)


def test_repeated_outages_queue_each_signal_once(model, store):
    model.down = True
    for _ in range(3):
        stats = _run(store, ALPHA, BRAVO)
        assert stats["signals_waiting"] == 2
    assert len(verify_queue_path(store).read_text().splitlines()) == 2
    model.down = False
    _run(store, ALPHA, BRAVO)
    _assert_each_verified_once(store, 2)


def test_crash_during_recovery_neither_loses_nor_repeats(model, store, monkeypatch):
    model.down = True
    _run(store, ALPHA, BRAVO)
    model.down = False
    real, calls = cycle.build_record_dict, []

    def dies_on_second(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(cycle, "build_record_dict", dies_on_second)
    with pytest.raises(KeyboardInterrupt):
        _run(store, ALPHA, BRAVO)
    assert len(_rows(store)) == 1
    monkeypatch.setattr(cycle, "build_record_dict", real)
    _run(store, ALPHA, BRAVO)
    _assert_each_verified_once(store, 2)


def test_queued_signals_use_the_model_limit_first(model, store):
    model.down = True
    _run(store, ALPHA, max_verify=1)
    model.down = False
    stats = _run(store, BRAVO, CHARLIE, max_verify=1)
    assert ALPHA in model.asked[-1]
    assert (stats["records_stored"], stats["opportunities_deferred"]) == (1, 2)
    assert stats["signals_waiting"] == 0  # a healthy run defers the overflow, as before


def test_long_outage_keeps_signals_the_backlog_pushed_out(model, store):
    """With the limit used up by the backlog, new signals would age out unseen."""
    model.down = True
    _run(store, ALPHA, max_verify=1)
    stats = _run(store, BRAVO, max_verify=1)
    assert stats["signals_waiting"] == 2
    model.down = False
    _run(store, max_verify=0)
    _assert_each_verified_once(store, 2)


def test_triage_only_run_leaves_waiting_signals_alone(model, store):
    model.down = True
    _run(store, ALPHA)
    stats = _run(store, ALPHA, BRAVO, triage_only=True)
    assert (stats["records_stored"], stats["signals_waiting"]) == (1, 1)
    assert BRAVO in _rows(store)[0]["signal_excerpt"]
    model.down = False
    _run(store)
    assert Counter(r["analysis_tier"] for r in _rows(store)) == {
        ANALYSIS_TIER_RULE_BASED: 1, ANALYSIS_TIER_LLM_VERIFIED: 1}


def test_triage_only_and_rules_only_store_as_before(model, tmp_path, monkeypatch):
    model.down = True
    triage, rules = tmp_path / "triage.jsonl", tmp_path / "rules.jsonl"
    _run(triage, ALPHA, triage_only=True)
    monkeypatch.setenv("SPEC1_LLM_ROUTE_ANALYZE", "rules")
    _run(rules, ALPHA)
    for path in (triage, rules):
        assert [r["analysis_tier"] for r in _rows(path)] == [ANALYSIS_TIER_RULE_BASED]
        assert not verify_queue_path(path).exists()


def test_reprocess_does_not_add_a_second_row_for_a_queued_signal(model, store):
    model.down = True
    _run(store, ALPHA)
    model.down = False
    _run(store, ALPHA, skip_seen=False)
    _assert_each_verified_once(store, 1)


def test_reprocess_during_an_outage_keeps_the_stored_row(model, store):
    _run(store, ALPHA)
    model.down = True
    stats = _run(store, ALPHA, skip_seen=False)
    _assert_each_verified_once(store, 1)
    assert stats["signals_waiting"] == 0
    assert any(e.startswith("verify:") for e in stats["errors"])


def test_unreadable_queue_stops_scoring_and_says_so(model, store):
    with patch.object(VerifyQueue, "read_all", side_effect=OSError("disk read failed")):
        stats = _run(store, ALPHA, triage_only=True)
    assert _rows(store) == []
    assert any(e.startswith("verify_queue:") for e in stats["errors"])


def test_failed_queue_write_is_reported_and_not_stored_as_rules(model, store):
    model.down = True
    with patch.object(VerifyQueue, "append", side_effect=OSError("disk full")):
        stats = _run(store, ALPHA)
    assert _rows(store) == []
    assert any(e.startswith("verify_queue:") for e in stats["errors"])


def test_brief_says_signals_are_waiting(model, store):
    model.down = True
    stats = _run(store, ALPHA, BRAVO)
    text = Path(stats["brief_path"]).read_text()
    assert "2 signals are waiting for a model check" in text
    assert "no records cleared the gates" not in text


def test_a_model_written_brief_also_says_signals_are_waiting(model, store):
    model.down = {BRAVO}
    with patch("spec1_core.briefing.generator.generate_brief", return_value=("# Brief\n\nBody.", "")):
        stats = _run(store, ALPHA, BRAVO)
    assert "1 signal is waiting for a model check" in Path(stats["brief_path"]).read_text()


# ── The queue file ────────────────────────────────────────────────────────────

def _entry(signal_id: str) -> QueuedSignal:
    sig = Signal(signal_id=signal_id, source="rand", source_type="rss", text="t", url="u", author="a",
                 published_at=datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc), velocity=0.5,
                 engagement=0.1, run_id="r", environment="test", metadata={"title": "T"})
    opp = Opportunity(opportunity_id=f"opp-{signal_id}", signal_id=signal_id, score=0.7,
                      priority="STANDARD", gate_results={"velocity": True}, run_id="r")
    return QueuedSignal(sig, opp)


def test_queue_sits_beside_its_store(tmp_path):
    assert verify_queue_path(tmp_path / "spec1_legislative.jsonl") == (
        tmp_path / "spec1_legislative_verify_queue.jsonl")


def test_queue_round_trip(tmp_path):
    queue = VerifyQueue(tmp_path / "q.jsonl")
    queue.append(_entry("a"), run_id="r1")
    assert queue.pending(stored=set()) == [_entry("a")]
    assert queue.pending(stored={"a"}) == []


def test_queue_survives_a_line_cut_short_by_a_crash(tmp_path):
    queue = VerifyQueue(tmp_path / "q.jsonl")
    queue.append(_entry("a"), run_id="r1")
    with queue.path.open("a") as fh:
        fh.write('{"signal": {"signal_id": "b"')
    queue.append(_entry("c"), run_id="r2")
    assert [q.signal.signal_id for q in queue.pending(stored=set())] == ["a", "c"]
    assert queue.unreadable_lines == 1


# ── Legislative desk ──────────────────────────────────────────────────────────

def _bill(signal_id: str) -> Signal:
    return Signal(signal_id=signal_id, source="olis", source_type="state_leg",
                  text=f"{signal_id} amends campaign finance disclosure rules for committees.",
                  url=f"https://example.com/{signal_id}", author="OLIS",
                  published_at=datetime.now(timezone.utc), velocity=0.5, engagement=0.1,
                  run_id="r", environment="test",
                  metadata={"title": signal_id, "domain": "state_leg.or.measure", "priority": "ELEVATED"})


@pytest.fixture
def leg(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC1_LEG_JUD_PATH", str(tmp_path / "leg_jud_briefs.jsonl"))
    path = tmp_path / "spec1_legislative.jsonl"

    def run(*bills: str, **kw) -> dict:
        def collect(*, seen_ids, limit, **_):
            fresh = [b for b in bills if b not in seen_ids]
            return [_bill(b) for b in fresh[:limit]], {
                "per_source": {}, "errors": [], "counts": {"dropped_seen": len(bills) - len(fresh)}}
        return legislative_desk.run_legislative_desk(
            store_path=path, run_id="r", verbose=False, collect=collect, **kw)

    return path, run


def test_legislative_outage_then_recovery(model, leg):
    path, run = leg
    model.down = {"HB-2"}
    stats = run("HB-1", "HB-2")
    assert (stats["records_stored"], stats["signals_waiting"]) == (1, 1)

    model.down = True
    assert run("HB-1", "HB-2")["signals_waiting"] == 1

    model.down = False
    stats = run()  # the bill has left the lookback window
    assert (stats["records_stored"], stats["signals_waiting"]) == (1, 0)
    _assert_each_verified_once(path, 2)
    assert {(r["title"], r["domain"], r["opportunity_priority"]) for r in _rows(path)} == {
        ("HB-1", "state_leg.or.measure", "ELEVATED"), ("HB-2", "state_leg.or.measure", "ELEVATED")}


def test_legislative_queue_shares_the_cap(model, leg):
    path, run = leg
    model.down = True
    run("HB-1", max_signals=1)
    model.down = False
    assert run("HB-1", "HB-2", max_signals=1)["records_stored"] == 1
    assert [r["signal_id"] for r in _rows(path)] == ["HB-1"]


def test_legislative_crash_during_recovery(model, leg, monkeypatch):
    path, run = leg
    model.down = True
    run("HB-1", "HB-2")
    model.down = False
    real, calls = legislative_desk.build_record_dict, []

    def dies_on_second(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(legislative_desk, "build_record_dict", dies_on_second)
    with pytest.raises(KeyboardInterrupt):
        run("HB-1", "HB-2")
    monkeypatch.setattr(legislative_desk, "build_record_dict", real)
    run("HB-1", "HB-2")
    _assert_each_verified_once(path, 2)


def test_legislative_triage_only(model, leg):
    path, run = leg
    model.down = True
    run("HB-1")
    stats = run("HB-1", "HB-2", triage_only=True)
    assert (stats["records_stored"], stats["signals_waiting"]) == (1, 1)
    assert [r["signal_id"] for r in _rows(path)] == ["HB-2"]
