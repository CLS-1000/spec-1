# @domain:   intelligence
# @module:   lanes_store
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_core

"""Append-only lane files under ``<spec1_home>/data/lanes/``.

``<lane>.jsonl`` holds envelopes; ``runs.jsonl`` holds one line per lane run.
A record is written when it is new or when its payload changed (for example, a
model has since checked it), never just because it was seen again. The latest
line for a record_id is the current one.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from spec1_core.intelligence.store import spec1_home
from spec1_labels import DATA_STATUS_LIVE
from spec1_lanes.record import LaneRecord

try:
    import fcntl
except ImportError:  # native Windows: no lock between processes
    fcntl = None

logger = logging.getLogger(__name__)


def lanes_dir() -> Path:
    return spec1_home() / "data" / "lanes"


def _read(path: Path) -> Iterator[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                row = None
            if isinstance(row, dict):
                yield row
            else:
                logger.warning("%s line %d is unreadable; skipped", path, number)


def _append(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows)
    with path.open("a+b") as fh:
        # A crash can leave a half-written last line. Close it off so it spoils only itself.
        if fh.tell():
            fh.seek(-1, 2)
            if fh.read(1) != b"\n":
                text = "\n" + text
        fh.write(text.encode("utf-8"))


@contextmanager
def lane_lock(lane: str) -> Iterator[None]:
    """Keep two runs of one lane from storing the same record twice."""
    path = lanes_dir() / f".{lane}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def latest_records(lane: str) -> dict[str, dict[str, Any]]:
    """The current envelope for each record_id in a lane."""
    return {r["record_id"]: r for r in _read(lanes_dir() / f"{lane}.jsonl") if r.get("record_id")}


def read_lane(lane: str) -> Iterator[dict[str, Any]]:
    """Every envelope a lane stored, oldest first; the first line for a record_id is when it was first seen."""
    return _read(lanes_dir() / f"{lane}.jsonl")


def save_records(lane: str, records: list[LaneRecord]) -> dict[str, int]:
    """Store live records that are new or changed. Sample records are refused and counted."""
    counts = {"new": 0, "updated": 0, "known": 0, "sample_refused": 0}
    with lane_lock(lane):
        current = {rid: r["payload"] for rid, r in latest_records(lane).items()}
        rows = []
        for record in records:
            if record.data_status != DATA_STATUS_LIVE:
                counts["sample_refused"] += 1
                continue
            envelope = record.to_envelope()
            known = current.get(record.record_id)
            if known == json.loads(json.dumps(envelope["payload"])):
                counts["known"] += 1
                continue
            counts["new" if known is None else "updated"] += 1
            current[record.record_id] = json.loads(json.dumps(envelope["payload"]))
            rows.append(envelope)
        _append(lanes_dir() / f"{lane}.jsonl", rows)
    return counts


def save_run(run: dict[str, Any]) -> None:
    _append(lanes_dir() / "runs.jsonl", [run])


def read_runs() -> list[dict[str, Any]]:
    return list(_read(lanes_dir() / "runs.jsonl"))
