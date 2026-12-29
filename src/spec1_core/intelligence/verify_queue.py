# @domain:   intelligence
# @module:   intelligence_verify_queue
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core/schemas/models

"""Signals waiting for a model check, kept beside the store (CLS-1000 F-06).

When a full run gets no answer from any model, the signal is not stored: a stored
signal counts as seen, so it would never be checked. It goes in this file with its
gate results instead, and the next full run takes it first, even if it has left the
feed or grown too old for the velocity gate.

The file is append-only. A signal has left the queue once its ID is in the store, so
a crash between the two can't lose it or store it twice.

This file is the only copy of what it holds, so a backup of the store must include
it (F-09). ``verify_queue_path`` is the one place its name is decided.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from spec1_core.schemas.models import Opportunity, Signal


def verify_queue_path(store_path: Path | str) -> Path:
    """``<store>_verify_queue.jsonl``, beside the store."""
    store = Path(store_path)
    return store.with_name(f"{store.stem}_verify_queue.jsonl")


@dataclass
class QueuedSignal:
    """A signal that passed its desk's selection, with the gate results it had then."""

    signal: Signal
    opportunity: Opportunity

    @classmethod
    def from_dict(cls, entry: dict) -> QueuedSignal:
        signal = dict(entry["signal"])
        signal["published_at"] = datetime.fromisoformat(signal["published_at"])
        return cls(Signal(**signal), Opportunity(**entry["opportunity"]))


class VerifyQueue:
    """Append-only JSONL file of :class:`QueuedSignal`."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.unreadable_lines = 0  # set by the last read_all()

    def append(self, item: QueuedSignal, run_id: str) -> None:
        """Add one signal and force it to disk: nothing else holds it."""
        line = json.dumps({
            "signal": item.signal.to_dict(),
            "opportunity": item.opportunity.to_dict(),
            "queued_by_run": run_id,
            "queued_at": datetime.now(timezone.utc).isoformat(),
        }, sort_keys=True, default=str).encode("utf-8") + b"\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+b") as fh:
            # Start a new line if a crash cut the last one short, so only that one is lost.
            if fh.seek(0, os.SEEK_END):
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    line = b"\n" + line
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())

    def read_all(self) -> list[QueuedSignal]:
        """Every signal ever queued, oldest first. Counts the lines it can't read."""
        self.unreadable_lines = 0
        items: list[QueuedSignal] = []
        if not self.path.exists():
            return items
        for line in self.path.read_bytes().splitlines():
            if not line.strip():
                continue
            try:
                items.append(QueuedSignal.from_dict(json.loads(line)))
            except (ValueError, KeyError, TypeError):
                self.unreadable_lines += 1
        return items

    def pending(self, stored: set[str]) -> list[QueuedSignal]:
        """Queued signals whose ID is not in *stored*, oldest first, each once."""
        waiting: dict[str, QueuedSignal] = {}
        for item in self.read_all():
            if item.signal.signal_id not in stored:
                waiting.setdefault(item.signal.signal_id, item)
        return list(waiting.values())


def waiting_note(stats: dict) -> str:
    """One sentence for a brief about signals no model has checked, or ''."""
    n = stats.get("signals_waiting", 0)
    if not n:
        return ""
    return (f"{n} signal{'s are' if n > 1 else ' is'} waiting for a model check: no model answered. "
            "The next full run takes them first.")
