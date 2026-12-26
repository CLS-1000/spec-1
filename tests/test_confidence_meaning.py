# @domain:   intelligence
# @module:   test_confidence_meaning
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Confidence means "how sure of the label", so ranking puts the label first."""

from __future__ import annotations

import pytest

from cls_leads.generator import generate_leads
from cls_world_brief.producer import _build_headline
from spec1_core.app.cycle import _for_screen
from spec1_core.briefing.generator import _build_prompt
from spec1_core.intelligence.ranking import reading_order
from spec1_core.investigation.verifier import _SYSTEM_PROMPT

STATS = {"run_id": "run-test", "signals_harvested": 2}


def record(label: str, confidence: float, name: str) -> dict:
    return {
        "record_id": f"rec-{name}", "signal_source": name, "confidence": confidence,
        "classification": label, "outcome_classification": label,
        "pattern": f"{name} missile attack reported by officials",
    }


def test_the_check_is_told_what_confidence_means() -> None:
    assert "how sure you are that the classification you chose" in _SYSTEM_PROMPT
    assert "not how true, credible or important" in _SYSTEM_PROMPT


def test_a_sure_archive_ranks_below_an_unsure_investigate() -> None:
    sure_junk = record("ARCHIVE", 0.95, "junk")
    unsure_story = record("INVESTIGATE", 0.30, "story")
    ranked = sorted([sure_junk, unsure_story], key=reading_order, reverse=True)
    assert ranked == [unsure_story, sure_junk]


def test_the_same_label_ranks_by_confidence() -> None:
    low, high = record("MONITOR", 0.2, "low"), record("MONITOR", 0.9, "high")
    assert sorted([low, high], key=reading_order, reverse=True) == [high, low]


@pytest.mark.parametrize(("row", "expected"), [
    ({"reach_score": 0.7}, (0.5, 0.7)),
    ({"score": 0.6}, (0.5, 0.6)),
    ({}, (0.5, 0.5)),
    ({"confidence": "bad"}, (0.5, 0.5)),
])
def test_records_without_a_label_still_sort(row: dict, expected: tuple) -> None:
    assert reading_order(row, 0.5) == expected


def test_the_daily_brief_prompt_lists_the_story_before_the_archived_item() -> None:
    prompt = _build_prompt([record("ARCHIVE", 0.95, "junk"), record("INVESTIGATE", 0.3, "story")], STATS)
    assert prompt.index("STORY |") < prompt.index("JUNK |")


def test_ten_real_items_push_archived_ones_out_of_the_prompt() -> None:
    rows = [record("ARCHIVE", 0.99, "junk")] + [record("MONITOR", 0.2, f"item{n}") for n in range(10)]
    assert "JUNK |" not in _build_prompt(rows, STATS)


def test_the_world_brief_headline_is_not_an_archived_item() -> None:
    headline = _build_headline([record("ARCHIVE", 0.95, "junk"), record("MONITOR", 0.2, "story")])
    assert headline.startswith("story")


def test_an_archived_record_never_becomes_a_lead() -> None:
    leads = generate_leads([record("ARCHIVE", 0.95, "junk"), record("MONITOR", 0.5, "story")])
    assert [lead.source_record_ids for lead in leads] == [["rec-story"]]


def test_the_summary_line_for_evidence_chains_is_short() -> None:
    chain = {"pattern_name": "NARRATIVE_CLUSTER", "supporting_signals": ["a"] * 2128,
             "source_metadata": [{}] * 61, "raw_excerpts": ["x" * 400] * 2128}
    assert _for_screen("psyop_evidence_chains", [chain]) == "NARRATIVE_CLUSTER (2,128 signals, 61 sources)"
    assert _for_screen("psyop_evidence_chains", []) == "none"
    assert _for_screen("run_id", "run-1") == "run-1"
