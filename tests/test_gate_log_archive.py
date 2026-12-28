"""F-07: the gate decision log reaches the data branch, gzipped and split by month.

The workflow restores the monthly archives into the workspace log before the
cycle, archives the log again after it, and fails when the lines added differ
from the run's gate_decisions_logged count. The data branch is public, so the
archive must hold no links. These tests run that logic on throwaway files; they
never touch the real workflow or data branch.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from spec1_core.schemas.models import Signal
from spec1_core.signal.gate_log import build_decision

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
    """Write records the way GateDecisionLog.append does (sorted keys)."""
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records), encoding="utf-8")


def _full_decision(n: int, month: str, decision: str) -> dict:
    """A record with every field build_decision writes, link included."""
    signal = Signal(
        signal_id=f"sig-{n}", source="nk_news", source_type="rss", text="t",
        url=f"https://example.com/story-{n}", author="", published_at=datetime.now(timezone.utc),
        velocity=0.0, engagement=0.0, run_id="run-1", environment="test", metadata={},
    )
    passed = decision == "passed"
    evaluation = {
        "passed": passed,
        "failed_gates": [] if passed else ["volume"],
        "gates": {"volume": {"value": 0.1, "threshold": 0.3, "passed": passed}},
    }
    record = build_decision(signal, evaluation, "run-1", opportunity_id="opp-1" if passed else None)
    return {**record, "logged_at": f"{month}-15T12:00:00+00:00"}


def _archived_lines(out: Path) -> list[str]:
    lines: list[str] = []
    for path in sorted(out.glob("*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            lines.extend(handle)
    return lines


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


def test_archived_lines_hold_only_the_public_fields_and_no_link(tmp_path: Path) -> None:
    """Passed and blocked alike: the data branch is public, the links are not."""
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    records = [_full_decision(1, "2026-11", "passed"), _full_decision(2, "2026-12", "blocked")]
    assert all(r["url"].startswith("https://") for r in records)
    records[1]["added_later"] = "https://example.com/private"
    _write_log(log, records)
    before = log.read_bytes()

    assert archive.archive(log, out) == 2

    lines = _archived_lines(out)
    assert not any("http" in line for line in lines)
    public = {
        "run_id", "signal_id", "source", "decision", "failed_gates", "gates",
        "opportunity_id", "logged_at",
    }
    for line, record in zip(lines, records, strict=True):
        assert json.loads(line) == {key: record[key] for key in public}
    assert log.read_bytes() == before, "the log inside the run keeps its links"


@pytest.mark.parametrize(
    "bad",
    [
        b'{"signal_id": "x", "url": "https://example.com/secret"',
        b'"https://example.com/secret"',
        b'["https://example.com/secret"]',
        b'\xff\xfe https://example.com/secret',
    ],
    ids=["cut-off", "bare-string", "list", "bad-utf8"],
)
def test_an_unreadable_line_is_counted_but_its_text_never_leaks(tmp_path: Path, bad: bytes) -> None:
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    good = json.dumps(_full_decision(1, "2026-12", "blocked")).encode()
    log.write_bytes(good + b"\n" + bad + b"\n")

    assert archive.archive(log, out) == 2

    assert archive.count(out) == 2
    assert not any("http" in line or "secret" in line for line in _archived_lines(out))
    with gzip.open(out / "undated.jsonl.gz", "rt", encoding="utf-8") as handle:
        assert handle.read() == '{"unreadable": true}\n'


def test_verify_passes_with_links_dropped_and_an_unreadable_line(tmp_path: Path) -> None:
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    _write_log(log, [_full_decision(1, "2026-11", "passed")])
    archive.archive(log, out)
    before = archive.restore(out, log)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_full_decision(2, "2026-12", "blocked")) + "\n")
        handle.write('{"url": "https://example.com/cut\n')
    assert archive.archive(log, out) == 3
    cycle_log = tmp_path / "cycle.log"
    cycle_log.write_text("Run Summary:\n  gate_decisions_logged: 2\n", encoding="utf-8")

    result = _run("verify", str(out), "--before", str(before), "--cycle-log", str(cycle_log))

    assert result.returncode == 0, result.stdout + result.stderr


def test_restore_then_archive_gives_byte_identical_files(tmp_path: Path) -> None:
    """Including undated.jsonl.gz: the unreadable marker survives the round trip."""
    archive = _module()
    log, out = tmp_path / "gate.jsonl", tmp_path / "gate_decisions"
    records = [_full_decision(1, "2026-11", "passed"), _full_decision(2, "2026-12", "blocked")]
    # Keys deliberately unsorted: the archive sorts them itself.
    log.write_text(
        "".join(json.dumps(r) + "\n" for r in records) + '{"signal_id": "undated"}\nnot json\n',
        encoding="utf-8",
    )
    archive.archive(log, out)
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    assert set(first) == {"2026-11.jsonl.gz", "2026-12.jsonl.gz", "undated.jsonl.gz"}

    restored, again = tmp_path / "restored.jsonl", tmp_path / "again"
    assert archive.restore(out, restored) == 4
    assert archive.archive(restored, again) == 4

    assert {p.name: p.read_bytes() for p in again.iterdir()} == first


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
