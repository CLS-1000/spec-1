# @domain:   publisher
# @module:   test_briefing
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core/schemas

"""Tests for the SPEC-1 briefing module."""

from __future__ import annotations

import re
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


# ─── Fixtures ─────────────────────────────────────────────────────────────────

REQUIRED_SECTIONS = [
    "## SPEC-1 DAILY BRIEF",
    "### Executive Summary",
    "### Elevated Signals",
    "### Domain Briefings",
    "### Story Leads",
    "### Watch List",
    "### Signal Notes",
]

# A realistic body paragraph: model briefs below writer.BRIEF_MIN_WORDS are
# rejected as degenerate, so sample briefs need real length.
BODY_PARAGRAPH = (
    "Committee staff confirmed that the appropriations package moved out of the joint "
    "subcommittee on a party-line vote after two amendments were withdrawn. The lead "
    "sponsor said the revised language narrows the reporting window for agency contracts "
    "from ninety days to thirty, and the fiscal office estimates the change adds no new "
    "general fund cost. Opponents argued the shorter window favours incumbent vendors who "
    "already hold master agreements, and a coalition of county clerks filed written "
    "testimony asking for a delayed effective date. Two of the three named vendors appear "
    "in state campaign finance records as donors to members of the subcommittee during the "
    "last cycle, which is a disclosure question worth putting to the sponsor directly. The "
    "floor vote is expected within the week; the governor has not said whether she will "
    "sign. Primary documents are the committee agenda, the fiscal impact statement, the "
    "recorded vote and the written testimony file, all of which are posted on the "
    "legislature's public site and can be cited by measure number. Confidence in the "
    "sequence of events is high; confidence in motive is low and should not be stated as "
    "fact."
)

SAMPLE_BRIEF = "\n".join([
    "## SPEC-1 DAILY BRIEF — 2026-04-11",
    "",
    "### Executive Summary",
    "Three things happened. They mean something. Uncertainty remains.",
    BODY_PARAGRAPH,
    "",
    "### Elevated Signals",
    "No elevated signals today.",
    "",
    "### Domain Briefings",
    "",
    "**Geopolitics**",
    "Patterns observed.",
    "",
    "**Cyber / Info Ops**",
    "Attribution confidence low.",
    "",
    "### Story Leads",
    "",
    "**LEAD: Test Lead**",
    "Signal: war_on_the_rocks",
    "The question: What happened?",
    "Who to call: DoD spokesperson",
    "Documents to request: FOIA",
    "Window: 24hrs",
    "Confidence: MEDIUM",
    "",
    "### Watch List — Tomorrow",
    "- Watch thing 1",
    "",
    "### Signal Notes",
    "Collection quality was acceptable today.",
])


def make_record(
    source: str = "war_on_the_rocks",
    classification: str = "Investigate",
    confidence: float = 0.65,
    priority: str = "STANDARD",
) -> dict:
    return {
        "record_id": f"rec-{source}-test",
        "pattern": f"[{priority}] Test pattern | gates=credibility+volume",
        "classification": classification,
        "confidence": confidence,
        "source_weight": 0.85,
        "analyst_weight": 0.80,
        "run_id": "run-brief-test",
        "signal_id": f"sig-{source}",
        "signal_source": source,
        "signal_url": f"https://{source}.com/article",
        "environment": "production",
        "opportunity_id": f"opp-{source}",
        "opportunity_score": 0.72,
        "opportunity_priority": priority,
        "gate_results": {"credibility": True, "volume": True, "velocity": True, "novelty": True},
        "investigation_id": "inv-test",
        "hypothesis": "Test hypothesis.",
        "outcome_classification": classification,
        "outcome_confidence": confidence,
    }


def make_cycle_stats(records_stored: int = 5) -> dict:
    return {
        "run_id": "run-brief-test",
        "started_at": "2026-04-11T06:00:00+00:00",
        "finished_at": "2026-04-11T06:03:00+00:00",
        "signals_harvested": 245,
        "opportunities_found": 50,
        "records_stored": records_stored,
        "errors": [],
    }


def make_mock_claude_response(text: str) -> MagicMock:
    content_block = MagicMock()
    content_block.text = text
    response = MagicMock()
    response.content = [content_block]
    return response


# ─── generator.py — unit tests ────────────────────────────────────────────────

def test_generate_brief_returns_string():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, prompts = generator.generate_brief(records, stats)
    assert isinstance(brief, str)
    assert len(brief) > 0


def test_generate_brief_returns_prompts_text():
    from spec1_core.briefing.generator import generate_brief
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, prompts = generate_brief(records, stats)
    assert isinstance(prompts, str)
    assert "SYSTEM PROMPT" in prompts
    assert "USER PROMPT" in prompts


def test_generate_brief_contains_executive_summary():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, _ = generator.generate_brief(records, stats)
    assert "### Executive Summary" in brief


def test_generate_brief_contains_all_required_sections():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, _ = generator.generate_brief(records, stats)
    for section in REQUIRED_SECTIONS:
        assert section in brief, f"Missing section: {section}"


def test_generate_brief_story_leads_present_with_elevated():
    from spec1_core.briefing import generator
    records = [make_record(classification="CORROBORATED", priority="ELEVATED")]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, _ = generator.generate_brief(records, stats)
    assert "### Story Leads" in brief


def test_generate_brief_api_failure_returns_fallback():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.side_effect = Exception("API down")
            brief, _ = generator.generate_brief(records, stats)
    assert isinstance(brief, str)
    assert "## SPEC-1 DAILY BRIEF" in brief


def test_generate_brief_api_failure_no_exception():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.side_effect = RuntimeError("timeout")
            try:
                generator.generate_brief(records, stats)
            except Exception as exc:
                pytest.fail(f"generate_brief raised: {exc}")


def test_generate_brief_no_api_key_returns_fallback():
    from spec1_core.briefing.generator import generate_brief
    import os
    records = [make_record()]
    stats = make_cycle_stats()
    with patch.dict("os.environ", {}, clear=True):
        os.environ.pop("ANTHROPIC_API_KEY", None)
        brief, prompts = generate_brief(records, stats)
    assert "## SPEC-1 DAILY BRIEF" in brief
    assert "API key not configured" in brief
    # Prompts are still built without a key, so the brief can be written in Claude by hand.
    assert "## SYSTEM PROMPT" in prompts


def test_generate_brief_fallback_contains_date():
    from spec1_core.briefing.generator import _fallback_brief
    stats = make_cycle_stats()
    result = _fallback_brief(stats)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert today in result


def test_generate_brief_elevated_count_in_prompt():
    from spec1_core.briefing.generator import _build_prompt
    records = [
        make_record(classification="CORROBORATED"),
        make_record(classification="ESCALATE", source="rand"),
        make_record(classification="INVESTIGATE", source="defense_one"),
    ]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats)
    assert "ELEVATED SIGNALS (2)" in prompt


def test_generate_brief_standard_records_in_prompt():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record() for _ in range(5)]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats)
    assert "STANDARD SIGNALS" in prompt


def test_generate_brief_geo_count_in_prompt():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record(source="war_on_the_rocks"), make_record(source="rand")]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats)
    assert "Geopolitics 2" in prompt


def test_generate_brief_cyber_count_in_prompt():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record(source="cipher_brief"), make_record(source="just_security")]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats)
    assert "Cyber/Info Ops 2" in prompt


def test_format_record_contains_source():
    from spec1_core.briefing.generator import _format_record
    rec = make_record(source="war_on_the_rocks")
    result = _format_record(rec)
    assert "WAR_ON_THE_ROCKS" in result


def test_format_record_contains_confidence():
    from spec1_core.briefing.generator import _format_record
    rec = make_record(confidence=0.73)
    result = _format_record(rec)
    assert "confidence=0.73" in result


def test_format_record_contains_classification():
    from spec1_core.briefing.generator import _format_record
    rec = make_record(classification="ESCALATE")
    result = _format_record(rec)
    assert "classification=ESCALATE" in result


def test_classify_domain_cyber():
    from spec1_core.briefing.generator import _classify_domain
    assert _classify_domain({"signal_source": "cipher_brief"}) == "cyber"
    assert _classify_domain({"signal_source": "just_security"}) == "cyber"


def test_classify_domain_geo():
    from spec1_core.briefing.generator import _classify_domain
    assert _classify_domain({"signal_source": "war_on_the_rocks"}) == "geo"
    assert _classify_domain({"signal_source": "rand"}) == "geo"


def test_standard_top10_capped():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record(source="rand", confidence=i * 0.05) for i in range(20)]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats)
    # Prompt should reference at most 10 standard records
    assert "STANDARD SIGNALS — TOP 10 BY CONFIDENCE" in prompt


# ─── writer.py — unit tests ───────────────────────────────────────────────────

def test_write_brief_creates_dated_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        path = writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        assert Path(path).exists()
        assert "2026-04-11" in path
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_creates_latest_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        latest = writer.BRIEFS_DIR / "spec1_brief_latest.md"
        assert latest.exists()
        assert latest.read_text(encoding="utf-8").startswith(SAMPLE_BRIEF)
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_dated_file_content(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        path = writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        content = Path(path).read_text(encoding="utf-8")
        assert content.startswith(SAMPLE_BRIEF)
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_appends_index(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        writer.write_brief(SAMPLE_BRIEF, "run-002", "2026-04-12T06:00:00+00:00")
        index = writer.BRIEFS_DIR / "brief_index.jsonl"
        lines = [l for l in index.read_text().splitlines() if l.strip()]
        assert len(lines) == 2
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_index_has_correct_fields(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        index = writer.BRIEFS_DIR / "brief_index.jsonl"
        entry = json.loads(index.read_text().strip())
        assert entry["run_id"] == "run-001"
        assert entry["date"] == "2026-04-11"
        assert "filepath" in entry
        assert "word_count" in entry
        assert "timestamp" in entry
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_word_count_in_index(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        index = writer.BRIEFS_DIR / "brief_index.jsonl"
        entry = json.loads(index.read_text().strip())
        assert entry["word_count"] == len(SAMPLE_BRIEF.split())
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_returns_filepath_string(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        result = writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        assert isinstance(result, str)
        assert result.endswith(".md")
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_creates_dir_if_missing(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    briefs_dir = tmp_path / "new_briefs_dir"
    writer.BRIEFS_DIR = briefs_dir
    try:
        assert not briefs_dir.exists()
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        assert briefs_dir.exists()
    finally:
        writer.BRIEFS_DIR = original_dir


# ─── writer.py — prompts artifact tests ──────────────────────────────────────

def test_write_brief_with_prompts_creates_dated_prompts_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", SAMPLE_PROMPTS)
        assert (writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md").exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_with_prompts_creates_latest_prompts_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", SAMPLE_PROMPTS)
        latest = writer.BRIEFS_DIR / "spec1_prompts_latest.md"
        assert latest.exists()
        assert "SPEC-1 Investigation Prompts" in latest.read_text(encoding="utf-8")
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_with_prompts_dated_file_content(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", SAMPLE_PROMPTS)
        content = (writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md").read_text(encoding="utf-8")
        assert "SPEC-1 Investigation Prompts" in content
        assert "2026-04-11" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_without_prompts_still_creates_prompts_files(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        assert (writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md").exists()
        assert (writer.BRIEFS_DIR / "spec1_prompts_latest.md").exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_uses_prompt_payload_when_brief_has_no_prompt_blocks(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    payload = "## SYSTEM PROMPT\n\nsystem text\n\n## USER PROMPT\n\nuser text"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", payload)
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "SPEC-1 Investigation Prompts" in content
        assert "## Prompt Payload" in content
        assert "## SYSTEM PROMPT" in content
        assert "## USER PROMPT" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_ignores_whitespace_prompt_payload_when_brief_has_no_prompt_blocks(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", "   \n\t  ")
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "## Prompt Payload" not in content
        assert "No Claude investigation prompts" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_latest_overwritten_each_run(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", "first prompts")
        writer.write_brief(SAMPLE_BRIEF, "run-002", "2026-04-12T06:00:00+00:00", "second prompts")
        latest = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "SPEC-1 Investigation Prompts — 2026-04-12" in latest
    finally:
        writer.BRIEFS_DIR = original_dir


# ─── API routes — brief endpoints ─────────────────────────────────────────────

# These served by the legacy spec1_core.api app until CLS-1000 F-04/F-05 removed it.
# They now run against spec1_api; the daily markdown brief moved from
# /api/v1/brief/latest|index|{date} to /api/v1/brief/daily/... (the old paths serve
# the world brief store in spec1_api). /api/v1/brief/prompts/latest kept its path.

@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.delenv("SPEC1_API_KEY", raising=False)
    monkeypatch.delenv("SPEC1_API_HOST", raising=False)
    with patch("spec1_api.main.start_scheduler"), \
         patch("spec1_api.main.stop_scheduler"), \
         patch("spec1_api.main.maybe_run_on_start"):
        from spec1_api.main import create_app
        with TestClient(create_app()) as c:
            yield c


def test_brief_latest_404_when_no_file(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    empty = tmp_path / "empty_briefs"
    empty.mkdir()
    with patch.object(_w, "BRIEFS_DIR", empty):
        r = api_client.get("/api/v1/brief/daily/latest")
    assert r.status_code == 404


def test_brief_latest_200_when_file_exists(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_test"
    briefs_dir.mkdir()
    (briefs_dir / "spec1_brief_latest.md").write_text(SAMPLE_BRIEF, encoding="utf-8")
    (briefs_dir / "brief_index.jsonl").write_text(
        json.dumps({"run_id": "run-t", "date": "2026-04-11",
                    "filepath": "x", "word_count": 10, "timestamp": "2026-04-11T00:00:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/latest")
    assert r.status_code == 200
    data = r.json()
    assert "brief" in data
    assert len(data["brief"]) > 0


def test_brief_latest_returns_run_id(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_runid"
    briefs_dir.mkdir()
    (briefs_dir / "spec1_brief_latest.md").write_text(SAMPLE_BRIEF, encoding="utf-8")
    (briefs_dir / "brief_index.jsonl").write_text(
        json.dumps({"run_id": "run-xyz", "date": "2026-04-11",
                    "filepath": "x", "word_count": 10, "timestamp": "2026-04-11T00:00:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/latest")
    assert r.json()["run_id"] == "run-xyz"


def test_brief_by_date_404_missing(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_date_miss"
    briefs_dir.mkdir()
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/2020-01-01")
    assert r.status_code == 404


def test_brief_by_date_200_when_exists(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_date_ok"
    briefs_dir.mkdir()
    (briefs_dir / "spec1_brief_2026-04-11.md").write_text(SAMPLE_BRIEF, encoding="utf-8")
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/2026-04-11")
    assert r.status_code == 200
    assert r.json()["brief"] == SAMPLE_BRIEF
    assert r.json()["date"] == "2026-04-11"


def test_brief_index_empty_list_when_no_file(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_empty_idx"
    briefs_dir.mkdir()
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/index")
    assert r.status_code == 200
    assert r.json() == []


def test_brief_index_returns_newest_first(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_idx_order"
    briefs_dir.mkdir()
    entries = [
        {"run_id": "run-1", "date": "2026-04-09", "filepath": "a", "word_count": 100, "timestamp": "t1"},
        {"run_id": "run-2", "date": "2026-04-10", "filepath": "b", "word_count": 200, "timestamp": "t2"},
        {"run_id": "run-3", "date": "2026-04-11", "filepath": "c", "word_count": 300, "timestamp": "t3"},
    ]
    (briefs_dir / "brief_index.jsonl").write_text(
        "\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8"
    )
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/daily/index")
    data = r.json()
    assert data[0]["run_id"] == "run-3"
    assert data[-1]["run_id"] == "run-1"


# ─── writer.py — prompts artifact tests ──────────────────────────────────────

SAMPLE_PROMPTS = "## SYSTEM PROMPT\n\nYou are an intelligence editor.\n"


def test_write_brief_creates_prompts_files_when_provided(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", prompts=SAMPLE_PROMPTS)
        dated = writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md"
        latest = writer.BRIEFS_DIR / "spec1_prompts_latest.md"
        assert dated.exists()
        assert latest.exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_file_content(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", prompts=SAMPLE_PROMPTS)
        dated = writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md"
        latest = writer.BRIEFS_DIR / "spec1_prompts_latest.md"
        # Content is now built by _build_prompts_doc (PR's extraction approach)
        assert "SPEC-1 Investigation Prompts" in dated.read_text(encoding="utf-8")
        assert "SPEC-1 Investigation Prompts" in latest.read_text(encoding="utf-8")
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_files_always_created(tmp_path):
    """write_brief always creates prompts files (extraction from brief)."""
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00")
        assert (writer.BRIEFS_DIR / "spec1_prompts_2026-04-11.md").exists()
        assert (writer.BRIEFS_DIR / "spec1_prompts_latest.md").exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_latest_overwritten(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-11T06:00:00+00:00", prompts="first prompts")
        writer.write_brief(SAMPLE_BRIEF, "run-002", "2026-04-12T06:00:00+00:00", prompts="second prompts")
        latest = writer.BRIEFS_DIR / "spec1_prompts_latest.md"
        # latest is always overwritten; content is extracted from brief
        assert "SPEC-1 Investigation Prompts — 2026-04-12" in latest.read_text(encoding="utf-8")
    finally:
        writer.BRIEFS_DIR = original_dir


# ─── writer.py invalid timestamp fallback test ────────────────────────────────

def test_write_brief_invalid_timestamp_falls_back_to_today(tmp_path):
    """write_brief falls back to today's date when timestamp is invalid."""
    from spec1_core.briefing import writer
    from datetime import datetime, timezone
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs_inv_ts"
    try:
        path = writer.write_brief(SAMPLE_BRIEF, "run-001", "NOT-A-VALID-TIMESTAMP")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        assert today in path
        assert Path(path).exists()
    finally:
        writer.BRIEFS_DIR = original_dir


# ─── _extract_prompts — unit tests ───────────────────────────────────────────

SAMPLE_BRIEF_WITH_PROMPTS = "\n".join([
    "## SPEC-1 DAILY BRIEF — 2026-04-12",
    "",
    "### Story Leads",
    "",
    "**LEAD: Pentagon Budget Leak**",
    "Signal: defense_one | pattern | confidence=0.82 | classification=Escalate",
    "The question: Who authorised the disclosure?",
    "Who to call: DoD spokesperson",
    "Documents to request: OSD budget filings FY2026",
    "Window: 48hrs",
    "Confidence: HIGH",
    "",
    "> **CLAUDE PROMPT:**",
    '> "You are an investigative journalist working this lead: Pentagon Budget Leak.',
    ">  The signal: defense_one, pattern, confidence=0.82.",
    ">  The core question: Who authorised the disclosure?",
    ">",
    ">  Step 1 — Draft a 3-paragraph background memo.",
    ">",
    ">  Step 2 — Write 5 specific questions for DoD spokesperson.",
    ">",
    ">  Step 3 — Write a FOIA request draft targeting OSD budget filings FY2026.",
    ">",
    '> Step 4 — Write a 150-word pitch memo for an editor meeting."',
    "",
    "**LEAD: Cyber Intrusion Pattern**",
    "Signal: cipher_brief | pattern | confidence=0.71 | classification=Investigate",
    "The question: Is this linked to prior campaigns?",
    "Who to call: CISA analyst",
    "Documents to request: DHS incident reports 2025-2026",
    "Window: 3 days",
    "Confidence: MEDIUM",
    "",
    "> **CLAUDE PROMPT:**",
    '> "You are an investigative journalist working this lead: Cyber Intrusion Pattern.',
    ">  The signal: cipher_brief, pattern, confidence=0.71.",
    ">  The core question: Is this linked to prior campaigns?",
    ">",
    ">  Step 1 — Draft a 3-paragraph background memo.",
    ">",
    ">  Step 2 — Write 5 specific questions for CISA analyst.",
    ">",
    ">  Step 3 — Write a FOIA request draft targeting DHS incident reports 2025-2026.",
    ">",
    '> Step 4 — Write a 150-word pitch memo for an editor meeting."',
])


def test_extract_prompts_empty_when_no_blocks():
    from spec1_core.briefing.writer import _extract_prompts
    result = _extract_prompts(SAMPLE_BRIEF)
    assert result == []


def test_extract_prompts_finds_all_blocks():
    from spec1_core.briefing.writer import _extract_prompts
    result = _extract_prompts(SAMPLE_BRIEF_WITH_PROMPTS)
    assert len(result) == 2


def test_extract_prompts_each_block_starts_with_marker():
    from spec1_core.briefing.writer import _extract_prompts
    result = _extract_prompts(SAMPLE_BRIEF_WITH_PROMPTS)
    for block in result:
        assert "**CLAUDE PROMPT:**" in block


def test_extract_prompts_block_contains_lead_title():
    from spec1_core.briefing.writer import _extract_prompts
    result = _extract_prompts(SAMPLE_BRIEF_WITH_PROMPTS)
    assert any("Pentagon Budget Leak" in b for b in result)
    assert any("Cyber Intrusion Pattern" in b for b in result)


# ─── writer.py — prompts file tests ──────────────────────────────────────────

def test_write_brief_creates_prompts_latest_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-12T06:00:00+00:00")
        prompts_latest = writer.BRIEFS_DIR / "spec1_prompts_latest.md"
        assert prompts_latest.exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_creates_prompts_dated_file(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-12T06:00:00+00:00")
        prompts_dated = writer.BRIEFS_DIR / "spec1_prompts_2026-04-12.md"
        assert prompts_dated.exists()
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_doc_contains_header(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-12T06:00:00+00:00")
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "# SPEC-1 Investigation Prompts" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_doc_with_blocks(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF_WITH_PROMPTS, "run-002", "2026-04-12T06:00:00+00:00")
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "## Prompt 1" in content
        assert "## Prompt 2" in content
        assert "**CLAUDE PROMPT:**" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_prompts_doc_no_blocks_placeholder(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        writer.write_brief(SAMPLE_BRIEF, "run-001", "2026-04-12T06:00:00+00:00")
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "No Claude investigation prompts" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_uses_payload_fallback_when_no_blocks(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        brief_no_blocks = "# Brief\n\nSome content with no blockquotes.\n"
        payload = "## SYSTEM PROMPT\n\nhello\n\n---\n\n## USER PROMPT\n\nworld\n"
        writer.write_brief(brief_no_blocks, "run-fb1", "2026-01-01T00:00:00", prompts=payload)
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "## Prompt Payload" in content
        assert "SYSTEM PROMPT" in content
        assert "USER PROMPT" in content
        assert "No Claude investigation prompts" not in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_payload_fallback_preserves_header(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        brief_no_blocks = "# Brief\n\nNo prompts here.\n"
        payload = "## SYSTEM PROMPT\n\ntest\n"
        writer.write_brief(brief_no_blocks, "run-fb2", "2026-01-01T00:00:00", prompts=payload)
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert content.startswith("# SPEC-1 Investigation Prompts")
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_no_payload_no_blocks_uses_placeholder(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        brief_no_blocks = "# Brief\n\nNo prompts.\n"
        writer.write_brief(brief_no_blocks, "run-fb3", "2026-01-01T00:00:00", prompts=None)
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "No Claude investigation prompts" in content
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_blocks_take_priority_over_payload(tmp_path):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        payload = "## SYSTEM PROMPT\n\nshould be ignored\n"
        writer.write_brief(SAMPLE_BRIEF_WITH_PROMPTS, "run-fb4", "2026-04-12T06:00:00+00:00", prompts=payload)
        content = (writer.BRIEFS_DIR / "spec1_prompts_latest.md").read_text(encoding="utf-8")
        assert "## Prompt 1" in content
        assert "should be ignored" not in content
    finally:
        writer.BRIEFS_DIR = original_dir


# ─── API routes — /brief/prompts/latest endpoint ─────────────────────────────

def test_brief_prompts_latest_404_when_no_file(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    empty = tmp_path / "empty_prompts"
    empty.mkdir()
    with patch.object(_w, "BRIEFS_DIR", empty):
        r = api_client.get("/api/v1/brief/prompts/latest")
    assert r.status_code == 404


def test_brief_prompts_latest_200_when_file_exists(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_prompts_ok"
    briefs_dir.mkdir()
    # Write prompts file and an index entry
    prompts_content = (
        "# SPEC-1 Investigation Prompts — 2026-04-12\nGenerated: 2026-04-12T06:00:00+00:00\n\n"
        "## Prompt 1\n\n> **CLAUDE PROMPT:**\n> \"Test prompt.\"\n"
    )
    (briefs_dir / "spec1_prompts_latest.md").write_text(prompts_content, encoding="utf-8")
    (briefs_dir / "brief_index.jsonl").write_text(
        json.dumps({"run_id": "run-p", "date": "2026-04-12",
                    "filepath": "x", "word_count": 10, "timestamp": "2026-04-12T06:00:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/prompts/latest")
    assert r.status_code == 200
    data = r.json()
    assert "prompts" in data
    assert "date" in data
    assert "lead_count" in data
    assert data["date"] == "2026-04-12"
    assert data["lead_count"] == 1


def test_brief_prompts_latest_lead_count_correct(api_client, tmp_path):
    import spec1_core.briefing.writer as _w
    briefs_dir = tmp_path / "briefs_prompts_count"
    briefs_dir.mkdir()
    prompts_content = (
        "# SPEC-1 Investigation Prompts — 2026-04-12\n\n"
        "## Prompt 1\n\n> **CLAUDE PROMPT:**\n> \"First.\"\n\n"
        "## Prompt 2\n\n> **CLAUDE PROMPT:**\n> \"Second.\"\n\n"
        "## Prompt 3\n\n> **CLAUDE PROMPT:**\n> \"Third.\"\n"
    )
    (briefs_dir / "spec1_prompts_latest.md").write_text(prompts_content, encoding="utf-8")
    with patch.object(_w, "BRIEFS_DIR", briefs_dir):
        r = api_client.get("/api/v1/brief/prompts/latest")
    assert r.status_code == 200
    assert r.json()["lead_count"] == 3


# ─── geopolitics mode tests ───────────────────────────────────────────────────

GEO_SAMPLE_BRIEF = "\n".join([
    "## GEOPOLITICS & POLICY DESK — 2026-04-11",
    "### Executive Summary",
    "Three developments intersect foreign policy and domestic legislation.",
    BODY_PARAGRAPH,
    "### The Geopolitics Brief",
    "Strategic realignments observed.",
    "### Capitol Hill & Lobbying Watch",
    "No FARA signals this cycle.",
    "### Local Government Impact",
    "No local signals this cycle.",
    "### Actionable Story Leads",
    "**LEAD: Test Geo Lead**",
    "**The Question:** What is the anomaly?",
    "**Who to Call:** State Department spokesperson",
    "**Documents to Request:** FARA filing 2026-Q1",
    "**Window & Confidence:** 72 hours | 0.78",
])


def test_generate_brief_geopolitics_mode_returns_string():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(GEO_SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, prompts = generator.generate_brief(records, stats, mode="geopolitics")
    assert isinstance(brief, str)
    assert "GEOPOLITICS & POLICY DESK" in brief


def test_generate_brief_geopolitics_mode_uses_geo_system_prompt():
    from spec1_core.briefing import generator
    from spec1_core.briefing.templates import TANGIBLE_GEO_SYSTEM_PROMPT
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(GEO_SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            generator.generate_brief(records, stats, mode="geopolitics")
            call_kwargs = MockClient.return_value.messages.create.call_args[1]
    assert call_kwargs["system"] == TANGIBLE_GEO_SYSTEM_PROMPT


def test_build_prompt_geopolitics_mode_uses_geo_template():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record()]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats, mode="geopolitics")
    assert "GEOPOLITICS & POLICY DESK" in prompt


def test_build_prompt_standard_mode_uses_standard_template():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record()]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats, mode="standard")
    assert "W O R L D   S T A T E   B R I E F" in prompt


def test_geo_system_prompt_constant_is_string():
    from spec1_core.briefing.templates import GEO_SYSTEM_PROMPT
    assert isinstance(GEO_SYSTEM_PROMPT, str)
    assert len(GEO_SYSTEM_PROMPT) > 0


def test_geo_user_prompt_template_has_required_placeholders():
    from spec1_core.briefing.templates import GEO_USER_PROMPT_TEMPLATE
    for placeholder in ("{run_id}", "{elevated_records}", "{standard_records}", "{date}"):
        assert placeholder in GEO_USER_PROMPT_TEMPLATE


def test_generate_brief_standard_mode_unchanged():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, _ = generator.generate_brief(records, stats)
    assert "## SPEC-1 DAILY BRIEF" in brief


# ─── legislative mode tests ───────────────────────────────────────────────────

LEG_SAMPLE_BRIEF = "\n".join([
    "## LEGISLATIVE & JUDICIAL DESK — 2026-04-11",
    "### Executive Summary",
    "• run_id abc12345: Senate Finance Committee advanced SB 201 (8–4 vote).",
    BODY_PARAGRAPH,
    "### Federal — Members, Votes, Hearings",
    "NO SIGNAL THIS CYCLE",
    "### Federal — Lobbying & Disclosure Watch",
    "NO SIGNAL THIS CYCLE",
    "### Judicial Activity & Disclosures",
    "NO SIGNAL THIS CYCLE",
    "### State Legislatures & Elected Officials",
    "NO SIGNAL THIS CYCLE",
    "### Stated Purpose vs Observed Beneficiary",
    "NO SIGNAL THIS CYCLE",
    "### Geopolitical Context",
    "NO GEOPOLITICAL OVERLAP THIS CYCLE",
    "### Story Leads",
    "NO STORY LEADS THIS CYCLE",
])


def test_generate_brief_legislative_mode_returns_string():
    from spec1_core.briefing import generator
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(LEG_SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            brief, prompts = generator.generate_brief(records, stats, mode="legislative")
    assert isinstance(brief, str)
    assert "LEGISLATIVE & JUDICIAL DESK" in brief


def test_generate_brief_legislative_mode_uses_leg_system_prompt():
    from spec1_core.briefing import generator
    from spec1_core.briefing.templates import TANGIBLE_LEG_SYSTEM_PROMPT
    records = [make_record()]
    stats = make_cycle_stats()
    mock_resp = make_mock_claude_response(LEG_SAMPLE_BRIEF)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = mock_resp
            generator.generate_brief(records, stats, mode="legislative")
            call_kwargs = MockClient.return_value.messages.create.call_args[1]
    assert call_kwargs["system"] == TANGIBLE_LEG_SYSTEM_PROMPT


def test_build_prompt_legislative_mode_uses_leg_template():
    from spec1_core.briefing.generator import _build_prompt
    records = [make_record()]
    stats = make_cycle_stats()
    prompt = _build_prompt(records, stats, mode="legislative")
    assert "LEGISLATIVE & JUDICIAL DESK" in prompt


def test_leg_system_prompt_constant_is_string():
    from spec1_core.briefing.templates import LEG_SYSTEM_PROMPT
    assert isinstance(LEG_SYSTEM_PROMPT, str)
    assert len(LEG_SYSTEM_PROMPT) > 0


def test_leg_user_prompt_template_has_required_placeholders():
    from spec1_core.briefing.templates import LEG_USER_PROMPT_TEMPLATE
    for placeholder in ("{run_id}", "{elevated_records}", "{standard_records}", "{date}"):
        assert placeholder in LEG_USER_PROMPT_TEMPLATE


# ─── PDF instructions, placeholders, rule-based fallback ──────────────────────

def _write(tmp_path, brief):
    from spec1_core.briefing import writer
    original_dir = writer.BRIEFS_DIR
    writer.BRIEFS_DIR = tmp_path / "briefs"
    try:
        path = writer.write_brief(brief, "run-001", "2026-04-11T06:00:00+00:00")
        return Path(path).read_text(encoding="utf-8")
    finally:
        writer.BRIEFS_DIR = original_dir


def test_write_brief_includes_pdf_instructions(tmp_path):
    content = _write(tmp_path, SAMPLE_BRIEF)
    assert "### PDF Conversion" in content
    assert "pandoc briefs/spec1_brief_2026-04-11.md -o briefs/spec1_brief_2026-04-11.pdf --pdf-engine=xelatex" in content
    assert "weasyprint" in content and "wkhtmltopdf" in content


def test_write_brief_pdf_instructions_not_duplicated(tmp_path):
    first = _write(tmp_path, SAMPLE_BRIEF)
    second = _write(tmp_path, first)
    assert second.count("### PDF Conversion") == 1


def test_write_brief_strips_communication_placeholders(tmp_path):
    brief = (
        SAMPLE_BRIEF
        + "\n\n### Communication\n- Tone: {tone/language}\n- Type: {source_type}\n- Format: {format}\n"
        + "\n### Extra\nKept {leftover} text.\n"
    )
    content = _write(tmp_path, brief)
    assert "Communication" not in content
    assert "{tone/language}" not in content
    assert "{source_type}" not in content
    assert "{format}" not in content
    assert "{leftover}" not in content
    assert "### Extra" in content


def test_fallback_brief_canonical_layout():
    from spec1_core.briefing.generator import _fallback_brief
    records = [
        make_record(classification="ESCALATE"),
        make_record(classification="INVESTIGATE", source="rand"),
    ]
    result = _fallback_brief(make_cycle_stats(), records)
    assert result.startswith("## SPEC-1 DAILY BRIEF — ")
    for heading in (
        "### Executive Summary", "### Elevated Signals", "### Domain Briefings",
        "### Story Leads", "### Watch List — Tomorrow", "### Psyop Assessment",
        "### Signal Notes",
    ):
        assert heading in result
    assert "Brief generation failed" not in result
    assert not re.search(r"\{[A-Za-z_][^}]*\}", result)


def test_write_brief_keeps_placeholders_in_code_fences(tmp_path):
    brief = SAMPLE_BRIEF + "\n\n```\npandoc {input} -o {output}\n```\n"
    content = _write(tmp_path, brief)
    assert "pandoc {input} -o {output}" in content


def test_fallback_brief_empty_records_and_api_failure_reason():
    from spec1_core.briefing.generator import _fallback_brief
    result = _fallback_brief(make_cycle_stats(), [], reason="API call failed")
    assert "API call failed" in result
    assert "No signals cleared the elevated threshold this cycle." in result
    assert "No leads this cycle." in result


# ─── Local-first ordering ─────────────────────────────────────────────────────

def test_generate_brief_uses_local_model_first():
    from spec1_core.briefing import generator
    from spec1_core.llm.fallback_client import LocalTier3Client
    stats = make_cycle_stats()
    with patch.object(LocalTier3Client, "chat", return_value=SAMPLE_BRIEF) as chat, \
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), \
            patch("anthropic.Anthropic") as MockClient:
        brief, prompts = generator.generate_brief([make_record()], stats)
    assert brief == SAMPLE_BRIEF
    assert chat.call_args.kwargs["system_prompt"]
    MockClient.assert_not_called()
    assert stats["brief_backend"] == "local"
    assert not stats.get("brief_fallback")
    assert "USER PROMPT" in prompts


def test_generate_brief_local_down_falls_back_to_claude():
    from spec1_core.briefing import generator
    stats = make_cycle_stats()
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), \
            patch("anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = make_mock_claude_response(SAMPLE_BRIEF)
        brief, _ = generator.generate_brief([make_record()], stats)
    assert brief == SAMPLE_BRIEF.strip()
    MockClient.assert_called_once()
    assert stats["brief_backend"] == "claude"
    assert not stats.get("brief_fallback")


def test_generate_brief_local_down_no_key_uses_rules(monkeypatch):
    from spec1_core.briefing import generator
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    stats = make_cycle_stats()
    with patch("anthropic.Anthropic") as MockClient:
        brief, _ = generator.generate_brief([make_record()], stats)
    MockClient.assert_not_called()
    assert stats["brief_fallback"] is True
    assert "brief_backend" not in stats
    assert "local model unavailable" in brief


# ─── Content floor (run-fe8f2b8df1af) ─────────────────────────────────────────

DEGENERATE_REPLY = "━" * 62


def test_generate_brief_degenerate_local_reply_falls_through_to_claude():
    from spec1_core.briefing import generator
    from spec1_core.llm.fallback_client import LocalTier3Client
    stats = make_cycle_stats()
    with patch.object(LocalTier3Client, "chat", return_value=DEGENERATE_REPLY), \
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), \
            patch("anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = make_mock_claude_response(SAMPLE_BRIEF)
        brief, _ = generator.generate_brief([make_record()], stats)
    MockClient.assert_called_once()
    assert brief == SAMPLE_BRIEF.strip()
    assert stats["brief_backend"] == "claude"


def test_generate_brief_degenerate_local_reply_no_key_uses_rules(monkeypatch):
    from spec1_core.briefing import generator
    from spec1_core.llm.fallback_client import LocalTier3Client
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    stats = make_cycle_stats()
    with patch.object(LocalTier3Client, "chat", return_value=DEGENERATE_REPLY):
        brief, _ = generator.generate_brief([make_record()], stats)
    assert stats["brief_fallback"] is True
    assert "brief_backend" not in stats
    assert DEGENERATE_REPLY not in brief


def test_generate_brief_short_local_reply_falls_through():
    # A few real words is still below the floor.
    from spec1_core.briefing import generator
    from spec1_core.llm.fallback_client import LocalTier3Client
    stats = make_cycle_stats()
    with patch.object(LocalTier3Client, "chat", return_value="## Brief\n\nNothing to report."), \
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}):
        generator.generate_brief([make_record()], stats)
    assert stats["brief_fallback"] is True


def test_generate_brief_degenerate_claude_reply_uses_rules():
    from spec1_core.briefing import generator
    stats = make_cycle_stats()
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), \
            patch("anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = make_mock_claude_response(DEGENERATE_REPLY)
        brief, _ = generator.generate_brief([make_record()], stats)
    assert stats["brief_fallback"] is True
    assert "brief_backend" not in stats


def test_generate_brief_empty_records_never_calls_a_model():
    """Failure-first: no records → explicit rule-based empty brief, no model call."""
    from spec1_core.briefing import generator
    stats = make_cycle_stats(records_stored=0)
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}), \
            patch("spec1_core.llm.fallback_client.LocalTier3Client.chat") as local_chat, \
            patch("anthropic.Anthropic") as MockClient:
        brief, prompts = generator.generate_brief([], stats)
    local_chat.assert_not_called()
    MockClient.assert_not_called()
    assert prompts == ""
    assert stats["brief_fallback"] is True
    assert "brief_backend" not in stats
    assert "no records cleared the gates" in brief
    assert "No signals cleared the elevated threshold this cycle." in brief
    assert "No leads this cycle." in brief


# ─── Claude on the operator's plan writes first (rule of 2026-12-23) ─────────

def _fake_claude_cli(monkeypatch, *, answer=None, error=None):
    from spec1_core.llm.fallback_client import FallbackLLMClient
    calls = []

    def complete_with(self, backend, prompt, system="", model=None):
        calls.append((backend, model))
        if error:
            raise error
        return answer

    monkeypatch.setattr(FallbackLLMClient, "complete_with", complete_with)
    return calls


def test_brief_is_written_by_claude_on_the_plan_first(monkeypatch):
    from spec1_core.briefing.generator import generate_brief
    from spec1_labels import LLM_TIER_CLAUDE_CLI
    calls = _fake_claude_cli(monkeypatch, answer=SAMPLE_BRIEF)
    stats = make_cycle_stats()
    brief, prompts = generate_brief([make_record()], stats)
    assert brief == SAMPLE_BRIEF
    assert stats["brief_backend"] == LLM_TIER_CLAUDE_CLI
    assert calls[0][0] == LLM_TIER_CLAUDE_CLI
    assert calls[0][1]  # the writer model, not the triage model
    assert "## USER PROMPT" in prompts


def test_brief_falls_through_when_claude_on_the_plan_is_unavailable(monkeypatch):
    from spec1_core.briefing.generator import generate_brief
    _fake_claude_cli(monkeypatch, error=RuntimeError("claude command not found"))
    stats = make_cycle_stats()
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.Anthropic") as MockClient:
            MockClient.return_value.messages.create.return_value = make_mock_claude_response(SAMPLE_BRIEF)
            brief, _ = generate_brief([make_record()], stats)
    assert brief == SAMPLE_BRIEF
    assert stats["brief_backend"] == "claude"


def test_brief_route_without_claude_cli_skips_it(monkeypatch):
    from spec1_core.briefing.generator import generate_brief
    calls = _fake_claude_cli(monkeypatch, answer=SAMPLE_BRIEF)
    monkeypatch.setenv("SPEC1_LLM_ROUTE_BRIEF", "local,rules")
    stats = make_cycle_stats()
    generate_brief([make_record()], stats)
    assert calls == []
    assert stats.get("brief_backend") != "claude_cli"


def test_brief_by_claude_on_the_plan_is_a_model_brief():
    from spec1_labels import ANALYSIS_TIER_LLM_VERIFIED, LLM_TIER_CLAUDE_CLI, LLM_TIERS_REAL
    assert LLM_TIER_CLAUDE_CLI in LLM_TIERS_REAL
    assert ANALYSIS_TIER_LLM_VERIFIED
