"""F-10: restoring stores never overwrites one.

scripts/restore_stores.py (historical) overwrote spec1_intelligence.jsonl and
spec1.db with no check. It now refuses when either exists. The current way back
is scripts/restore_from_data_branch.py, which writes the data branch's stores to
new files only. Everything here runs on throwaway repos under tmp_path.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "scripts" / "restore_stores.py"
NEW = ROOT / "scripts" / "restore_from_data_branch.py"


def _run(script: Path, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args], capture_output=True, text=True, cwd=cwd, check=False
    )


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _data_repo(tmp_path: Path) -> Path:
    """A repo whose `data` branch holds a JSONL store and a SQLite store."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "test")
    (repo / "README").write_text("x\n")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "switch", "-q", "--orphan", "data")
    records = [{"record_id": f"r{n}", "classification": "Monitor"} for n in range(3)]
    (repo / "spec1_intelligence.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
    )
    db = sqlite3.connect(repo / "spec1.db")
    db.execute("CREATE TABLE intel_records (record_id TEXT PRIMARY KEY)")
    db.executemany("INSERT INTO intel_records VALUES (?)", [(r["record_id"],) for r in records])
    db.commit()
    db.close()
    _git(repo, "add", "spec1_intelligence.jsonl", "spec1.db")
    _git(repo, "commit", "-q", "-m", "data: cycle")
    _git(repo, "switch", "-q", "develop")
    return repo


# --- The historical script -----------------------------------------------------------


def test_old_script_refuses_an_existing_jsonl_store_and_changes_nothing(tmp_path: Path) -> None:
    store, db = tmp_path / "spec1_intelligence.jsonl", tmp_path / "spec1.db"
    store.write_text('{"record_id": "live"}\n', encoding="utf-8")
    before = _digest(store)

    result = _run(OLD, "--jsonl", str(store), "--db", str(db), cwd=tmp_path)

    assert result.returncode != 0
    assert "refusing" in (result.stdout + result.stderr).lower()
    assert _digest(store) == before
    assert not db.exists()


def test_old_script_refuses_an_existing_db_and_changes_nothing(tmp_path: Path) -> None:
    store, db = tmp_path / "spec1_intelligence.jsonl", tmp_path / "spec1.db"
    sqlite3.connect(db).close()
    before = _digest(db)

    result = _run(OLD, "--jsonl", str(store), "--db", str(db), cwd=tmp_path)

    assert result.returncode != 0
    assert _digest(db) == before
    assert not store.exists()


def test_old_script_says_it_is_historical() -> None:
    assert "HISTORICAL" in OLD.read_text(encoding="utf-8")


# --- Restore from the data branch -----------------------------------------------------


def test_restores_the_data_branch_into_new_files(tmp_path: Path) -> None:
    repo = _data_repo(tmp_path)
    out = tmp_path / "restored"

    result = _run(NEW, "--repo", str(repo), "--ref", "data", "--out-dir", str(out), cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    lines = (out / "spec1_intelligence.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["record_id"] for line in lines] == ["r0", "r1", "r2"]
    db = sqlite3.connect(out / "spec1.db")
    assert db.execute("SELECT count(*) FROM intel_records").fetchone() == (3,)
    db.close()
    assert "3 records" in result.stdout


def test_refuses_when_a_target_exists_and_changes_nothing(tmp_path: Path) -> None:
    repo = _data_repo(tmp_path)
    out = tmp_path / "restored"
    out.mkdir()
    existing = out / "spec1.db"
    existing.write_bytes(b"live store")

    result = _run(NEW, "--repo", str(repo), "--ref", "data", "--out-dir", str(out), cwd=tmp_path)

    assert result.returncode != 0
    assert "refusing" in (result.stdout + result.stderr).lower()
    assert existing.read_bytes() == b"live store"
    assert sorted(p.name for p in out.iterdir()) == ["spec1.db"]


def test_refuses_to_restore_onto_the_live_store_paths(tmp_path: Path) -> None:
    """Pointing --out-dir at the repo root, where the live stores live, is refused."""
    repo = _data_repo(tmp_path)
    live = repo / "spec1_intelligence.jsonl"
    live.write_text('{"record_id": "live"}\n', encoding="utf-8")
    before = _digest(live)

    result = _run(NEW, "--repo", str(repo), "--ref", "data", "--out-dir", str(repo), cwd=tmp_path)

    assert result.returncode != 0
    assert _digest(live) == before
    assert not (repo / "spec1.db").exists()


def test_a_missing_ref_fails_and_writes_nothing(tmp_path: Path) -> None:
    repo = _data_repo(tmp_path)
    out = tmp_path / "restored"

    result = _run(NEW, "--repo", str(repo), "--ref", "no-such-branch", "--out-dir", str(out), cwd=tmp_path)

    assert result.returncode != 0
    assert not out.exists() or not any(out.iterdir())
