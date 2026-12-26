# @domain:   intelligence
# @module:   signal_harvester
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core/config/calibration.py

"""RSS Harvester — ported from cls_osint/collectors/rss.py.

Fetches RSS feeds using feedparser and produces Signal dataclass instances.
Sources: see DEFAULT_FEEDS. Every feed there needs a SOURCE_CREDIBILITY entry.
"""

from __future__ import annotations

import hashlib
import logging
import re
import ssl
import urllib.request
from datetime import datetime, timezone
from typing import Iterator, Optional

import feedparser
import requests

from spec1_core.schemas.models import Signal
from spec1_labels import SIGNAL_DATE_MISSING_KEY

logger = logging.getLogger(__name__)

DEFAULT_FEEDS: dict[str, str] = {
    "war_on_the_rocks": "https://warontherocks.com/feed/",
    "cipher_brief": "https://www.thecipherbrief.com/feed",
    "just_security": "https://www.justsecurity.org/feed/",
    "rand": "https://www.rand.org/blog.xml",
    "atlantic_council": "https://www.atlanticcouncil.org/feed/",
    "defense_one": "https://www.defenseone.com/rss/all/",
    # DPRK / Korea intelligence feeds
    "38_north": "https://www.38north.org/feed/",
    "nk_news": "https://www.nknews.org/feed/",
    "csis_korea": "https://beyondparallel.csis.org/feed/",
    "yonhap": "https://en.yna.co.kr/RSS/news.xml",
    # Law / accountability / politics (already calibrated in SOURCE_CREDIBILITY)
    "lawfare": "https://www.lawfaremedia.org/feeds/articles",
    "propublica": "https://www.propublica.org/feeds/propublica/main",
    "politico": "https://rss.politico.com/politics-news.xml",
    # Think tanks and policy research
    "bellingcat": "https://www.bellingcat.com/feed/",
    "crisis_group": "https://www.crisisgroup.org/rss.xml",
    "rusi": "https://www.rusi.org/rss/latest-commentary.xml",
    "chatham_house": "https://www.chathamhouse.org/path/whatsnew.xml",
    "ecfr": "https://ecfr.eu/feed/",
    "aspi_strategist": "https://www.aspistrategist.org.au/feed/",
    "lowy_interpreter": "https://www.lowyinstitute.org/the-interpreter/rss.xml",
    "arms_control_association": "https://www.armscontrol.org/rss.xml",
    "stimson": "https://www.stimson.org/feed/",
    "small_wars_journal": "https://smallwarsjournal.com/feed/",
    # Defense press
    "breaking_defense": "https://breakingdefense.com/feed/",
    "defense_news": "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml",
    "usni_news": "https://news.usni.org/feed",
    "long_war_journal": "https://www.longwarjournal.org/feed",
    "military_times": "https://www.militarytimes.com/arc/outboundfeeds/rss/?outputType=xml",
    "task_and_purpose": "https://taskandpurpose.com/feed/",
    # World affairs and world news
    "foreign_policy": "https://foreignpolicy.com/feed/",
    "the_diplomat": "https://thediplomat.com/feed/",
    "bbc_world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "guardian_world": "https://www.theguardian.com/world/rss",
    "npr_world": "https://feeds.npr.org/1004/rss.xml",
    "dw": "https://rss.dw.com/rdf/rss-en-world",
    "france24": "https://www.france24.com/en/rss",
    "rferl": "https://www.rferl.org/api/",
    "meduza": "https://meduza.io/rss/en/all",
    "kyiv_independent": "https://kyivindependent.com/news-archive/rss/",
    "daily_nk": "https://www.dailynk.com/english/feed/",
    # US politics, courts and accountability
    "npr_politics": "https://feeds.npr.org/1014/rss.xml",
    "roll_call": "https://rollcall.com/feed/",
    "scotusblog": "https://www.scotusblog.com/feed/",
    "courthouse_news": "https://www.courthousenews.com/feed/",
    "occrp": "https://www.occrp.org/en/feed",
    "icij": "https://www.icij.org/feed/",
    "the_intercept": "https://theintercept.com/feed/?lang=en",
    # Official sources: authentic releases, but each speaks for itself
    "us_doj": "https://www.justice.gov/news/rss?type=press_release",
    "us_state_department": "https://www.state.gov/rss-feed/press-releases/feed/",
    "us_defense_department": "https://www.war.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=945&max=10",
    "gao": "https://www.gao.gov/rss/reports.xml",
    "cisa": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
    "un_news": "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
    # Cyber and influence operations
    "krebs_on_security": "https://krebsonsecurity.com/feed/",
    "the_record": "https://therecord.media/feed/",
    "cyberscoop": "https://cyberscoop.com/feed/",
    "citizen_lab": "https://citizenlab.ca/feed/",
    "dfrlab": "https://dfrlab.org/feed/",
    "euvsdisinfo": "https://euvsdisinfo.eu/feed/",
    # Oregon and the states
    "opb": "https://www.opb.org/arc/outboundfeeds/rss/?outputType=xml",
    "oregon_capital_chronicle": "https://oregoncapitalchronicle.com/feed/",
    "stateline": "https://www.stateline.org/feed/",
}

TIMEOUT = 15
_HEADERS = {"User-Agent": "spec1-engine/0.2"}

# Sources that need SSL verification disabled (cert chain issues on this host)
_SSL_UNVERIFIED = {"cipher_brief"}

# Sources whose feeds contain stray invalid XML characters that need scrubbing
_SANITIZE_XML: set[str] = set()

# Regex matching XML-illegal control characters (except tab/LF/CR)
_ILLEGAL_XML_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f"
    r"\ud800-\udfff"
    r"\ufffe\uffff]"
)


_WIRE_PREFIX_RE = re.compile(
    r"^\s*\((?:URGENT|[0-9]+(?:st|nd|rd|th)?\s*LD|LEAD)\)\s*",
    re.IGNORECASE,
)
_YONHAP_URL_RE = re.compile(
    r"(https?://en\.yna\.co\.kr/view/AEN\d{12})\d{2}(\d{3})",
    re.IGNORECASE,
)


def _canonicalize_wire_item(url: str, title: str) -> tuple[str, str]:
    """Strip wire edition prefixes and collapse rolling update URLs."""
    canon_title = _WIRE_PREFIX_RE.sub("", title).strip()
    canon_url = _YONHAP_URL_RE.sub(r"\1_BASE_\2", url)
    return canon_url, canon_title


def _make_signal_id(url: str, title: str) -> str:
    canon_url, canon_title = _canonicalize_wire_item(url, title)
    raw = f"{canon_url}::{canon_title}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _entry_date(entry: feedparser.FeedParserDict) -> Optional[datetime]:
    """Return the entry's published (or updated) datetime, or None if it has none."""
    if hasattr(entry, "published_parsed") and entry.published_parsed:
        try:
            t = entry.published_parsed
            return datetime(*t[:6], tzinfo=timezone.utc)
        except Exception:
            pass
    if hasattr(entry, "updated_parsed") and entry.updated_parsed:
        try:
            t = entry.updated_parsed
            return datetime(*t[:6], tzinfo=timezone.utc)
        except Exception:
            pass
    return None


def _parse_date(entry: feedparser.FeedParserDict) -> datetime:
    """Extract published datetime from a feedparser entry (now() when it has none)."""
    return _entry_date(entry) or datetime.now(timezone.utc)


def _get_text(entry: feedparser.FeedParserDict) -> str:
    """Extract text content from a feedparser entry."""
    parts = []
    if hasattr(entry, "title") and entry.title:
        parts.append(str(entry.title))
    if hasattr(entry, "summary") and entry.summary:
        parts.append(str(entry.summary))
    elif hasattr(entry, "description") and entry.description:
        parts.append(str(entry.description))
    if hasattr(entry, "content") and entry.content:
        for c in entry.content:
            if hasattr(c, "value") and c.value:
                parts.append(str(c.value))
                break
    return " ".join(parts)


def _get_author(entry: feedparser.FeedParserDict) -> str:
    if hasattr(entry, "author") and entry.author:
        return str(entry.author)
    if hasattr(entry, "author_detail") and entry.author_detail:
        return str(entry.author_detail.get("name", ""))
    return ""


_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}


def _fetch_raw_sanitized(url: str, timeout: int) -> bytes:
    """Fetch URL with requests, strip illegal XML control chars, return bytes."""
    resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=timeout, verify=True)
    resp.raise_for_status()
    text = resp.text
    text = _ILLEGAL_XML_RE.sub("", text)
    return text.encode("utf-8")


def _fetch_raw_no_ssl(url: str, timeout: int) -> bytes:
    """Fetch URL ignoring SSL verification errors, return raw bytes."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
        return resp.read()


def _parse_feed(name: str, url: str, timeout: int) -> feedparser.FeedParserDict:
    """Return a feedparser result, applying source-specific workarounds."""
    if name in _SSL_UNVERIFIED:
        raw = _fetch_raw_no_ssl(url, timeout)
        return feedparser.parse(raw)

    if name in _SANITIZE_XML:
        raw = _fetch_raw_sanitized(url, timeout)
        return feedparser.parse(raw)

    # Default path: sanitize every feed proactively; fall back to
    # feedparser's own fetch only if the sanitized fetch fails.
    try:
        raw = _fetch_raw_sanitized(url, timeout)
        return feedparser.parse(raw)
    except Exception:
        return feedparser.parse(url, request_headers=_HEADERS)


def _empty_reason(parsed: feedparser.FeedParserDict) -> str:
    """Say why a feed gave nothing: refused, not a feed, or a working feed with no items."""
    status = parsed.get("status")
    if isinstance(status, int) and status >= 400:
        return f"the site refused the request (HTTP {status})"
    if parsed.get("bozo"):
        return f"the answer is not a readable feed ({parsed.get('bozo_exception')})"
    return "the feed works but lists no items right now"


def fetch_feed(
    name: str,
    url: str,
    run_id: str = "",
    environment: str = "production",
    timeout: int = TIMEOUT,
    problems: Optional[dict[str, str]] = None,
) -> Iterator[Signal]:
    """Fetch a single RSS feed and yield Signal instances.

    When the feed has no entries, the reason is put in ``problems[name]``.
    """
    parsed = _parse_feed(name, url, timeout)

    if problems is not None and not parsed.get("entries"):
        problems[name] = _empty_reason(parsed)

    if parsed.get("bozo") and not parsed.get("entries"):
        bozo_exc = parsed.get("bozo_exception")
        logger.warning("Failed to parse feed %s: %s (skipping)", name, bozo_exc)
        return

    for entry in parsed.get("entries", []):
        title = getattr(entry, "title", "") or ""
        link = getattr(entry, "link", "") or ""

        if not title or not link:
            continue

        text = _get_text(entry)
        author = _get_author(entry)
        dated = _entry_date(entry)
        published_at = dated or datetime.now(timezone.utc)
        metadata = {"feed_url": url, "tags": [name], "title": title}
        if dated is None:
            metadata[SIGNAL_DATE_MISSING_KEY] = True

        yield Signal(
            signal_id=_make_signal_id(link, title),
            source=name,
            source_type="rss",
            text=text,
            url=link,
            author=author,
            published_at=published_at,
            velocity=0.0,
            engagement=0.0,
            run_id=run_id,
            environment=environment,
            metadata=metadata,
        )


def harvest_all(
    feeds: Optional[dict[str, str]] = None,
    run_id: str = "",
    environment: str = "production",
    timeout: int = TIMEOUT,
) -> dict:
    """Fetch all feeds and return signals plus any errors."""
    if feeds is None:
        feeds = DEFAULT_FEEDS
    signals: list[Signal] = []
    errors: dict[str, str] = {}

    reasons: dict[str, str] = {}
    for name, url in feeds.items():
        try:
            batch = list(fetch_feed(name, url, run_id=run_id, environment=environment,
                                    timeout=timeout, problems=reasons))
            signals.extend(batch)
            if not batch:
                # A blocked or moved feed often answers with an empty or HTML page.
                # Report it, or a dead source looks the same as a quiet one.
                errors[name] = f"no items returned: {reasons.get(name, 'no entry had a title and a link')}"
        except Exception as exc:
            errors[name] = str(exc)

    return {"signals": signals, "errors": errors}
