# @domain:   spec-1
# @module:   test_lanes_history
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""History lane: one record per article, honest dates, failures stay contained."""

from __future__ import annotations

import time

import feedparser

import re

from spec1_lanes import history, history_topics, store
from spec1_lanes.registry import LANES
from spec1_lanes.runner import run_lanes
from spec1_lanes.types import LaneContext
from spec1_labels import LANE_OK, LANE_PARTIAL


def entry(title="Broadway Hotel, 1933", link="https://vintageportland.wordpress.com/2026/12/18/broadway-hotel-1933/",
          summary="<p>The Broadway Hotel in Portland, 1933.</p>", published=(2026, 12, 18, 9, 0, 0)):
    e = feedparser.FeedParserDict(title=title, link=link, summary=summary)
    if published:
        e["published_parsed"] = time.struct_time(published + (0, 0, 0))
    return e


def feed(*entries):
    return feedparser.FeedParserDict(entries=list(entries))


def no_search(words, rows):
    return []


def fetch_from(feeds):
    def fetch(name, url, timeout):
        value = feeds.get(name, feed())
        if isinstance(value, Exception):
            raise value
        return value
    return fetch


def test_registered():
    assert "history" in LANES
    assert LANES["history"].collect is history.collect


def test_article_record_carries_publisher_years_and_date():
    rec = history.to_record("vintage_portland", "Vintage Portland (City of Portland Archives)", entry())
    assert rec.kind == "article"
    assert rec.title == "Broadway Hotel, 1933"
    assert rec.occurred_at == "2026-12-18T09:00:00+00:00"
    assert rec.analysis_tier is None
    assert rec.facts["publisher"] == "Vintage Portland (City of Portland Archives)"
    assert rec.facts["summary"] == "The Broadway Hotel in Portland, 1933."
    assert rec.facts["years_mentioned"] == [1933]
    assert rec.facts["mentions_portland"] is True
    assert rec.facts["date_from_feed"] is True


def test_record_id_is_stable_by_link():
    a = history.to_record("lost_oregon", "Lost Oregon", entry(title="One title"))
    b = history.to_record("lost_oregon", "Lost Oregon", entry(title="Edited title"))
    assert a.record_id == b.record_id


def test_entry_without_title_or_link_is_skipped():
    assert history.to_record("lost_oregon", "Lost Oregon", entry(title="")) is None
    assert history.to_record("lost_oregon", "Lost Oregon", entry(link="/relative")) is None


def test_feed_wide_identical_date_is_a_stamp_not_publication():
    same = (2026, 12, 23, 5, 0, 0)
    stamped = [entry(link=f"https://muse.jhu.edu/article/{i}", published=same) for i in range(3)]
    assert history.feed_stamps_dates(stamped) is True
    result = history.collect(LaneContext(run_id="run-t"),
                             fetch=fetch_from({"oregon_historical_quarterly": feed(*stamped)}), search=no_search)
    ohq = [r for r in result.records if r.source == "oregon_historical_quarterly"]
    assert len(ohq) == 3
    assert all(r.occurred_at is None and r.facts["date_from_feed"] is False for r in ohq)


def test_single_entry_keeps_its_date():
    assert history.feed_stamps_dates([entry()]) is False


def test_dead_feed_is_an_error_and_others_still_run():
    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({
        "vintage_portland": feed(entry()),
        "lost_oregon": OSError("connection refused"),
    }), search=no_search)
    assert [r.source for r in result.records] == ["vintage_portland"]
    assert result.fetched == 1
    assert any(e.startswith("lost_oregon: OSError") for e in result.errors)
    assert "portland_mercury_history: no items" in result.errors


def test_same_article_twice_is_one_record():
    twice = feed(entry(), entry())
    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({"vintage_portland": twice}), search=no_search)
    assert len(result.records) == 1


def test_years_mentioned_and_clean():
    assert history.years_mentioned("Vanport flood, 1948; rebuilt 1950 and 1948") == [1948, 1950]
    assert history.clean("<b>Sellwood&nbsp;Park</b>,\n 1913") == "Sellwood Park , 1913"


def test_runner_stores_history_and_marks_partial_on_feed_error(monkeypatch):
    feeds = {name: feed(entry(link=f"https://example.org/{name}")) for name in history.FEEDS}
    monkeypatch.setattr(history, "_parse_feed", fetch_from(feeds))
    monkeypatch.setattr(history.collect, "__defaults__", (fetch_from(feeds), no_search))
    [run] = run_lanes(["history"])
    assert run["status"] == LANE_OK
    assert run["new"] == len(history.FEEDS)
    assert len(store.latest_records("history")) == len(history.FEEDS)

    feeds["lost_oregon"] = OSError("down")
    [again] = run_lanes(["history"])
    assert again["status"] == LANE_PARTIAL
    assert again["known"] == len(history.FEEDS) - 1


def test_topics_are_unique_and_their_patterns_compile():
    keys = [t.key for t in history_topics.TOPICS]
    assert len(keys) == len(set(keys)) == 32
    for t in history_topics.TOPICS:
        re.compile(t.tag_terms)
        assert t.label and t.news_query and t.archive_query


def test_feed_articles_are_tagged_by_what_they_name():
    rec = history.to_record("lost_oregon", "Lost Oregon",
                            entry(title="Vanport, 1948", summary="The flood that erased Vanport and scattered Albina families."))
    assert "flood_rebuild" in rec.facts["topics"]
    assert "black_portland" in rec.facts["topics"]


def test_news_record_strips_publisher_and_carries_topic():
    e = entry(title="One high-stakes coin toss is why Portland isn't named Boston - KOIN.com",
              link="https://news.google.com/rss/articles/abc", summary="")
    e["source"] = feedparser.FeedParserDict(title="KOIN.com")
    rec = history.news_record(history_topics.BY_KEY["coin_toss"], e)
    assert rec.title == "One high-stakes coin toss is why Portland isn't named Boston"
    assert rec.source == "google_news"
    assert rec.facts["publisher"] == "KOIN.com"
    assert rec.facts["found_by"] == "google_news:coin_toss"
    assert "coin_toss" in rec.facts["topics"]


def test_archive_record_has_no_event_date_and_links_the_item():
    doc = {"identifier": "vanport0000mabe", "title": "Vanport", "year": "1987", "mediatype": "texts",
           "subject": ["Vanport (Or.) -- History", "Floods -- Oregon"]}
    rec = history.archive_record(history_topics.BY_KEY["flood_rebuild"], doc)
    assert rec.source_url == "https://archive.org/details/vanport0000mabe"
    assert rec.kind == "texts"
    assert rec.occurred_at is None
    assert rec.facts["year"] == 1987
    assert "flood_rebuild" in rec.facts["topics"]
    assert history.archive_record(history_topics.BY_KEY["flood_rebuild"], {"identifier": "", "title": "x"}) is None


def test_same_item_under_two_topics_is_one_record_with_both():
    doc = {"identifier": "albina-oral-history", "title": "Albina oral history", "mediatype": "audio"}

    def search(words, rows):
        return [dict(doc)] if words in ("Albina Portland Black history", "Portland gentrification") else []

    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({}), search=search)
    [rec] = [r for r in result.records if r.source == "internet_archive"]
    assert {"black_portland", "gentrification"} <= set(rec.facts["topics"])


def test_topic_search_failure_is_an_error_not_a_crash():
    def search(words, rows):
        raise OSError("archive down")

    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({}), search=search)
    assert sum(e.startswith("internet_archive[") for e in result.errors) == 32


def test_news_query_always_names_portland_or_oregon():
    for t in history_topics.TOPICS:
        assert re.search(r"Portland|Oregon", history.news_url(t))
