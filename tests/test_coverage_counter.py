"""GDELT coverage counter: parsing, matching, caching and its place in the cycle."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
import requests

from spec1_core.app.cycle import resolve_coverage, run_cycle
from spec1_core.schemas.models import Signal
from spec1_core.signal import coverage as cov

NOW = datetime(2026, 12, 22, 4, 21, tzinfo=timezone.utc)
STORY = "Security Council picks Catherine Pollard as interim UN chief"


def _row(outlet, title, url="https://x.example/a"):
    cols = [""] * 27
    cols[3], cols[4], cols[26] = outlet, url, f"<PAGE_TITLE>{title}</PAGE_TITLE>" if title else ""
    return "\t".join(cols)


def _zip(*rows):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("f.gkg.csv", "\n".join(rows))
    return buffer.getvalue()


def _index(*pairs):
    filler = [cov.Article(f"filler{i}.com", f"Unrelated{i} local{i} item{i} number{i}", "") for i in range(200)]
    articles = [cov.Article(o, t, f"https://{o}/{i}") for i, (o, t) in enumerate(pairs)]
    return cov.CoverageIndex(cov.ArticleSet(articles=articles + filler, files_read=1, files_expected=1))


def test_file_stamps_cover_the_window_on_quarter_hours():
    stamps = cov.file_stamps(NOW, 24)
    assert len(stamps) == 96
    assert stamps[:2] == ["20261222041500", "20261222040000"]


def test_parse_gkg_reads_titles_and_skips_unusable_rows():
    articles = cov.parse_gkg(_zip(_row("A.com", "Tom &amp; Jerry sued"), _row("b.com", ""), "broken\trow"))
    assert articles == [cov.Article("a.com", "Tom & Jerry sued", "https://x.example/a")]


def test_copies_of_one_headline_are_one_version():
    result = _index(("a.com", STORY), ("b.com", STORY), ("c.com", STORY + " | C News"),
                    ("d.com", "Pollard named interim UN chief by Security Council vote")).lookup(STORY)
    assert result["outlets"] == 4
    assert result["different_headlines"] == 2
    assert result["most_copied"] == 3


def test_same_outlet_counted_once_and_own_outlet_never():
    index = _index(("a.com", STORY), ("a.com", STORY + " today"), ("bbc.com", STORY))
    assert index.lookup(STORY, "https://www.bbc.co.uk/news/1")["outlets"] == 1


def test_unrelated_story_does_not_match():
    result = _index(("a.com", "Security Council debates Haiti mission budget")).lookup(STORY)
    assert (result["outlets"], result["examples"]) == (0, [])


def test_daily_roundups_do_not_match_on_the_date():
    index = _index(("a.com", "Edition of Monday, 21 December 2026"), ("b.com", "December 21, 2026"))
    assert index.lookup("Early Edition: December 21, 2026")["outlets"] == 0


def test_two_shared_words_are_not_enough():
    assert _index(("a.com", "Pollard interim")).lookup("Pollard interim")["outlets"] == 0


def test_examples_are_limited_and_one_per_outlet():
    result = _index(*[(f"o{i}.com", STORY) for i in range(9)], ("o1.com", STORY)).lookup(STORY)
    assert result["outlets"] == 9
    assert len({e["outlet"] for e in result["examples"]}) == len(result["examples"]) == cov.MAX_EXAMPLES


def test_load_articles_caches_and_reports_missing_files(tmp_path):
    good = MagicMock(status_code=200, content=_zip(_row("a.com", STORY)))
    missing = MagicMock(status_code=404, content=b"")
    with patch.object(cov.requests, "get", side_effect=[missing, good, good, good]):
        first = cov.load_articles(tmp_path, hours=1, now=NOW, workers=1)
    assert (first.files_read, first.files_missing, len(first.articles)) == (3, 1, 3)
    with patch.object(cov.requests, "get", return_value=missing) as get:
        second = cov.load_articles(tmp_path, hours=1, now=NOW, workers=1)
    assert get.call_count == 1  # only the file that was missing is asked for again
    assert len(second.articles) == 3


def test_network_failure_and_bad_zip_are_missing_files(tmp_path):
    bad = MagicMock(status_code=200, content=b"not a zip")
    with patch.object(cov.requests, "get", side_effect=[requests.ConnectionError(), bad, bad, bad]):
        result = cov.load_articles(tmp_path, hours=1, now=NOW, workers=1)
    assert (result.articles, result.files_missing) == ([], 4)


def test_old_cache_files_are_removed(tmp_path):
    old, recent = tmp_path / "20261201000000.json.gz", tmp_path / "20261221000000.json.gz"
    old.write_bytes(b""), recent.write_bytes(b"")
    cov._prune_cache(tmp_path, NOW)
    assert not old.exists() and recent.exists()


@pytest.mark.parametrize("raw,expected", [("", False), ("true", True), ("1", True), ("false", False)])
def test_coverage_is_opt_in(monkeypatch, raw, expected):
    monkeypatch.setenv("SPEC1_COVERAGE", raw)
    assert resolve_coverage() is expected
    assert resolve_coverage(not expected) is (not expected)


def _harvest():
    text = "Pentagon investigation into military intelligence and nuclear sanctions. " * 12
    signal = Signal(signal_id="cov-1", source="lawfare", source_type="rss", text=text,
                    url="https://www.lawfaremedia.org/1", author="", published_at=datetime.now(timezone.utc),
                    velocity=0.0, engagement=0.0, run_id="r", environment="test", metadata={"title": STORY})
    return {"signals": [signal], "errors": {}}


def _run(tmp_path, name, **kwargs):
    import json
    store = tmp_path / f"{name}.jsonl"
    with patch("spec1_core.app.cycle.harvest_all", return_value=_harvest()):
        stats = run_cycle(store_path=store, environment="test", verbose=False, triage_only=True, **kwargs)
    return stats, json.loads(store.read_text().splitlines()[0])


def test_cycle_adds_a_note_and_changes_no_score(tmp_path):
    _, plain = _run(tmp_path, "plain")
    found = cov.ArticleSet(articles=[cov.Article("a.com", STORY, "https://a.com/1")], files_read=96, files_expected=96)
    with patch("spec1_core.signal.coverage.load_articles", return_value=found):
        stats, noted = _run(tmp_path, "noted", coverage=True)
    assert "outlet_coverage" not in plain
    assert noted["outlet_coverage"]["outlets"] == 1
    assert stats["coverage_items_found"] == 1
    for key in ("opportunity_score", "opportunity_priority", "outcome_classification",
                "outcome_confidence", "confidence", "gate_results", "analysis_tier"):
        assert plain[key] == noted[key], key


@pytest.mark.parametrize("behavior", [{"side_effect": RuntimeError("boom")}, {"return_value": cov.ArticleSet()}])
def test_gdelt_failure_never_stops_the_cycle(tmp_path, behavior):
    with patch("spec1_core.signal.coverage.load_articles", **behavior):
        stats, record = _run(tmp_path, "failed", coverage=True)
    assert stats["records_stored"] == 1
    assert "outlet_coverage" not in record
    assert any(e.startswith("coverage:") for e in stats["errors"])
