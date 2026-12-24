# @domain:   intelligence
# @module:   lanes_history
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""History lane: Portland and Oregon history articles, one record per article.

It reads history publishers' feeds directly (not the scored news cycle): the
City of Portland Archives' Vintage Portland blog, the Oregon Historical
Quarterly, the City Archives collection on PDXScholar, Lost Oregon and the
Portland Mercury's history section. Then, for each topic in
``history_topics.TOPICS``, it searches Google News (articles) and the Internet
Archive (books, documents, photos, oral histories). Every record is tagged
with the topics it names. History pieces are not 72-hour news, so the
four gates do not apply and nothing here is analysis: ``analysis_tier`` stays
None. A feed that fails is listed in the run's errors and the others still run.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable
from urllib.parse import quote_plus

from spec1_core.signal.harvester import _entry_date, _get_text, _parse_feed
from spec1_lanes.history_topics import TOPICS, Topic, topics_for
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.types import LaneContext, LaneResult

LANE = "history"
TIMEOUT = 20

# source key -> (feed URL, publisher as shown to readers)
FEEDS: dict[str, tuple[str, str]] = {
    "vintage_portland": ("https://vintageportland.wordpress.com/feed/",
                         "Vintage Portland (City of Portland Archives)"),
    "oregon_historical_quarterly": ("https://muse.jhu.edu/feeds/latest_articles?jid=845",
                                    "Oregon Historical Quarterly"),
    "pdx_city_archives": ("https://pdxscholar.library.pdx.edu/oscdl_cityarchives/recent.rss",
                          "Portland City Archives on PDXScholar"),
    "lost_oregon": ("https://lostoregon.org/category/oregon-history/feed/", "Lost Oregon"),
    "portland_mercury_history": ("https://www.portlandmercury.com/category/history/feed/",
                                 "Portland Mercury · History"),
}

_TAG = re.compile(r"<[^>]+>")
_YEAR = re.compile(r"\b(1[5-9]\d\d|20[0-2]\d)\b")
_PORTLAND = re.compile(r"\bPortland\b|\bMultnomah\b|\bWillamette\b|\bVanport\b", re.I)

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
ARCHIVE_ITEM = "https://archive.org/details/{id}"
NEWS_PER_TOPIC = 10
ARCHIVE_PER_TOPIC = 5

Fetch = Callable[[str, str, int], Any]
Search = Callable[[str, int], list[dict[str, Any]]]


def search_archive(words: str, rows: int) -> list[dict[str, Any]]:
    """Internet Archive items whose title or subject has all the words."""
    import requests

    terms = " AND ".join(w for w in words.split() if w.isalnum())
    query = f"(title:({terms}) OR subject:({terms})) AND mediatype:(texts OR image OR movies OR audio)"
    resp = requests.get(ARCHIVE_SEARCH, timeout=TIMEOUT, params={
        "q": query, "fl[]": ["identifier", "title", "date", "year", "mediatype", "subject"],
        "rows": rows, "sort[]": "downloads desc", "output": "json",
    })
    resp.raise_for_status()
    return list(resp.json().get("response", {}).get("docs", []))


def news_url(topic: Topic) -> str:
    q = topic.news_query
    if not re.search(r"Portland|Oregon", q):
        q += " Oregon"
    return GOOGLE_NEWS.format(q=quote_plus(q))


def collect(context: LaneContext, fetch: Fetch = _parse_feed, search: Search = search_archive) -> LaneResult:
    result = LaneResult(source="history_feeds+topic_search")
    by_key: dict[str, LaneRecord] = {}

    def keep(record: LaneRecord | None, origin: str) -> None:
        if record is None:
            result.skipped[origin] = result.skipped.get(origin, 0) + 1
            return
        held = by_key.get(record.key)
        if held is None:
            by_key[record.key] = record
            result.records.append(record)
        else:   # found again under another topic: one record, both topics
            held.facts["topics"] = sorted(set(held.facts["topics"]) | set(record.facts["topics"]))

    for name, (url, publisher) in FEEDS.items():
        try:
            feed = fetch(name, url, TIMEOUT)
        except Exception as exc:
            result.errors.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        entries = list(getattr(feed, "entries", None) or [])
        if not entries:
            result.errors.append(f"{name}: no items")
            continue
        result.fetched += len(entries)
        stamped = feed_stamps_dates(entries)
        for entry in entries:
            keep(to_record(name, publisher, entry, dated=not stamped), name)

    for topic in TOPICS:
        try:
            entries = list(getattr(fetch("google_news", news_url(topic), TIMEOUT), "entries", None) or [])
        except Exception as exc:
            result.errors.append(f"google_news[{topic.key}]: {type(exc).__name__}: {exc}")
            entries = []
        result.fetched += len(entries[:NEWS_PER_TOPIC])
        for entry in entries[:NEWS_PER_TOPIC]:
            keep(news_record(topic, entry), "google_news")
        try:
            docs = search(topic.archive_query, ARCHIVE_PER_TOPIC)
        except Exception as exc:
            result.errors.append(f"internet_archive[{topic.key}]: {type(exc).__name__}: {exc}")
            docs = []
        result.fetched += len(docs)
        for doc in docs:
            keep(archive_record(topic, doc), "internet_archive")
    return result


def news_record(topic: Topic, entry: Any) -> LaneRecord | None:
    """A Google News result. The title's trailing " - Publisher" is the publisher."""
    publisher = clean(getattr(getattr(entry, "source", None), "title", "") or (entry.get("source") or {}).get("title", ""))
    title = clean(getattr(entry, "title", ""))
    if publisher and title.endswith(f" - {publisher}"):
        title = title[: -len(publisher) - 3].strip()
    record = to_record("google_news", publisher or "Google News", _with_title(entry, title))
    if record is not None:
        record.facts["topics"] = sorted({topic.key, *record.facts["topics"]})
        record.facts["found_by"] = f"google_news:{topic.key}"
    return record


def archive_record(topic: Topic, doc: dict[str, Any]) -> LaneRecord | None:
    """An Internet Archive item: a book, document, photo, film or recording."""
    ident = str(doc.get("identifier") or "").strip()
    title = clean(doc.get("title"))
    if not ident or not title:
        return None
    subjects = doc.get("subject") or []
    subjects = [subjects] if isinstance(subjects, str) else list(subjects)
    year = doc.get("year")
    try:
        year = int(str(year)[:4]) if year else None
    except ValueError:
        year = None
    text = f"{title} {' '.join(map(str, subjects))}"
    return LaneRecord(
        lane=LANE,
        key=stable_key("archive.org", ident),
        kind=str(doc.get("mediatype") or "item"),
        title=title[:300],
        source="internet_archive",
        source_url=ARCHIVE_ITEM.format(id=ident),
        occurred_at=None,       # an upload date is not when the history happened
        facts={
            "publisher": "Internet Archive",
            "year": year,
            "subjects": [clean(x) for x in subjects][:10],
            "years_mentioned": years_mentioned(text),
            "mentions_portland": bool(_PORTLAND.search(text)),
            "topics": sorted({topic.key, *topics_for(text)}),
            "found_by": f"internet_archive:{topic.key}",
            "date_from_feed": False,
        },
    )


class _with_title:
    """An entry with its title replaced, everything else passed through."""

    def __init__(self, entry: Any, title: str) -> None:
        self._entry, self.title = entry, title

    def __getattr__(self, name: str) -> Any:
        return getattr(self._entry, name)


def feed_stamps_dates(entries: list[Any]) -> bool:
    """True when every entry carries the same date: the feed's own stamp, not publication.

    Project MUSE, for one, dates every article with the day the feed is read.
    Keeping that date would make an old article look new.
    """
    dates = {_entry_date(e) for e in entries}
    return len(entries) > 1 and len(dates) == 1 and None not in dates


def to_record(source: str, publisher: str, entry: Any, dated: bool = True) -> LaneRecord | None:
    """One article, or None when the entry has no title or no link."""
    title = clean(getattr(entry, "title", ""))
    link = str(getattr(entry, "link", "") or "").strip()
    if not title or not link.startswith(("http://", "https://")):
        return None
    body = clean(_get_text(entry))
    summary = body[len(title):].strip() if body.startswith(title) else body
    published = _entry_date(entry) if dated else None
    return LaneRecord(
        lane=LANE,
        key=stable_key(link),
        kind="article",
        title=title[:300],
        source=source,
        source_url=link,
        occurred_at=published.isoformat() if published else None,
        facts={
            "publisher": publisher,
            "summary": summary[:600],
            "years_mentioned": years_mentioned(f"{title} {summary}"),
            "mentions_portland": bool(_PORTLAND.search(f"{title} {summary}")),
            "topics": topics_for(f"{title} {summary}"),
            "date_from_feed": dated,
        },
    )


def clean(text: Any) -> str:
    """Feed HTML to plain text on one line."""
    return " ".join(html.unescape(_TAG.sub(" ", str(text or ""))).split())


def years_mentioned(text: str) -> list[int]:
    """Distinct years the text names, oldest first."""
    return sorted({int(y) for y in _YEAR.findall(text)})
