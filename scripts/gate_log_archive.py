"""Keep the gate decision log on the data branch, gzipped and split by month (F-07).

The cycle appends one line per gate decision to ``<store>_gate_decisions.jsonl``.
``run-cycle.yml`` copied named files to the data branch but never this one, so
every run started without it and the rejection record was lost. This script:

    restore <archive_dir> <log>      join <archive_dir>/*.jsonl.gz into <log>; print its lines
    archive <log> <archive_dir>      split <log> by the month of logged_at into
                                     <archive_dir>/<YYYY-MM>.jsonl.gz (undated.jsonl.gz
                                     for a line with no readable month); print its lines
    verify <archive_dir> --before N --cycle-log FILE
                                     fail unless the lines in <archive_dir> minus N equal
                                     the run's "gate_decisions_logged" count in FILE

Links are left out. The data branch is public, and links to rejected items must not
be, so ``archive`` writes only the fields in PUBLIC_FIELDS, for passed and blocked
lines alike. It is an allowlist: a field added to the log later stays private until
it is listed here. A line that can't be parsed could hold a link too, so its text is
never copied; {"unreadable": true} goes to undated.jsonl.gz in its place and the
line count still matches. The log inside the run keeps its links until the run ends;
lines restored from the archive have none.

Lines are written with sorted keys, and gzip with no name and no timestamp, so a
month that gained no lines is byte-identical and the data branch commit only touches
the months a run wrote to. Stdlib only.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import sys
from pathlib import Path

UNDATED = "undated"
UNREADABLE = {"unreadable": True}
# The only fields that reach the public data branch. "url" is left out on purpose.
PUBLIC_FIELDS = frozenset({
    "run_id", "signal_id", "source", "decision", "failed_gates", "gates",
    "opportunity_id", "logged_at",
})
_MONTH = re.compile(r"^\d{4}-\d{2}")
_COUNT = re.compile(r"^\s*gate_decisions_logged:\s*(\d+)\s*$", re.MULTILINE)


def _public(line: str) -> dict:
    """The part of a log line that may be public; UNREADABLE if it isn't a record."""
    try:
        record = json.loads(line)
    except ValueError:
        return UNREADABLE
    if not isinstance(record, dict) or record == UNREADABLE:
        return UNREADABLE
    return {key: value for key, value in record.items() if key in PUBLIC_FIELDS}


def _month(record: dict) -> str:
    stamp = record.get("logged_at")
    if isinstance(stamp, str) and _MONTH.match(stamp):
        return stamp[:7]
    return UNDATED


def _archives(archive_dir: Path) -> list[Path]:
    if not archive_dir.is_dir():
        return []
    return sorted(archive_dir.glob("*.jsonl.gz"))


def _read(path: Path) -> list[str]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [line if line.endswith("\n") else line + "\n" for line in handle if line.strip()]


def count(archive_dir: Path) -> int:
    """Lines held in the monthly archives."""
    return sum(len(_read(path)) for path in _archives(archive_dir))


def restore(archive_dir: Path, log: Path) -> int:
    """Rebuild the workspace log from the archives, oldest month first."""
    lines = [line for path in _archives(archive_dir) for line in _read(path)]
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(lines), encoding="utf-8")
    return len(lines)


def _write_gzip(path: Path, lines: list[str]) -> None:
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0, compresslevel=9) as handle:
        handle.write("".join(lines).encode("utf-8"))
    data = buffer.getvalue()
    if path.is_file() and path.read_bytes() == data:
        return
    temp = path.with_suffix(".partial")
    temp.write_bytes(data)
    temp.replace(path)


def archive(log: Path, archive_dir: Path) -> int:
    """Write the public part of each log line into one gzip file per month; return how many."""
    months: dict[str, list[str]] = {}
    if log.is_file():
        # errors="replace": a bad byte must not stop the run's data from being committed.
        with log.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.strip():
                    record = _public(line)
                    months.setdefault(_month(record), []).append(
                        json.dumps(record, sort_keys=True) + "\n")
    archive_dir.mkdir(parents=True, exist_ok=True)
    for month, lines in months.items():
        _write_gzip(archive_dir / f"{month}.jsonl.gz", lines)
    return sum(len(lines) for lines in months.values())


def verify(archive_dir: Path, before: int, cycle_log: Path) -> tuple[bool, str]:
    text = cycle_log.read_text(encoding="utf-8", errors="replace") if cycle_log.is_file() else ""
    found = _COUNT.findall(text)
    if not found:
        return False, f"no gate_decisions_logged count in {cycle_log}"
    logged = int(found[-1])
    added = count(archive_dir) - before
    if added != logged:
        return False, (
            f"gate log mismatch: {added} lines added to {archive_dir}, "
            f"but the run logged {logged} gate decisions"
        )
    return True, f"gate log: {added} lines added, matching gate_decisions_logged={logged}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("archive_dir", type=Path)
    p_restore.add_argument("log", type=Path)
    p_archive = sub.add_parser("archive")
    p_archive.add_argument("log", type=Path)
    p_archive.add_argument("archive_dir", type=Path)
    p_verify = sub.add_parser("verify")
    p_verify.add_argument("archive_dir", type=Path)
    p_verify.add_argument("--before", type=int, required=True)
    p_verify.add_argument("--cycle-log", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "restore":
        print(restore(args.archive_dir, args.log))
        return 0
    if args.command == "archive":
        print(archive(args.log, args.archive_dir))
        return 0
    ok, message = verify(args.archive_dir, args.before, args.cycle_log)
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
