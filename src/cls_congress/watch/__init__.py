"""Watch modules follow named organizations between filings.

None is registered yet. A module must read a source: with nothing to read it
returns no signals, because every signal counts toward publishing a brief.
"""

from cls_congress.watch.base import WatchModule, WatchResult

__all__ = ["WatchModule", "WatchResult"]
