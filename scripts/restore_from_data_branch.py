#!/usr/bin/env python3
"""Restore the cycle's stores from the data branch into new files (CLS-1000 F-10).

run-cycle.yml keeps the daily state on the orphan `data` branch. This copies
spec1_intelligence.jsonl and spec1.db from a ref of that branch into a new
directory, checks them, and prints what it found. It never overwrites anything:
if a target file already exists it stops before writing, and it will not write
into the repo root, where the live stores are.

    git fetch origin data
    python scripts/restore_from_data_branch.py                     # origin/data -> restored_<UTC time>/
    python scripts/restore_from_data_branch.py --ref <commit> --out-dir /path/to/new/dir

Putting a restored store into service is a separate, deliberate step: stop
whatever writes the live store, move it aside, then move the restored file in.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STORES = ("spec1_intelligence.jsonl", "spec1.db")


def _git_show(repo: Path, ref: str, path: str) -> bytes | None:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def _ref_exists(repo: Path, ref: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def _check_jsonl(path: Path) -> int:
    with path.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip() and json.loads(line) is not None)


def _check_db(path: Path) -> dict[str, int]:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError(f"{path}: SQLite integrity check failed")
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {name: db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in tables}
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    parser.add_argument("--ref", default="origin/data")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = (args.out_dir or repo / f"restored_{stamp}").resolve()

    if out_dir == repo:
        print(
            f"Refusing to restore into {repo}: that is where the live stores are. "
            "Give --out-dir a new directory.",
            file=sys.stderr,
        )
        return 1
    targets = [out_dir / name for name in STORES]
    existing = [path for path in targets if path.exists()]
    if existing:
        print(
            f"Refusing to restore: {', '.join(map(str, existing))} already exists. "
            "Nothing was written.",
            file=sys.stderr,
        )
        return 1
    if not _ref_exists(repo, args.ref):
        print(f"No commit at {args.ref!r} in {repo} (try: git fetch origin data).", file=sys.stderr)
        return 1

    blobs = {name: _git_show(repo, args.ref, name) for name in STORES}
    missing = [name for name, data in blobs.items() if data is None]
    if missing:
        print(f"{args.ref} has no {', '.join(missing)}. Nothing was written.", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        for name, data in blobs.items():
            target = out_dir / name
            with target.open("xb") as handle:  # exclusive: never replaces a file
                handle.write(data or b"")
            written.append(target)
        records = _check_jsonl(out_dir / STORES[0])
        tables = _check_db(out_dir / STORES[1])
    except (OSError, ValueError, sqlite3.Error) as error:
        for path in written:
            path.unlink(missing_ok=True)
        print(f"Restore failed and was undone: {error}", file=sys.stderr)
        return 1

    print(f"Restored {args.ref} into {out_dir}:")
    print(f"  {STORES[0]}: {records} records")
    print(f"  {STORES[1]}: " + ", ".join(f"{t}={n}" for t, n in sorted(tables.items())))
    print("Nothing live was changed. Moving a restored store into service is up to you.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
