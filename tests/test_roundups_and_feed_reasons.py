# @domain:   intelligence
# @module:   test_roundups_and_feed_reasons
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Roundup pages are held back, empty feeds say why, and the daily run covers the lanes."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import feedparser
import pytest

from spec1_core.schemas.models import Signal
from spec1_core.signal.harvester import harvest_all
from spec1_core.signal.parser import parse_signal
from spec1_core.signal.roundups import is_roundup
from spec1_core.signal.scorer import evaluate_gates, score_signal
from spec1_labels import BLOCKED_ROUNDUP
from spec1_lanes.registry import LANES

BODY = " The navy and army face a missile and drone threat from Russia and China." * 30


def signal(source: str, title: str) -> Signal:
    return Signal(
        signal_id="sig-1", source=source, source_type="rss", text=title + BODY,
        url="https://example.com/a", author="", published_at=datetime.now(timezone.utc),
        velocity=0.0, engagement=0.0, run_id="run-test", environment="test",
        metadata={"title": title},
    )


@pytest.mark.parametrize(("source", "title"), [
    ("usni_news", "USNI News Western Pacific Pulse: Dec. 25, 2026"),
    ("usni_news", "USNI News 2026 Dateline Tracker"),
    ("usni_news", "USNI News Fleet and Marine Tracker: Dec. 21, 2026"),
    ("small_wars_journal", "12/25/26 National Security and Korean News and Commentary"),
    ("just_security", "Early Edition: December 22, 2026"),
    ("un_news", "World News in Brief: Deadly attacks in Ukraine"),
])
def test_a_standing_roundup_is_held_back_and_logged(source: str, title: str) -> None:
    sig = signal(source, title)
    parsed = parse_signal(sig)
    evaluation = evaluate_gates(sig, parsed)
    assert score_signal(sig, parsed) is None
    assert evaluation["failed_gates"] == [BLOCKED_ROUNDUP]
    assert all(gate["passed"] for gate in evaluation["gates"].values())


@pytest.mark.parametrize(("source", "title"), [
    ("usni_news", "Navy orders new missile tracker for destroyers"),
    ("lawfare", "What AI Chip Tracking Can (and Cannot) Do"),
    ("courthouse_news", "Immigrants disappeared from online tracker"),
    ("small_wars_journal", "Mexico City: The Bubble, the Periphery"),
])
def test_an_ordinary_story_still_passes(source: str, title: str) -> None:
    sig = signal(source, title)
    assert not is_roundup(sig)
    assert score_signal(sig, parse_signal(sig)) is not None


@pytest.mark.parametrize(("answer", "reason"), [
    ({"status": 403, "bozo": True, "bozo_exception": "bad token", "entries": []},
     "refused the request (HTTP 403)"),
    ({"bozo": True, "bozo_exception": "bad token", "entries": []},
     "not a readable feed (bad token)"),
    ({"bozo": False, "entries": []}, "works but lists no items right now"),
])
def test_an_empty_feed_says_why(answer: dict, reason: str) -> None:
    with patch("spec1_core.signal.harvester._parse_feed",
               return_value=feedparser.FeedParserDict(answer)):
        result = harvest_all(feeds={"some_feed": "https://example.com"})
    assert result["signals"] == []
    assert reason in result["errors"]["some_feed"]


def test_the_daily_run_covers_every_other_lane_before_it_commits() -> None:
    path = Path(__file__).parent.parent / ".github" / "workflows" / "run-cycle.yml"
    text = path.read_text(encoding="utf-8")
    lanes = text.index("- name: Run the other lanes")
    commit = text.index("- name: Commit outputs to data branch")
    assert text.index("- name: Run cycle (triage only)") < lanes < commit
    step = text[lanes:commit]
    # A dead source must never cost the day's data.
    assert "continue-on-error: true" in step
    named = step.split("for lane in ")[1].split(";")[0].split()
    assert sorted(named) == sorted(set(LANES) - {"news"})
