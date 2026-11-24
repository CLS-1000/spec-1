"""backfill_jsonl_to_db --missing-only: fills gaps, never touches existing rows."""

from __future__ import annotations

import json
import sqlite3

from spec1_core.tools.backfill_jsonl_to_db import backfill, main, verify_parity


def _write_jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def _record(rid, **extra):
    rec = {
        "record_id": rid,
        "run_id": "run-test",
        "signal_id": f"sig-{rid}",
        "signal_source": "test_feed",
        "classification": "Monitor",
        "confidence": 0.5,
    }
    rec.update(extra)
    return rec


def test_missing_only_inserts_gap_and_leaves_existing_rows(tmp_path):
    db_path = tmp_path / "spec1.db"
    jsonl = tmp_path / "spec1_intelligence.jsonl"

    # The cycle already wrote rec-1 with a stamped tier.
    _write_jsonl(jsonl, [_record("rec-1", analysis_tier="rule_based")])
    backfill(jsonl, db_path, "intelligence_records")

    # The JSONL holds an older copy of rec-1 (no tier, other classification)
    # plus two records that never reached SQLite.
    _write_jsonl(
        jsonl,
        [
            _record("rec-1", analysis_tier=None, classification="Archive"),
            _record("rec-2"),
            _record("rec-3"),
        ],
    )
    result = backfill(jsonl, db_path, "intelligence_records", missing_only=True)

    assert result["inserted"] == 2
    assert result["skipped"] == 1
    assert result["errors"] == 0
    assert result["db_count_after"] == 3

    conn = sqlite3.connect(db_path)
    tier, classification = conn.execute(
        "SELECT analysis_tier, classification FROM intelligence_records WHERE record_id = ?",
        ("rec-1",),
    ).fetchone()
    conn.close()
    assert tier == "rule_based"
    assert classification == "Monitor"

    assert verify_parity(jsonl, db_path, "intelligence_records")["in_sync"] is True


def test_missing_only_is_idempotent(tmp_path):
    db_path = tmp_path / "spec1.db"
    jsonl = tmp_path / "spec1_intelligence.jsonl"
    _write_jsonl(jsonl, [_record("rec-1"), _record("rec-2")])

    first = backfill(jsonl, db_path, "intelligence_records", missing_only=True)
    second = backfill(jsonl, db_path, "intelligence_records", missing_only=True)

    assert first["inserted"] == 2
    assert second["inserted"] == 0
    assert second["skipped"] == 2
    assert second["db_count_after"] == 2


def test_cli_missing_only_flag(tmp_path, capsys):
    db_path = tmp_path / "spec1.db"
    jsonl = tmp_path / "spec1_intelligence.jsonl"
    _write_jsonl(jsonl, [_record("rec-1")])

    rc = main(
        [
            "--jsonl", str(jsonl),
            "--table", "intelligence_records",
            "--db", str(db_path),
            "--missing-only",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "inserted=1" in out
    assert "skipped=0" in out
