"""The standard brief is written as a Tangible: Matthew's WSB issue 597 format."""

from __future__ import annotations

import pytest

from spec1_core.briefing import generator
from spec1_core.briefing.generator import build_brief_prompts, generate_brief, handoff_doc
from spec1_core.briefing.writer import _extract_prompts, summary_problems, write_brief_meta
from spec1_core.tools.publication_generator import next_issue_number
from spec1_labels import BRIEF_RULE_FALLBACK_NOTE

RECORDS = [
    {"run_id": "run-t1", "record_id": "r1", "signal_source": "38_north", "classification": "ESCALATE",
     "confidence": 0.74, "signal_url": "https://example.org/a",
     "pattern": "[HIGH] DPRK-Russia labor transfer | gates=credibility+volume+velocity+novelty"},
    {"run_id": "run-t1", "record_id": "r2", "signal_source": "rand", "classification": "MONITOR",
     "confidence": 0.41, "signal_url": "https://example.org/b", "pattern": "AI targeting doctrine review"},
]
STATS = {"run_id": "run-t1", "finished_at": "2026-12-28T06:00:00+00:00", "records_stored": 2,
         "issue_number": 597}

MASTHEAD = "[W O R L D   S T A T E   B R I E F]"


def test_standard_system_prompt_is_the_tangible_prompt():
    sys_prompt, _ = build_brief_prompts(RECORDS, STATS)
    assert sys_prompt.startswith("# SYSTEM PROMPT: TANGIBLE INTELLIGENCE BRIEF GENERATOR")
    for part in (MASTHEAD, "GEOPOLITICAL INTELLIGENCE · DAILY ANALYSIS", "┌─ [TRAJECTORY ASSESSMENT]",
                 "**LEAD:**", "**Who to Call / Request:**", "strictly grounded in provided data"):
        assert part in sys_prompt


def test_user_prompt_carries_the_records_and_metadata():
    _, user_prompt = build_brief_prompts(RECORDS, STATS)
    assert "ELEVATED SIGNALS (1)" in user_prompt
    assert "38_NORTH" in user_prompt and "confidence=0.74" in user_prompt
    assert "gates=credibility+volume+velocity+novelty" in user_prompt
    assert "ISSUE 597 · RUN run-t1" in user_prompt
    assert "{" not in user_prompt  # every placeholder was filled


def test_standard_prompt_file_is_untouched_by_the_desk_versions():
    from spec1_core.briefing.templates import TANGIBLE_SYSTEM_PROMPT
    assert "GEOPOLITICAL INTELLIGENCE · DAILY ANALYSIS" in TANGIBLE_SYSTEM_PROMPT
    assert "DESK" not in TANGIBLE_SYSTEM_PROMPT


@pytest.mark.parametrize("mode, subtitle, grouping", [
    ("geopolitics", "GEOPOLITICS & POLICY DESK · DAILY ANALYSIS", "REGION / DOMAIN"),
    ("legislative", "LEGISLATIVE & JUDICIAL DESK · DAILY ANALYSIS", "CHAMBER / BILL"),
])
def test_desks_follow_the_tangible_shape_for_their_scope(mode, subtitle, grouping):
    sys_prompt, user_prompt = build_brief_prompts(RECORDS, STATS, mode=mode)
    assert sys_prompt.startswith("# SYSTEM PROMPT: TANGIBLE INTELLIGENCE BRIEF GENERATOR")
    for part in (MASTHEAD, subtitle, grouping, "┌─ [TRAJECTORY ASSESSMENT]", "**LEAD:**",
                 "strictly grounded in provided data"):
        assert part in sys_prompt
    assert subtitle in user_prompt and "ISSUE 597 · RUN run-t1" in user_prompt
    assert "{" not in user_prompt


def test_legislative_desk_keeps_its_editorial_rails():
    sys_prompt, user_prompt = build_brief_prompts(RECORDS, STATS, mode="legislative")
    for rail in ("No motive attribution", "NO SIGNAL THIS CYCLE", "DISCLOSURE GAP",
                 "do not regenerate", "scored, not enforced"):
        assert rail in sys_prompt
    assert "scored\nand stored but not enforced" in user_prompt


def test_standard_handoff_uses_the_tangible_prompt_without_feed_prompt_section():
    doc = handoff_doc(RECORDS, STATS)
    assert "TANGIBLE INTELLIGENCE BRIEF GENERATOR" in doc
    assert "## 3. Feed prompt format" not in doc


def test_missing_prompt_file_falls_back_to_marked_rule_brief(monkeypatch):
    monkeypatch.setattr(generator, "TANGIBLE_SYSTEM_PROMPT", "")
    with pytest.raises(RuntimeError):
        build_brief_prompts(RECORDS, STATS)
    stats = dict(STATS)
    brief, prompts = generate_brief(RECORDS, stats)
    assert stats.get("brief_fallback") is True
    assert BRIEF_RULE_FALLBACK_NOTE in brief and MASTHEAD not in brief
    assert prompts == ""


def test_rule_fallback_never_looks_like_a_tangible(monkeypatch):
    # No model answers: the brief must say so and must not carry the masthead.
    monkeypatch.setenv("SPEC1_LLM_ROUTE_BRIEF", "local,rules")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    class _NoLocal:
        def chat(self, *a, **k):
            raise RuntimeError("no local model")

    import spec1_core.llm.fallback_client as fc
    monkeypatch.setattr(fc, "LocalTier3Client", _NoLocal)
    stats = dict(STATS)
    brief, prompts = generate_brief(RECORDS, stats)
    assert stats.get("brief_fallback") is True
    assert "AI brief unavailable" in brief and BRIEF_RULE_FALLBACK_NOTE in brief
    assert MASTHEAD not in brief
    assert "TANGIBLE" in prompts  # the prompt that would have gone out is still kept


def test_model_brief_is_returned_as_written(monkeypatch):
    monkeypatch.setenv("SPEC1_LLM_ROUTE_BRIEF", "local,rules")
    tangible = MASTHEAD + "\n" + ("Analysis sentence with named actors and mechanisms. " * 60)
    seen = {}

    class _Local:
        def chat(self, user_prompt, system_prompt=None):
            seen["system"] = system_prompt
            return tangible

    import spec1_core.llm.fallback_client as fc
    monkeypatch.setattr(fc, "LocalTier3Client", _Local)
    stats = dict(STATS)
    brief, _ = generate_brief(RECORDS, stats)
    assert brief == tangible and stats["brief_backend"] == "local"
    assert seen["system"].startswith("# SYSTEM PROMPT: TANGIBLE")


# ─── Story leads reach the prompts file ──────────────────────────────────────

TANGIBLE_LEADS = """## STORY LEADS

- **LEAD:** First lead title
  - **Signal:** source_a
  - **The Question:** What is the record?
  - **Who to Call / Request:** Records office

  - **Window & Confidence:** 72 hours, medium
- **LEAD:** Second lead title
  - **The Question:** Who signed it?

*Lanes with nothing new are omitted.*

---

## NOTES
Not part of a lead.
"""


def test_each_lead_block_becomes_one_prompt_with_its_own_words():
    first, second = _extract_prompts(TANGIBLE_LEADS)
    assert first.splitlines() == [
        "> **CLAUDE PROMPT:**",
        "> - **LEAD:** First lead title",
        ">   - **Signal:** source_a",
        ">   - **The Question:** What is the record?",
        ">   - **Who to Call / Request:** Records office",
        ">",
        ">   - **Window & Confidence:** 72 hours, medium",
    ]
    assert second.endswith(">   - **The Question:** Who signed it?")


@pytest.mark.parametrize("opening", [
    "**LEAD: Title**", "**LEAD:** Title", "### LEAD: Title", "**LEAD 1:** Title", "1. **LEAD** — Title",
])
def test_lead_openings_a_model_may_write(opening):
    blocks = _extract_prompts(f"{opening}\n\n**The Question:** Why?\n\nOrdinary closing text.")
    assert len(blocks) == 1
    assert "Why?" in blocks[0] and "closing" not in blocks[0]


@pytest.mark.parametrize("text", [
    "NO STORY LEADS THIS CYCLE", "The LEAD: not at the start of a line", "LEADERSHIP: changes", "```\nLEAD: sample\n```",
])
def test_text_that_is_not_a_lead(text):
    assert _extract_prompts(text) == []


def test_older_claude_prompt_blocks_win_over_their_lead():
    brief = "**LEAD: Title**\nSignal: a\n\n> **CLAUDE PROMPT:**\n> \"Look into it.\"\n"
    assert _extract_prompts(brief) == ['> **CLAUDE PROMPT:**\n> "Look into it."']


# ─── Titles are bracketed and leads are written as prompts ───────────────────

MODES = ("standard", "geopolitics", "legislative")


@pytest.mark.parametrize("mode", MODES)
def test_every_tangible_asks_for_bracketed_titles(mode):
    sys_prompt, user_prompt = build_brief_prompts(RECORDS, STATS, mode=mode)
    assert "Put every title in square brackets" in sys_prompt
    assert MASTHEAD in sys_prompt and MASTHEAD in user_prompt
    box = sys_prompt[sys_prompt.index("┌─"):sys_prompt.index("┘") + 1].splitlines()
    assert len({len(line.strip()) for line in box}) == 1  # the frame still lines up


@pytest.mark.parametrize("mode", MODES)
def test_the_lead_format_in_the_prompt_reaches_the_prompts_file(mode):
    # A brief that follows the format to the letter must yield one whole prompt.
    sys_prompt, _ = build_brief_prompts(RECORDS, STATS, mode=mode)
    prompts = _extract_prompts(sys_prompt)
    assert len(prompts) == 1
    for part in ("working this lead", "**Signal:**", "**What is known:**", "**The Question:**",
                 "**Who to Call / Request:**", "**Window & Confidence:**", "5. Say what is still unknown"):
        assert part in prompts[0]


def test_rule_brief_titles_are_bracketed():
    brief = generator._fallback_brief(dict(STATS), RECORDS)
    titles = [ln.lstrip("# ") for ln in brief.splitlines() if ln.startswith("#")]
    assert titles and all(t.startswith("[") and t.endswith("]") for t in titles)
    assert "**LEAD: [" in brief


# ─── The masthead and the PDF carry the same issue number ────────────────────

def test_next_issue_number_follows_the_highest_pdf(tmp_path):
    assert next_issue_number(str(tmp_path / "missing")) == 1
    for name in ("spec1_issue_009_2026-01-01.pdf", "spec1_issue_1456_2026-12-28.pdf", "notes.pdf"):
        (tmp_path / name).touch()
    assert next_issue_number(str(tmp_path)) == 1457


def test_cycle_gives_the_brief_and_the_pdf_one_issue_number(tmp_path, monkeypatch):
    from spec1_core.app.cycle import run_cycle
    prompts = []

    def _brief(records, stats, **_):
        prompts.append(build_brief_prompts(RECORDS, stats)[1])
        return "brief text", ""

    monkeypatch.setattr("spec1_core.briefing.generator.generate_brief", _brief)
    monkeypatch.setattr("spec1_core.tools.publication_generator.next_issue_number", lambda *_: 1457)
    stats = run_cycle(store_path=tmp_path / "s.jsonl", feeds={}, verbose=False)
    assert "ISSUE 1457 · RUN" in prompts[0]
    assert "spec1_issue_1457_" in stats["publication_path"]


def test_site_injector_still_skips_the_bracketed_brief_title():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "inject_brief_to_template.py"
    spec = importlib.util.spec_from_file_location("inject_brief_to_template", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    html = mod._build_signals_section_html({"[SPEC-1 DAILY BRIEF — 2026-12-28]": "run data", "[STORY LEADS]": "a lead"})
    assert "SPEC-1 DAILY BRIEF" not in html and "[STORY LEADS]" in html


# ─── Numbers and dates the brief may print ───────────────────────────────────

STORED = {"run_id": "run-t1", "signal_source": "military_times", "classification": "MONITOR",
          "outcome_classification": "MONITOR", "confidence": 0.79, "outcome_confidence": 0.70,
          "opportunity_score": 0.904, "opportunity_priority": "ELEVATED", "pattern": "Tankers supported the strike"}


@pytest.mark.parametrize("mode", MODES)
def test_the_brief_gets_the_check_confidence_named_as_such(mode):
    _, user_prompt = build_brief_prompts([STORED], STATS, mode=mode)
    assert "check_confidence=0.70 | blended_score=0.79" in user_prompt
    assert "not how likely" in user_prompt


@pytest.mark.parametrize("mode", MODES)
def test_elevated_means_one_thing_in_the_prompt(mode):
    _, user_prompt = build_brief_prompts([STORED], STATS, mode=mode)
    assert "ELEVATED SIGNALS (0)" in user_prompt
    line = next(ln for ln in user_prompt.splitlines() if ln.startswith("MILITARY_TIMES"))
    assert "ELEVATED" not in line and "gate_score=0.90" in line


@pytest.mark.parametrize("mode", MODES)
def test_no_prompt_asks_for_or_shows_an_estimated_percentage(mode):
    sys_prompt, _ = build_brief_prompts(RECORDS, STATS, mode=mode)
    assert "%" not in sys_prompt
    assert "Never estimate a probability" in sys_prompt


@pytest.mark.parametrize("mode", MODES)
def test_the_prompt_states_the_48_hour_window(mode):
    import re
    from datetime import datetime, timedelta

    _, user_prompt = build_brief_prompts(RECORDS, STATS, mode=mode)
    start, end = re.search(r"window runs from (\S+ \S+) to (\S+ \S+) PT", user_prompt).groups()
    fmt = "%Y-%m-%d %H:%M"
    gap = datetime.strptime(end, fmt) - datetime.strptime(start, fmt)
    assert gap == timedelta(hours=48)


# ─── The brief knows it has excerpts, not articles ───────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_the_prompt_says_an_excerpt_is_not_the_article(mode):
    sys_prompt, user_prompt = build_brief_prompts([STORED], STATS, mode=mode)
    assert "the full article, which you have not read" in user_prompt
    assert "not in the excerpt\n  SPEC-1 holds" in user_prompt
    assert "Open and read each source in full" in sys_prompt


def test_a_cut_off_excerpt_is_marked_and_a_whole_one_is_not():
    from spec1_core.config.calibration import SIGNAL_EXCERPT_CHARS

    long = generator._format_record({**STORED, "signal_excerpt": "x" * SIGNAL_EXCERPT_CHARS})
    short = generator._format_record({**STORED, "signal_excerpt": "A whole short item."})
    assert long.endswith("(cut off here)") and "cut off" not in short


@pytest.mark.parametrize("stored, shown", [
    ("2026-12-28T10:00:00+00:00", " | published=2026-12-28"), ("None", ""), ("", ""), (None, ""),
])
def test_a_record_line_shows_when_the_item_ran(stored, shown):
    line = generator._format_record({**STORED, "signal_published_at": stored})
    assert ("published=" in line) == bool(shown) and shown in line


# ─── The brief is a tool for writing an article ──────────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_every_brief_is_written_for_the_person_writing_the_article(mode):
    sys_prompt, user_prompt = build_brief_prompts(RECORDS, STATS, mode=mode)
    assert "write and publish an article from it" in sys_prompt
    for label in ("What happened:", "What it means:", "What is uncertain:", "Strongest story:"):
        assert f"- **{label}**" in sys_prompt
    assert "must also appear in a Priority Development or a lead below" in sys_prompt
    assert "no counts of signals or records" in sys_prompt
    assert "Write the Executive Summary last" in user_prompt


@pytest.mark.parametrize("mode", MODES)
def test_the_lead_prompt_goes_from_source_to_article_plan(mode):
    prompt = _extract_prompts(build_brief_prompts(RECORDS, STATS, mode=mode)[0])[0]
    steps = ["Open and read each source", "background memo", "five questions", "records request",
             "still unknown", "150-word pitch", "Plan the article"]
    places = [prompt.index(s) for s in steps]
    assert places == sorted(places)
    assert "**The Story:**" in prompt and "**Why Now:**" in prompt
    assert "Do not write the full article until I have added my reporting" in prompt


FULL = {**STORED, "signal_title": "Tankers refuelled the strike, Navy says", "signal_url": "https://example.org/t",
        "signal_published_at": "2026-12-28T10:00:00+00:00",
        "signal_excerpt": "Tankers refuelled the strike, Navy says The Navy said {three} tankers flew on 27 December.",
        "pattern": "[HIGH] The reporting from Military Times concerning Tankers, Str | gates=credibility"}


def _section(brief, title):
    return brief.split(f"### [{title}]")[1].split("\n### ")[0]


def test_rule_brief_summary_gives_the_news_not_the_run():
    stats = {**STATS, "signals_harvested": 682, "opportunities_found": 513}
    brief = generator._fallback_brief(stats, [FULL])
    summary = _section(brief, "Executive Summary")
    assert "Tankers refuelled the strike, Navy says" in summary and "2026-12-28" in summary
    assert "682" not in summary and "513" not in summary
    assert "682 signals harvested" in _section(brief, "Signal Notes")
    assert "Not assessed" in summary  # rules quote, they do not judge
    assert summary_problems(brief) == []


def test_rule_brief_lead_is_ready_to_work():
    brief = generator._fallback_brief(dict(STATS), [FULL])
    lead = _section(brief, "Story Leads")
    assert "The reporting from" not in lead  # SPEC-1's own cut-off sentence
    question = next(ln for ln in lead.splitlines() if ln.startswith("The question:"))
    assert question.endswith("?")
    for field in ("Who to call:", "Documents to request:", "Window:"):
        assert field in lead
    (prompt,) = _extract_prompts(brief)
    assert "{three} tankers" in prompt  # feed text with braces passes through
    assert "https://example.org/t" in prompt and "Plan the article" in prompt


def test_rule_brief_makes_no_lead_from_an_archived_item():
    brief = generator._fallback_brief(dict(STATS), [{**FULL, "outcome_classification": "ARCHIVE"}])
    assert "No leads this cycle." in brief
    assert "No story to write from this run" in _section(brief, "Executive Summary")


def test_rule_brief_survives_a_missing_lead_prompt_file(monkeypatch):
    monkeypatch.setattr(generator, "RULE_LEAD_PROMPT_TEMPLATE", "")
    brief = generator._fallback_brief(dict(STATS), [FULL])
    assert "**LEAD: [" in brief and "CLAUDE PROMPT" not in brief


def test_an_opening_does_not_stop_at_an_abbreviation():
    text = "The U.S. Navy and the U.S. Air Force moved tankers " + "to several bases " * 20
    assert generator._record_opening({"signal_excerpt": text}).endswith("…")


GOOD = """## [EXECUTIVE SUMMARY]
**What happened:** Moscow freed 1,702 prisoners.
**What it means:** The deal held.
**What is uncertain:** The second half.

## [PRIORITY DEVELOPMENTS]
Moscow freed 1702 prisoners.
"""


@pytest.mark.parametrize("brief, problem", [
    (GOOD, None),
    (GOOD.replace("[EXECUTIVE SUMMARY]", "E X E C U T I V E   S U M M A R Y"), None),
    ("## [STORY LEADS]\ntext", "no executive summary"),
    ("## [EXECUTIVE SUMMARY]\n\n## [NEXT]\ntext", "is empty"),
    (GOOD.replace("**What is uncertain:** The second half.", ""), "no line for: What is uncertain"),
    (GOOD.replace("Moscow freed 1702", "Moscow freed 1700"), "nowhere below it: 1702"),
])
def test_summary_problems(brief, problem):
    found = summary_problems(brief)
    assert found == [] if problem is None else any(problem in f for f in found)


def test_summary_problems_go_in_the_sidecar(tmp_path):
    import json
    path = tmp_path / "spec1_brief_2026-12-31.md"
    path.write_text("## [STORY LEADS]\ntext", encoding="utf-8")
    meta = write_brief_meta(path, run_id="r", records_tier="rule_based", brief_source="rules")
    assert json.loads(meta.read_text())["summary_problems"] == ["The brief has no executive summary."]
