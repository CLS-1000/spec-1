# @domain:   intelligence
# @module:   lanes_web
# @loc:      gh_main
# @status:   testing
# @depends:  requests, feedparser

"""How the official-record lanes fetch. A refusal or a bad answer raises, so the lane reports it."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import feedparser
import requests

TIMEOUT = 30
HEADERS = {"User-Agent": "spec1-engine/0.8 (+https://github.com/CLS-1000/spec-1)"}


def get(url: str, *, headers: dict[str, str] | None = None, **params: Any) -> requests.Response:
    response = requests.get(url, params=params or None, headers=headers or HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    return response


def get_json(url: str, *, headers: dict[str, str] | None = None, **params: Any) -> Any:
    return get(url, headers=headers, **params).json()


def get_entries(url: str) -> list[Any]:
    """The items of an RSS or Atom feed."""
    parsed = feedparser.parse(get(url).content)
    if parsed.get("bozo") and not parsed.get("entries"):
        raise ValueError(f"not a readable feed: {parsed.get('bozo_exception')}")
    return list(parsed.get("entries", []))


def now() -> datetime:
    return datetime.now(timezone.utc)


def day_iso(text: Any, *formats: str) -> str | None:
    """A date with no time as ISO 8601 at midnight UTC, or None when it is not a date."""
    for fmt in formats or ("%Y-%m-%d",):
        try:
            return datetime.strptime(str(text or "").strip(), fmt).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            continue
    return None
