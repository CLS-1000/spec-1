# @domain:   intelligence
# @module:   lanes_history
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""History lane: Portland and Oregon history articles, one record per article.

It reads history publishers' feeds directly (not the scored news cycle): the
City of Portland Archives' Vintage Portland blog, the Oregon Historical
Quarterly, the City Archives collection on PDXScholar, Lost Oregon and the
Portland Mercury's history section. History pieces are not 72-hour news, so the
four gates do not apply and nothing here is analysis: ``analysis_tier`` stays
None. A feed that fails is listed in the run's errors and the others still run.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable

from spec1_core.signal.harvester import _entry_date, _get_text, _parse_feed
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

Fetch = Callable[[str, str, int], Any]


def collect(context: LaneContext, fetch: Fetch = _parse_feed) -> LaneResult:
    result = LaneResult(source="history_feeds")
    seen: set[str] = set()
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
            record = to_record(name, publisher, entry, dated=not stamped)
            if record is None:
                result.skipped[name] = result.skipped.get(name, 0) + 1
            elif record.key not in seen:
                seen.add(record.key)
                result.records.append(record)
    return result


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
            "date_from_feed": dated,
        },
    )


def clean(text: Any) -> str:
    """Feed HTML to plain text on one line."""
    return " ".join(html.unescape(_TAG.sub(" ", str(text or ""))).split())


def years_mentioned(text: str) -> list[int]:
    """Distinct years the text names, oldest first."""
    return sorted({int(y) for y in _YEAR.findall(text)})
