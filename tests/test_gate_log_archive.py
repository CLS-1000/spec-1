"""F-07: the gate decision log reaches the data branch, gzipped and split by month.

The workflow restores the monthly archives into the workspace log before the
cycle, archives the log again after it, and fails when the lines added differ
from the run's gate_decisions_logged count. These tests run that logic on
throwaway files; they never touch the real workflow or data branch.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "gate_log_archive.py"
WORKFLOW = ROOT / ".github" / "workflows" / "run-cycle.yml"


def _module():
    spec = importlib.util.spec_from_file_location("gate_log_archive", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _decision(n: int, month: str) -> dict:
    return {"signal_id": f"sig-{n}", "decision": "rejected", "logged_at": f"{month}-15T12:00:00+00:00"}


def _write_log(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


def test_archive_splits_by_month_and_restore_rebuilds_the_log(tmp_path: Path) -> None:
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "data" / "gate_decisions"
    records = [_decision(1, "2026-11"), _decision(2, "2026-11"), _decision(3, "2026-12")]
    _write_log(log, records)

    assert archive.archive(log, out) == 3
    assert sorted(p.name for p in out.iterdir()) == ["2026-11.jsonl.gz", "2026-12.jsonl.gz"]
    with gzip.open(out / "2026-11.jsonl.gz", "rt", encoding="utf-8") as handle:
        assert [json.loads(line)["signal_id"] for line in handle] == ["sig-1", "sig-2"]

    restored = tmp_path / "restored.jsonl"
    assert archive.restore(out, restored) == 3
    assert restored.read_text(encoding="utf-8") == log.read_text(encoding="utf-8")


def test_unchanged_months_are_byte_identical_after_another_run(tmp_path: Path) -> None:
    """Deterministic gzip, so a run only changes the months it wrote to."""
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    _write_log(log, [_decision(1, "2026-11"), _decision(2, "2026-12")])
    archive.archive(log, out)
    november = (out / "2026-11.jsonl.gz").read_bytes()

    archive.restore(out, log)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_decision(3, "2026-12")) + "\n")
    archive.archive(log, out)

    assert (out / "2026-11.jsonl.gz").read_bytes() == november
    assert archive.count(out) == 3


def test_a_record_without_a_month_goes_to_undated(tmp_path: Path) -> None:
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    log.write_text('{"signal_id": "x"}\nnot json\n', encoding="utf-8")
    archive.archive(log, out)
    assert [p.name for p in out.iterdir()] == ["undated.jsonl.gz"]
    assert archive.count(out) == 2


def test_restore_with_no_archive_starts_an_empty_log(tmp_path: Path) -> None:
    archive = _module()
    out = tmp_path / "gate.jsonl"
    assert archive.restore(tmp_path / "missing", out) == 0
    assert out.read_text(encoding="utf-8") == ""


@pytest.mark.parametrize(
    ("logged", "added", "ok"),
    [(2, 2, True), (0, 0, True), (3, 2, False), (1, 2, False)],
)
def test_verify_compares_lines_added_with_gate_decisions_logged(
    tmp_path: Path, logged: int, added: int, ok: bool
) -> None:
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    _write_log(log, [_decision(n, "2026-12") for n in range(5)])
    archive.archive(log, out)
    before = archive.restore(out, log)
    with log.open("a", encoding="utf-8") as handle:
        for n in range(added):
            handle.write(json.dumps(_decision(100 + n, "2026-12")) + "\n")
    archive.archive(log, out)
    cycle_log = tmp_path / "cycle.log"
    cycle_log.write_text(f"Run Summary:\n  gate_decisions_logged: {logged}\n", encoding="utf-8")

    result = _run("verify", str(out), "--before", str(before), "--cycle-log", str(cycle_log))

    assert (result.returncode == 0) is ok, result.stdout + result.stderr
    if not ok:
        assert "mismatch" in result.stdout + result.stderr


def test_verify_fails_when_the_cycle_log_has_no_count(tmp_path: Path) -> None:
    cycle_log = tmp_path / "cycle.log"
    cycle_log.write_text("Run Summary:\n", encoding="utf-8")
    result = _run("verify", str(tmp_path / "none"), "--before", "0", "--cycle-log", str(cycle_log))
    assert result.returncode != 0


def test_the_workflow_restores_archives_and_verifies_the_gate_log() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    restore_at = text.index("gate_log_archive.py restore")
    cycle_at = text.index("python -m spec1_core.app.cycle")
    archive_at = text.index("gate_log_archive.py archive")
    commit_at = text.index('git commit -q -m "data: cycle')
    verify_at = text.index("gate_log_archive.py verify")
    assert restore_at < cycle_at < archive_at < commit_at < verify_at
    assert "_data/gate_decisions" in text[restore_at:cycle_at]
    assert "_data/gate_decisions" in text[archive_at:commit_at]
