# @domain:   spec-1
# @module:   test_lanes_history
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""History lane: one record per article, honest dates, failures stay contained."""

from __future__ import annotations

import time

import feedparser

from spec1_lanes import history, store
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
                             fetch=fetch_from({"oregon_historical_quarterly": feed(*stamped)}))
    ohq = [r for r in result.records if r.source == "oregon_historical_quarterly"]
    assert len(ohq) == 3
    assert all(r.occurred_at is None and r.facts["date_from_feed"] is False for r in ohq)


def test_single_entry_keeps_its_date():
    assert history.feed_stamps_dates([entry()]) is False


def test_dead_feed_is_an_error_and_others_still_run():
    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({
        "vintage_portland": feed(entry()),
        "lost_oregon": OSError("connection refused"),
    }))
    assert [r.source for r in result.records] == ["vintage_portland"]
    assert result.fetched == 1
    assert any(e.startswith("lost_oregon: OSError") for e in result.errors)
    assert "portland_mercury_history: no items" in result.errors


def test_same_article_twice_is_one_record():
    twice = feed(entry(), entry())
    result = history.collect(LaneContext(run_id="run-t"), fetch=fetch_from({"vintage_portland": twice}))
    assert len(result.records) == 1


def test_years_mentioned_and_clean():
    assert history.years_mentioned("Vanport flood, 1948; rebuilt 1950 and 1948") == [1948, 1950]
    assert history.clean("<b>Sellwood&nbsp;Park</b>,\n 1913") == "Sellwood Park , 1913"


def test_runner_stores_history_and_marks_partial_on_feed_error(monkeypatch):
    feeds = {name: feed(entry(link=f"https://example.org/{name}")) for name in history.FEEDS}
    monkeypatch.setattr(history, "_parse_feed", fetch_from(feeds))
    monkeypatch.setattr(history.collect, "__defaults__", (fetch_from(feeds),))
    [run] = run_lanes(["history"])
    assert run["status"] == LANE_OK
    assert run["new"] == len(history.FEEDS)
    assert len(store.latest_records("history")) == len(history.FEEDS)

    feeds["lost_oregon"] = OSError("down")
    [again] = run_lanes(["history"])
    assert again["status"] == LANE_PARTIAL
    assert again["known"] == len(history.FEEDS) - 1
