# @domain:   intelligence
# @module:   signal_roundups
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_labels

"""Standing roundup pages: recurring link lists and trackers, not one story each.

They name dozens of subjects, so they hit many novelty terms and outscore real
stories. Matching is by source and title, one pattern for each page seen in the
daily runs, so an ordinary headline that mentions a tracker still gets through.
To add a page, add its source key and the part of the title that never changes.
"""

from __future__ import annotations

import re

from spec1_core.schemas.models import Signal

ROUNDUP_TITLES: dict[str, re.Pattern[str]] = {
    "just_security": re.compile(r"^Early Edition:", re.I),
    "small_wars_journal": re.compile(r"National Security and Korean News and Commentary", re.I),
    "un_news": re.compile(r"^World News in Brief:", re.I),
    "usni_news": re.compile(
        r"^USNI News\b.*\b(Fleet and Marine Tracker|Dateline Tracker|Western Pacific Pulse)\b", re.I),
}


def is_roundup(signal: Signal) -> bool:
    """True when the item is one of its source's standing roundup pages."""
    pattern = ROUNDUP_TITLES.get(signal.source)
    if pattern is None:
        return False
    title = str((signal.metadata or {}).get("title") or signal.text or "")
    return pattern.search(" ".join(title.split())) is not None
