# @domain:   intelligence
# @module:   signal_coverage
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Coverage counter: how many other outlets are running a story, from GDELT.

The GDELT Project (https://www.gdeltproject.org/) publishes a file of the news
articles it saw every 15 minutes. This module reads the recent files, keeps
only outlet, headline and link, and compares headlines with SPEC-1's items.

What the count is not: confirmation. Many outlets run the same wire story, so
the result gives the number of outlets and, separately, the number of different
headlines among them. Nothing here changes a gate, a score or a classification.
Matching is by shared headline words; a story told in different words is missed.
"""

from __future__ import annotations

import gzip
import html
import io
import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urlparse

import requests

# Google's address for GDELT's own bucket; its certificate matches the host.
GDELT_BASE = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv2"
SOURCE_NAME = "GDELT Project"
FILE_MINUTES = 15
DEFAULT_HOURS = 24
MAX_HOURS = 72
CACHE_KEEP_HOURS = 96
MAX_FILE_BYTES = 60_000_000

# A match needs this much weighted headline overlap and this many shared words.
MATCH_THRESHOLD = 0.50
MIN_SHARED_WORDS = 3
# Headlines at least this alike count as one text copied between outlets.
COPY_THRESHOLD = 0.80
# Words in more headlines than this share are too common to find candidates by.
COMMON_WORD_SHARE = 0.01
MAX_EXAMPLES = 5

_GKG_COLUMNS = 27
_TITLE_RE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", re.S)
_WORD_RE = re.compile(r"[^\W_]+")
_SITE_SUFFIX_RE = re.compile(r"\s+(?:[|»]|[-–—])\s+[^|»]{2,40}$")
_STOPWORDS = frozenset(
    "a an and are as at be been but by can could did do does for from had has have he her his how i if in "
    "into is it its may more most new news no not of on or our out over said say says she should so than "
    "that the their them they this to up us was we were what when where which who why will with would you "
    "your after about against amid before during now "
    # Dates and roundup labels match every daily roundup to every other one.
    "january february march april june july august september october november december "
    "monday tuesday wednesday thursday friday saturday sunday edition".split()
)
_YEAR_RE = re.compile(r"(?:19|20)\d\d$")
_SECOND_LEVEL = frozenset({"co", "com", "org", "net", "gov", "ac", "edu"})


@dataclass(frozen=True)
class Article:
    outlet: str
    title: str
    url: str


@dataclass
class ArticleSet:
    """Articles read for one run, and how complete the read was."""

    articles: list[Article] = field(default_factory=list)
    hours: int = DEFAULT_HOURS
    files_expected: int = 0
    files_read: int = 0
    files_missing: int = 0


# ─── Reading GDELT ───────────────────────────────────────────────────────────

def file_stamps(now: datetime, hours: int) -> list[str]:
    """Names of the 15-minute files covering the last *hours*, newest first."""
    end = now.astimezone(timezone.utc)
    end = end.replace(minute=end.minute // FILE_MINUTES * FILE_MINUTES, second=0, microsecond=0)
    return [
        (end - timedelta(minutes=FILE_MINUTES * i)).strftime("%Y%m%d%H%M%S")
        for i in range(hours * 60 // FILE_MINUTES)
    ]


def parse_gkg(raw_zip: bytes) -> list[Article]:
    """Outlet, headline and link from one GDELT GKG file. Rows without a headline are skipped."""
    articles: list[Article] = []
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
        with archive.open(archive.namelist()[0]) as handle:
            for line in io.TextIOWrapper(handle, encoding="utf-8", errors="replace", newline="\n"):
                cols = line.rstrip("\n").split("\t")
                if len(cols) != _GKG_COLUMNS:
                    continue
                match = _TITLE_RE.search(cols[-1])
                title = " ".join(html.unescape(match.group(1)).split()) if match else ""
                if title and cols[3]:
                    articles.append(Article(outlet=cols[3].lower(), title=title, url=cols[4]))
    return articles


def _read_cache(path: Path) -> Optional[list[Article]]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            return [Article(*row) for row in json.load(handle)]
    except (OSError, EOFError, ValueError, TypeError):
        return None


def _write_cache(path: Path, articles: list[Article]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    with gzip.open(partial, "wt", encoding="utf-8") as handle:
        json.dump([[a.outlet, a.title, a.url] for a in articles], handle)
    partial.replace(path)


def _prune_cache(cache_dir: Path, now: datetime) -> None:
    oldest = (now.astimezone(timezone.utc) - timedelta(hours=CACHE_KEEP_HOURS)).strftime("%Y%m%d%H%M%S")
    for path in cache_dir.glob("*.json.gz"):
        if path.name.split(".")[0] < oldest:
            path.unlink(missing_ok=True)


def _load_file(stamp: str, cache_dir: Path, timeout: int) -> Optional[list[Article]]:
    """One file's articles, from the cache or GDELT. None if it can't be read."""
    cached = cache_dir / f"{stamp}.json.gz"
    if cached.exists():
        articles = _read_cache(cached)
        if articles is not None:
            return articles
    try:
        response = requests.get(f"{GDELT_BASE}/{stamp}.gkg.csv.zip", timeout=timeout)
        if response.status_code != 200 or len(response.content) > MAX_FILE_BYTES:
            return None
        articles = parse_gkg(response.content)
    except (requests.RequestException, zipfile.BadZipFile, OSError, IndexError):
        return None
    try:
        _write_cache(cached, articles)
    except OSError:
        pass  # a full disk costs a re-download, not the count
    return articles


def load_articles(
    cache_dir: Path,
    hours: int = DEFAULT_HOURS,
    now: Optional[datetime] = None,
    timeout: int = 30,
    workers: int = 4,
) -> ArticleSet:
    """Read the last *hours* of GDELT. Only headlines are kept on disk, under *cache_dir*."""
    now = now or datetime.now(timezone.utc)
    hours = min(max(hours, 1), MAX_HOURS)
    stamps = file_stamps(now, hours)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda s: _load_file(s, cache_dir, timeout), stamps))
    _prune_cache(cache_dir, now)
    read = [r for r in results if r is not None]
    return ArticleSet(
        articles=[a for batch in read for a in batch],
        hours=hours,
        files_expected=len(stamps),
        files_read=len(read),
        files_missing=len(stamps) - len(read),
    )


# ─── Matching headlines ──────────────────────────────────────────────────────

def headline_words(title: str) -> frozenset[str]:
    """The words a headline is compared by: lower case, no site name, no filler."""
    trimmed = _SITE_SUFFIX_RE.sub("", title)
    if len(trimmed.split()) < 4:
        trimmed = title
    words = (w.lower() for w in _WORD_RE.findall(trimmed.replace("'s", "").replace("’s", "")))
    return frozenset(
        w for w in words
        if w not in _STOPWORDS and not _YEAR_RE.match(w) and (len(w) > 1 or w.isdigit())
    )


def _outlet_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _outlet_name(host: str) -> str:
    """The name part of a host: ``bbc`` for both bbc.com and www.bbc.co.uk."""
    labels = host.split(".")
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL:
        return labels[-3]
    return labels[-2] if len(labels) >= 2 else host


def _same_outlet(a: str, b: str) -> bool:
    return bool(a and b) and _outlet_name(a) == _outlet_name(b)


class CoverageIndex:
    """Compares headlines against one ArticleSet."""

    def __init__(self, article_set: ArticleSet) -> None:
        self.set = article_set
        self._words = [headline_words(a.title) for a in article_set.articles]
        self._count: Counter[str] = Counter(w for words in self._words for w in words)
        self._total = max(len(self._words), 1)
        self._postings: dict[str, list[int]] = defaultdict(list)
        common = max(self._total * COMMON_WORD_SHARE, 50)
        for i, words in enumerate(self._words):
            for word in words:
                if self._count[word] <= common:
                    self._postings[word].append(i)

    def _weight(self, words: Iterable[str]) -> float:
        # Rare words say more about which story this is than common ones.
        # Sorted, so float rounding is the same on every run.
        return sum(math.log(1 + self._total / (1 + self._count[w])) for w in sorted(words))

    def _similarity(self, a: frozenset[str], b: frozenset[str]) -> float:
        shared = self._weight(a & b)
        return shared / (self._weight(a | b) or 1.0)

    def lookup(self, title: str, url: str = "") -> dict:
        """Coverage of one headline. ``outlets`` never includes the item's own outlet."""
        words = headline_words(title)
        own = _outlet_of(url)
        candidates: set[int] = set()
        for word in words:
            candidates.update(self._postings.get(word, ()))
        hits: list[tuple[float, int]] = []
        for i in candidates:
            article = self.set.articles[i]
            if len(words & self._words[i]) < MIN_SHARED_WORDS or _same_outlet(article.outlet, own):
                continue
            score = self._similarity(words, self._words[i])
            if score >= MATCH_THRESHOLD:
                hits.append((score, i))
        hits.sort(key=lambda h: (-h[0], self.set.articles[h[1]].outlet, self.set.articles[h[1]].url))

        # Group near-identical headlines: one text, however many outlets carry it.
        groups: list[tuple[frozenset[str], set[str]]] = []
        for _, i in hits:
            for lead, outlets in groups:
                if self._similarity(lead, self._words[i]) >= COPY_THRESHOLD:
                    outlets.add(self.set.articles[i].outlet)
                    break
            else:
                groups.append((self._words[i], {self.set.articles[i].outlet}))

        examples: list[dict] = []
        shown: set[str] = set()
        for score, i in hits:
            article = self.set.articles[i]
            if article.outlet not in shown and len(examples) < MAX_EXAMPLES:
                shown.add(article.outlet)
                examples.append({"outlet": article.outlet, "title": article.title,
                                 "url": article.url, "match": round(score, 2)})
        return {
            "source": SOURCE_NAME,
            "outlets": len({self.set.articles[i].outlet for _, i in hits}),
            "different_headlines": len(groups),
            "most_copied": max((len(o) for _, o in groups), default=0),
            "window_hours": self.set.hours,
            "files_read": self.set.files_read,
            "files_expected": self.set.files_expected,
            "examples": examples,
        }


def describe(coverage: Optional[dict]) -> str:
    """One plain line for the console."""
    if not coverage:
        return "coverage not checked"
    n, kinds = coverage["outlets"], coverage["different_headlines"]
    if not n:
        return "no other outlet found"
    return (f"{n} other outlet{'s' if n != 1 else ''}, "
            f"{kinds} different headline{'s' if kinds != 1 else ''}")
