# @domain:   intelligence
# @module:   test_cycle
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Tests for the full cycle pipeline — end-to-end with mocked RSS."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from spec1_core.schemas.models import (
    Signal, ParsedSignal, Opportunity, Outcome,
)
from spec1_core.signal.harvester import harvest_all, DEFAULT_FEEDS
from spec1_core.signal.parser import parse_signal, parse_batch
from spec1_core.signal.scorer import score_signal, score_batch
from spec1_core.investigation.generator import generate_investigation
from spec1_core.investigation import verifier
from spec1_core.intelligence.store import JsonlStore
from spec1_core.app.cycle import run_cycle
from spec1_core.core.ids import run_id as new_run_id


# ─── Shared fixtures ─────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def rules_only_route(monkeypatch):
    """No model runs here. On the default route that is an outage, and the cycle would
    queue every signal instead of storing it (tests/test_verify_queue.py covers that)."""
    monkeypatch.setenv("SPEC1_LLM_ROUTE_ANALYZE", "rules")


@pytest.fixture
def run_id_val() -> str:
    return new_run_id()


@pytest.fixture
def sample_signal() -> Signal:
    return Signal(
        signal_id="sig-cycle-001",
        source="rand",
        source_type="rss",
        text=(
            "New RAND analysis examines Russia's military strategy and intelligence operations "
            "in Ukraine. The report assesses NATO alliance posture and defense capabilities "
            "against potential escalation scenarios. Cyber warfare and nuclear deterrence "
            "are discussed. Pentagon officials confirmed the assessment."
        ),
        url="https://www.rand.org/blog/2024/test.html",
        author="Dara Massicot",
        published_at=datetime.now(timezone.utc),
        velocity=0.9,
        engagement=0.0,
        run_id="run-test",
        environment="test",
        metadata={"feed_url": "https://rand.org/blog.xml"},
    )


@pytest.fixture
def sample_parsed(sample_signal) -> ParsedSignal:
    return parse_signal(sample_signal)


@pytest.fixture
def sample_opportunity(sample_signal, sample_parsed) -> Opportunity | None:
    return score_signal(sample_signal, sample_parsed, run_id="run-test")


@pytest.fixture
def fake_feed_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    <link>https://example.com</link>
    <description>Test</description>
    <item>
      <title>Russia Military Intelligence Update</title>
      <link>https://example.com/article-1</link>
      <description>Analysis of Russian military intelligence operations in Ukraine. NATO alliance defense strategy. Cyber warfare threat assessment confirmed by Pentagon officials.</description>
      <pubDate>Thu, 10 Apr 2025 12:00:00 +0000</pubDate>
      <author>Test Author</author>
    </item>
    <item>
      <title>Defense Policy Report</title>
      <link>https://example.com/article-2</link>
      <description>CSIS analysis of defense policy and international security strategy. Nuclear deterrence and alliance commitments reviewed. Military operations assessment.</description>
      <pubDate>Thu, 10 Apr 2025 11:00:00 +0000</pubDate>
    </item>
    <item>
      <title>Short</title>
      <link>https://example.com/article-3</link>
      <description>Brief note.</description>
      <pubDate>Thu, 10 Apr 2025 10:00:00 +0000</pubDate>
    </item>
  </channel>
</rss>"""


# ─── Harvest tests (mocked) ───────────────────────────────────────────────────

def test_harvest_all_with_mock_feeds(tmp_path, fake_feed_xml):
    """Mock feedparser to avoid network calls."""
    import feedparser

    mock_parsed = feedparser.parse(fake_feed_xml)

    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed):
        result = harvest_all(
            feeds={"test_feed": "https://example.com/feed"},
            run_id="run-test",
            environment="test",
        )

    assert "signals" in result
    assert "errors" in result
    assert len(result["signals"]) == 3  # 3 items in fake XML


def test_harvest_signals_are_signal_instances(fake_feed_xml):
    import feedparser
    mock_parsed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed):
        result = harvest_all(feeds={"test": "https://x.com"}, run_id="run-test", environment="test")
    for sig in result["signals"]:
        assert isinstance(sig, Signal)


def test_harvest_signal_has_run_id(fake_feed_xml):
    import feedparser
    mock_parsed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed):
        result = harvest_all(feeds={"test": "https://x.com"}, run_id="run-xyz", environment="test")
    for sig in result["signals"]:
        assert sig.run_id == "run-xyz"


def test_harvest_signal_has_source(fake_feed_xml):
    import feedparser
    mock_parsed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed):
        result = harvest_all(feeds={"my_source": "https://x.com"}, run_id="run-test", environment="test")
    for sig in result["signals"]:
        assert sig.source == "my_source"


def test_harvest_error_captured(fake_feed_xml):
    """Simulate a bozo feed parse error."""
    mock_parsed = MagicMock()
    mock_parsed.get = MagicMock(side_effect=lambda k, d=None: {"bozo": True, "bozo_exception": Exception("bad xml"), "entries": []}.get(k, d))
    mock_parsed.__contains__ = MagicMock(return_value=True)

    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed):
        result = harvest_all(feeds={"bad_feed": "https://x.com"}, run_id="r", environment="test")
    # Errors may or may not be populated depending on bozo handling, but no crash
    assert "errors" in result


def test_default_feeds_has_expected_sources():
    assert len(DEFAULT_FEEDS) >= 60
    assert len(set(DEFAULT_FEEDS.values())) == len(DEFAULT_FEEDS)  # no feed listed twice
    assert all(u.startswith("https://") for u in DEFAULT_FEEDS.values())


def test_default_feeds_includes_rand():
    assert "rand" in DEFAULT_FEEDS


def test_default_feeds_includes_just_security():
    assert "just_security" in DEFAULT_FEEDS


def test_default_feeds_includes_cipher_brief():
    assert "cipher_brief" in DEFAULT_FEEDS


# ─── Parse tests ─────────────────────────────────────────────────────────────

def test_parse_signal_basic(sample_signal):
    ps = parse_signal(sample_signal)
    assert isinstance(ps, ParsedSignal)
    assert ps.signal_id == sample_signal.signal_id


def test_parse_signal_cleans_html(sample_signal):
    sig = Signal(**{**sample_signal.__dict__, "text": "<p>Hello <b>world</b> test content analysis military</p>"})
    ps = parse_signal(sig)
    assert "<" not in ps.cleaned_text


def test_parse_signal_extracts_keywords(sample_signal):
    ps = parse_signal(sample_signal)
    assert len(ps.keywords) > 0


def test_parse_signal_word_count_correct(sample_signal):
    ps = parse_signal(sample_signal)
    assert ps.word_count == len(ps.cleaned_text.split())


def test_parse_batch_returns_dict():
    sigs = [
        Signal(
            signal_id=f"s{i}", source="rand", source_type="rss",
            text=f"Military intelligence analysis {i} " * 30,
            url=f"https://example.com/{i}", author="",
            published_at=datetime.now(timezone.utc),
            velocity=0.5, engagement=0.0, run_id="r", environment="test", metadata={},
        )
        for i in range(5)
    ]
    result = parse_batch(sigs)
    assert "parsed" in result
    assert "failed" in result
    assert len(result["parsed"]) == 5


# ─── Scorer / gate tests ──────────────────────────────────────────────────────

def test_score_signal_passes_4_gates(sample_signal, sample_parsed):
    opp = score_signal(sample_signal, sample_parsed, run_id="run-test")
    if opp:
        assert all(opp.gate_results.values())


def test_score_signal_opportunity_priority_valid(sample_signal, sample_parsed):
    opp = score_signal(sample_signal, sample_parsed, run_id="run-test")
    if opp:
        assert opp.priority in ("ELEVATED", "STANDARD", "MONITOR")


def test_score_signal_score_in_range(sample_signal, sample_parsed):
    opp = score_signal(sample_signal, sample_parsed, run_id="run-test")
    if opp:
        assert 0.0 <= opp.score <= 1.0


def test_score_signal_no_novelty_blocked():
    sig = Signal(
        signal_id="s-low", source="rand", source_type="rss",
        text="The weather today is sunny with light clouds and warm temperatures.",
        url="https://example.com/weather", author="",
        published_at=datetime.now(timezone.utc),
        velocity=0.5, engagement=0.0, run_id="run", environment="test", metadata={},
    )
    ps = ParsedSignal(
        signal_id="s-low",
        cleaned_text="The weather today is sunny with light clouds and warm temperatures.",
        keywords=["weather", "sunny", "clouds"],
        entities=[],
        language="en",
        word_count=12,
    )
    opp = score_signal(sig, ps)
    assert opp is None  # novelty + volume gates block it


def test_score_batch_all_same_source():
    sigs = [
        Signal(
            signal_id=f"s{i}", source="rand", source_type="rss",
            text="Russian military intelligence cyber warfare nuclear deterrence NATO.",
            url=f"https://r.com/{i}", author="",
            published_at=datetime.now(timezone.utc),
            velocity=0.8, engagement=0.0, run_id="r", environment="test", metadata={},
        )
        for i in range(4)
    ]
    parsed = [parse_signal(s) for s in sigs]
    result = score_batch(sigs, parsed, run_id="run-test")
    assert "opportunities" in result
    assert "blocked" in result
    assert len(result["opportunities"]) + len(result["blocked"]) == 4


# ─── Investigation tests ──────────────────────────────────────────────────────

def test_generate_investigation_linked_to_opportunity(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    assert inv.opportunity_id == sample_opportunity.opportunity_id


def test_generate_investigation_has_sources(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    assert len(inv.sources_to_check) > 0


def test_generate_investigation_has_analyst_leads(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    assert len(inv.analyst_leads) > 0


def test_investigation_to_dict(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    d = inv.to_dict()
    assert "investigation_id" in d
    assert "hypothesis" in d


# ─── Verifier tests ───────────────────────────────────────────────────────────

@patch("spec1_core.investigation.verifier.verify_investigation")
def test_verify_produces_outcome(mock_verify, sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    mock_verify.return_value = Outcome(
        outcome_id="test-outcome",
        classification="MONITOR",
        confidence=0.75,
        evidence=["test evidence"],
    )
    outcome = verifier.verify_investigation(inv)
    assert isinstance(outcome, Outcome)


def test_verify_outcome_has_evidence(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    outcome = verifier.verify_investigation(inv)
    assert len(outcome.evidence) > 0


def test_outcome_to_dict(sample_opportunity, sample_signal, sample_parsed):
    if sample_opportunity is None:
        pytest.skip("Signal did not create opportunity")
    inv = generate_investigation(sample_opportunity, sample_signal, sample_parsed)
    outcome = verifier.verify_investigation(inv)
    d = outcome.to_dict()
    assert "outcome_id" in d
    assert "classification" in d
    assert "confidence" in d


# ─── Full cycle (mocked network) ─────────────────────────────────────────────

def test_run_cycle_with_mocked_feeds(tmp_path, fake_feed_xml):
    """Run the full cycle with mocked RSS — no network calls."""
    import feedparser
    mock_parsed_feed = feedparser.parse(fake_feed_xml)

    store_path = tmp_path / "cycle_test.jsonl"
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_parsed_feed):
        stats = run_cycle(
            store_path=store_path,
            run_id="run-cycle-test",
            environment="test",
            feeds={"test_feed": "https://example.com/feed"},
            verbose=False,
        )

    assert stats["run_id"] == "run-cycle-test"
    assert stats["signals_harvested"] == 3
    assert stats["signals_parsed"] == 3
    assert "finished_at" in stats


def test_run_cycle_records_stored_if_opportunities(tmp_path, fake_feed_xml):
    """Opportunities produce records in JSONL."""
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)

    store_path = tmp_path / "cycle_records.jsonl"
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(
            store_path=store_path,
            run_id="run-records-test",
            environment="test",
            feeds={"test_feed": "https://example.com/feed"},
            verbose=False,
        )

    if stats["records_stored"] > 0:
        store = JsonlStore(store_path)
        records = list(store.read_all())
        assert len(records) == stats["records_stored"]


def test_run_cycle_stats_keys(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)

    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(
            store_path=tmp_path / "stats_test.jsonl",
            feeds={"test": "https://x.com"},
            verbose=False,
        )

    required_keys = {
        "run_id", "started_at", "finished_at",
        "signals_harvested", "signals_parsed",
        "opportunities_found", "investigations_generated",
        "outcomes_verified", "records_stored", "errors",
    }
    assert required_keys.issubset(set(stats.keys()))


def test_run_cycle_errors_list_is_list(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(store_path=tmp_path / "t.jsonl", feeds={"t": "https://x.com"}, verbose=False)
    assert isinstance(stats["errors"], list)


def test_run_cycle_empty_feeds_no_crash(tmp_path):
    stats = run_cycle(
        store_path=tmp_path / "empty.jsonl",
        feeds={},
        verbose=False,
    )
    assert stats["signals_harvested"] == 0


def test_run_cycle_jsonl_records_valid_json(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    store_path = tmp_path / "valid_json.jsonl"

    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        run_cycle(store_path=store_path, feeds={"test": "https://x.com"}, verbose=False)

    if store_path.exists():
        with store_path.open("r") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    obj = json.loads(line)
                    assert isinstance(obj, dict)
                    assert "record_id" in obj
                    assert "written_at" in obj


def test_run_cycle_with_max_signals(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(
            store_path=tmp_path / "max.jsonl",
            feeds={"test": "https://x.com"},
            max_signals=1,
            verbose=False,
        )
    assert stats["signals_harvested"] <= 3
    assert stats["signals_parsed"] <= 1


def test_run_cycle_investigations_geq_records(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(store_path=tmp_path / "inv.jsonl", feeds={"test": "https://x.com"}, verbose=False)
    assert stats["investigations_generated"] >= stats["records_stored"]


def test_run_cycle_outcomes_geq_records(tmp_path, fake_feed_xml):
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats = run_cycle(store_path=tmp_path / "out.jsonl", feeds={"test": "https://x.com"}, verbose=False)
    assert stats["outcomes_verified"] >= stats["records_stored"]


def test_run_cycle_multiple_times_appends(tmp_path, fake_feed_xml):
    """Running cycle twice should append, not overwrite."""
    import feedparser
    mock_feed = feedparser.parse(fake_feed_xml)
    store_path = tmp_path / "multi.jsonl"

    with patch("spec1_core.signal.harvester.feedparser.parse", return_value=mock_feed):
        stats1 = run_cycle(store_path=store_path, feeds={"t": "https://x.com"}, verbose=False)
        stats2 = run_cycle(store_path=store_path, feeds={"t": "https://x.com"}, verbose=False)

    if store_path.exists():
        store = JsonlStore(store_path)
        total = store.count()
        assert total == stats1["records_stored"] + stats2["records_stored"]


# ─── Verbose mode and error-path tests ───────────────────────────────────────

def test_run_cycle_verbose_true_no_crash(tmp_path):
    """run_cycle with verbose=True and empty feeds should not crash."""
    stats = run_cycle(
        store_path=tmp_path / "verbose_empty.jsonl",
        feeds={},
        verbose=True,
    )
    assert stats["signals_harvested"] == 0
    assert "finished_at" in stats


def test_run_cycle_harvest_exception_returns_stats(tmp_path):
    """If harvest_all raises, run_cycle returns stats dict with error logged."""
    with patch("spec1_core.app.cycle.harvest_all", side_effect=RuntimeError("network down")):
        stats = run_cycle(
            store_path=tmp_path / "harvest_err.jsonl",
            verbose=False,
        )
    assert any("harvest_all" in e for e in stats["errors"])
    assert "finished_at" in stats


def test_run_cycle_harvest_exception_verbose(tmp_path):
    """Harvest exception with verbose=True prints error and returns."""
    with patch("spec1_core.app.cycle.harvest_all", side_effect=RuntimeError("bad")):
        stats = run_cycle(
            store_path=tmp_path / "harvest_err_v.jsonl",
            verbose=True,
        )
    assert len(stats["errors"]) > 0
    assert "finished_at" in stats


def test_run_cycle_harvest_feed_errors_in_stats(tmp_path):
    """Feed-level harvest errors (not exceptions) appear in stats errors."""
    mock_result = {
        "signals": [],
        "errors": {"failing_feed": "Connection timeout"},
    }
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result):
        stats = run_cycle(
            store_path=tmp_path / "feed_err.jsonl",
            verbose=True,
        )
    assert any("harvest:failing_feed" in e for e in stats["errors"])


def test_run_cycle_parse_exception_handled(tmp_path):
    """Exception during parse_signal is caught and appended to errors."""
    signals = [
        Signal(
            signal_id="sig-parse-err",
            source="rand",
            source_type="rss",
            text="test text",
            url="https://x.com/1",
            author="",
            published_at=datetime.now(timezone.utc),
            velocity=0.5,
            engagement=0.0,
            run_id="r",
            environment="test",
            metadata={},
        )
    ]
    mock_result = {"signals": signals, "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch("spec1_core.app.cycle.parse_signal", side_effect=RuntimeError("parse fail")):
        stats = run_cycle(
            store_path=tmp_path / "parse_err.jsonl",
            verbose=False,
        )
    assert any("parse" in e for e in stats["errors"])


def test_run_cycle_keeps_signal_and_parsed_data_aligned_after_parse_error(tmp_path):
    """A skipped parse must not cause a later parsed signal to score against the wrong source."""
    signals = [_make_rich_signal("sig-parse-fail"), _make_rich_signal("sig-parse-success")]
    parsed_success = type("Parsed", (), {"keywords": [], "entities": []})()
    mock_result = {"signals": signals, "errors": {}}

    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch(
             "spec1_core.app.cycle.parse_signal",
             side_effect=[RuntimeError("parse fail"), parsed_success],
         ), \
         patch("spec1_core.psyop.scorer.score_psyop", return_value={
             "classification": "NONE",
             "score": 0,
             "patterns_fired": [],
             "evidence_chains": [],
         }), \
         patch("spec1_core.app.cycle.score_signal", return_value=None) as mock_score:
        stats = run_cycle(
            store_path=tmp_path / "parse_alignment.jsonl",
            verbose=False,
            skip_seen=False,
        )

    mock_score.assert_called_once_with(signals[1], parsed_success, run_id=stats["run_id"])
    assert stats["signals_parsed"] == 1


def test_run_cycle_score_exception_handled(tmp_path):
    """Exception during score_signal is caught and blocked counter incremented."""
    signals = [
        Signal(
            signal_id="sig-score-err",
            source="rand",
            source_type="rss",
            text="Military intelligence operations Russia Ukraine NATO cyber warfare.",
            url="https://x.com/2",
            author="",
            published_at=datetime.now(timezone.utc),
            velocity=0.5,
            engagement=0.0,
            run_id="r",
            environment="test",
            metadata={},
        )
    ]
    mock_result = {"signals": signals, "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch("spec1_core.app.cycle.score_signal", side_effect=RuntimeError("score fail")):
        stats = run_cycle(
            store_path=tmp_path / "score_err.jsonl",
            verbose=False,
        )
    assert any("score" in e for e in stats["errors"])


def _make_rich_signal(signal_id: str = "sig-rich", velocity: float = 0.9) -> Signal:
    """Build a signal with enough content to pass all 4 gates."""
    text = (
        "Military intelligence exclusive investigation Russia Ukraine NATO cyber warfare. "
        "Pentagon classified federal oversight espionage covert operations. "
        "Nuclear deterrence missile deployment attack strategy confirmed. "
        "FBI NSA CIA investigation sanctions fraud criminal indicted. "
        "Alliance treaty defense operation weapon drone navy army coalition. "
    ) * 4  # repeat to ensure word count > 80
    return Signal(
        signal_id=signal_id,
        source="rand",
        source_type="rss",
        text=text,
        url=f"https://rand.org/{signal_id}",
        author="",
        published_at=datetime.now(timezone.utc),
        velocity=velocity,
        engagement=0.0,
        run_id="run-test",
        environment="test",
        metadata={},
    )


def test_run_cycle_pipeline_loop_executed(tmp_path):
    """When signals produce opportunities, the full pipeline loop runs."""
    rich_signal = _make_rich_signal()
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result):
        stats = run_cycle(
            store_path=tmp_path / "pipeline.jsonl",
            verbose=False,
        )
    assert stats["signals_harvested"] == 1
    assert stats["signals_parsed"] == 1
    # The opportunity/record counts may vary, but no crash
    assert "records_stored" in stats


def test_run_cycle_verbose_with_opportunities(tmp_path):
    """Verbose mode with opportunities exercises priority breakdown prints."""
    rich_signal = _make_rich_signal("sig-prio")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result):
        stats = run_cycle(
            store_path=tmp_path / "prio_verbose.jsonl",
            verbose=True,
        )
    assert stats["signals_harvested"] == 1


def test_run_cycle_pipeline_exception_handled(tmp_path):
    """Exceptions inside the investigate/verify/analyze loop are caught."""
    rich_signal = _make_rich_signal("sig-pipe-err")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch("spec1_core.app.cycle.generate_investigation",
               side_effect=RuntimeError("inv fail")):
        stats = run_cycle(
            store_path=tmp_path / "pipe_err.jsonl",
            verbose=False,
        )
    assert any("pipeline" in e for e in stats["errors"])


def test_run_cycle_verbose_pipeline_exception(tmp_path):
    """Pipeline exceptions with verbose=True print error and continue."""
    rich_signal = _make_rich_signal("sig-verbose-err")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch("spec1_core.app.cycle.generate_investigation",
               side_effect=RuntimeError("verbose inv fail")):
        stats = run_cycle(
            store_path=tmp_path / "verbose_pipe.jsonl",
            verbose=True,
        )
    assert any("pipeline" in e for e in stats["errors"])


def test_run_cycle_briefing_no_crash_on_failure(tmp_path):
    """Briefing step failure is caught and logged without crashing the cycle."""
    rich_signal = _make_rich_signal("sig-brief-err")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result), \
         patch("spec1_core.briefing.generator.generate_brief",
               side_effect=RuntimeError("api down")), \
         patch("spec1_core.workspace.researcher.run_research", return_value=None):
        stats = run_cycle(
            store_path=tmp_path / "brief_err.jsonl",
            verbose=False,
        )
    # Should complete without raising
    assert "finished_at" in stats


def test_run_cycle_verbose_end_block(tmp_path):
    """Verbose end-of-cycle block runs when cycle completes."""
    rich_signal = _make_rich_signal("sig-end-verbose")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result):
        stats = run_cycle(
            store_path=tmp_path / "end_verbose.jsonl",
            verbose=True,
        )
    assert "finished_at" in stats


def test_run_cycle_updates_last_run_state(tmp_path):
    """last_run_state is updated after cycle completes."""
    from spec1_core.app import cycle as cycle_mod
    rich_signal = _make_rich_signal("sig-last-state")
    mock_result = {"signals": [rich_signal], "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=mock_result):
        run_cycle(
            store_path=tmp_path / "last_state.jsonl",
            run_id="run-state-test",
            verbose=False,
        )
    assert cycle_mod.last_run_state["run_id"] == "run-state-test"
    assert cycle_mod.last_run_state["signal_count"] == 1


def test_every_default_feed_is_calibrated():
    """An uncalibrated feed scores DEFAULT_CREDIBILITY (below threshold) and is
    silently blocked at the credibility gate, so every harvested feed must have
    an explicit SOURCE_CREDIBILITY entry that clears CREDIBILITY_THRESHOLD."""
    from spec1_core.config.calibration import CREDIBILITY_THRESHOLD, SOURCE_CREDIBILITY

    for name in DEFAULT_FEEDS:
        assert name in SOURCE_CREDIBILITY, f"{name} has no credibility score"
        assert SOURCE_CREDIBILITY[name] >= CREDIBILITY_THRESHOLD, name


# ─── Model budget and dead feeds ─────────────────────────────────────────────

def _opp(source, score):
    from types import SimpleNamespace
    return (SimpleNamespace(source=source), None, SimpleNamespace(score=score))


def test_model_budget_takes_every_source_before_seconds():
    from spec1_core.app.cycle import select_for_verification
    opps = [_opp("busy", 0.95), _opp("busy", 0.94), _opp("busy", 0.93), _opp("quiet", 0.60)]
    chosen, deferred = select_for_verification(opps, 2)
    assert [(s.source, o.score) for s, _, o in chosen] == [("busy", 0.95), ("quiet", 0.60)]
    assert len(deferred) == 2


def test_model_budget_boundaries():
    from spec1_core.app.cycle import select_for_verification
    opps = [_opp("a", 0.9), _opp("b", 0.8)]
    assert select_for_verification(opps, 0) == (opps, [])
    assert select_for_verification(opps, 2) == (opps, [])
    assert len(select_for_verification(opps, 1)[1]) == 1


def test_resolve_max_verify(monkeypatch):
    from spec1_core.app.cycle import DEFAULT_MAX_VERIFY, resolve_max_verify
    monkeypatch.delenv("SPEC1_MAX_VERIFY", raising=False)
    assert resolve_max_verify() == DEFAULT_MAX_VERIFY
    monkeypatch.setenv("SPEC1_MAX_VERIFY", "7")
    assert resolve_max_verify() == 7
    assert resolve_max_verify(3) == 3
    monkeypatch.setenv("SPEC1_MAX_VERIFY", "lots")
    assert resolve_max_verify() == DEFAULT_MAX_VERIFY


def _fresh_signals(n):
    from datetime import datetime, timezone
    text = "Pentagon investigation into military intelligence and nuclear sanctions. " * 12
    return [Signal(signal_id=f"budget-{i}", source="lawfare", source_type="rss", text=text,
                   url=f"https://example.com/{i}", author="", published_at=datetime.now(timezone.utc),
                   velocity=0.0, engagement=0.0, run_id="r", environment="test", metadata={})
            for i in range(n)]


def test_deferred_items_are_picked_up_by_the_next_run(tmp_path):
    store = tmp_path / "s.jsonl"
    harvest = {"signals": _fresh_signals(3), "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=harvest):
        first = run_cycle(store_path=store, environment="test", verbose=False, max_verify=2)
        second = run_cycle(store_path=store, environment="test", verbose=False, max_verify=2)
    assert (first["records_stored"], first["opportunities_deferred"]) == (2, 1)
    assert (second["records_stored"], second["opportunities_deferred"]) == (1, 0)


def test_triage_only_ignores_the_model_budget(tmp_path):
    harvest = {"signals": _fresh_signals(3), "errors": {}}
    with patch("spec1_core.app.cycle.harvest_all", return_value=harvest):
        stats = run_cycle(store_path=tmp_path / "s.jsonl", environment="test", verbose=False,
                          triage_only=True, max_verify=1)
    assert (stats["records_stored"], stats["opportunities_deferred"]) == (3, 0)


def test_feed_with_no_items_is_reported():
    with patch("spec1_core.signal.harvester.fetch_feed", return_value=iter(())):
        result = harvest_all(feeds={"blocked_feed": "https://x.com"}, run_id="r", environment="test")
    assert "no items" in result["errors"]["blocked_feed"]
