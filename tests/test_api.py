# @domain:   machine
# @module:   test_api
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Tests for the routes moved from the removed legacy ``spec1_core.api`` app.

CLS-1000 audit F-04/F-05 removed ``spec1_core.api`` (a second FastAPI app with
no API-key check). Its unique routes now live in ``spec1_api``:

- ``GET /api/v1/health``                — public alias of ``/health``
- ``GET /api/v1/signals/latest``        — routers/signals.py
- ``GET /api/v1/intelligence/latest``   — routers/engine.py
- ``GET /api/v1/brief/prompts/latest``  — routers/brief.py
- ``POST|DELETE /api/v1/kill``          — routers/engine.py
- the daily markdown brief, from ``/brief/latest|index|{date}`` to
  ``/api/v1/brief/daily/latest|index|{date}`` — routers/brief.py
  (tested in test_briefing.py)

The legacy app's duplicates of canonical behaviour (``/cycle/run``,
``/cycle/status`` and its own scheduler) went with it; the canonical versions
are covered by test_spec1_api_cycle_router.py, test_spec1_api_scheduler.py and
test_metrics.py.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from spec1_api.dependencies import get_intel_store


class _ListStore:
    def __init__(self, records: list[dict]):
        self._records = records

    def read_all(self):
        # JsonlStore.read_all is a generator; mirror that so slicing bugs show.
        yield from self._records


@pytest.fixture
def client(monkeypatch):
    """Canonical app with no key (loopback / open mode) and no scheduler."""
    monkeypatch.delenv("SPEC1_API_KEY", raising=False)
    monkeypatch.delenv("SPEC1_API_HOST", raising=False)
    with patch("spec1_api.main.start_scheduler"), \
         patch("spec1_api.main.stop_scheduler"), \
         patch("spec1_api.main.maybe_run_on_start"):
        from spec1_api.main import create_app
        app = create_app()
        with TestClient(app) as c:
            c.app_under_test = app
            yield c


@pytest.fixture
def store(client):
    def _set(records: list[dict]) -> None:
        client.app_under_test.dependency_overrides[get_intel_store] = lambda: _ListStore(records)
    yield _set
    client.app_under_test.dependency_overrides.clear()


@pytest.fixture
def kill_file(tmp_path, monkeypatch):
    import spec1_api.scheduler as sched
    path = tmp_path / ".cls_kill"
    monkeypatch.setattr(sched, "KILL_FILE", path)
    return path


# ─── GET /api/v1/health ───────────────────────────────────────────────────────

def test_v1_health_status_ok(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_v1_health_matches_root_health(client):
    assert client.get("/api/v1/health").json() == client.get("/health").json()


def test_v1_health_public_when_key_set(monkeypatch):
    monkeypatch.setenv("SPEC1_API_KEY", "k")
    with patch("spec1_api.main.start_scheduler"), patch("spec1_api.main.maybe_run_on_start"):
        from spec1_api.main import create_app
        with TestClient(create_app()) as c:
            assert c.get("/api/v1/health").status_code == 200
            assert c.get("/api/v1/kill").status_code == 403


# ─── POST / DELETE /api/v1/kill ──────────────────────────────────────────────

def test_kill_engage_creates_file(client, kill_file):
    assert not kill_file.exists()
    r = client.post("/api/v1/kill")
    assert r.status_code == 200
    assert r.json()["status"] == "kill_switch_engaged"
    assert "timestamp" in r.json()
    assert kill_file.exists()


def test_kill_clear_removes_file(client, kill_file):
    kill_file.touch()
    r = client.delete("/api/v1/kill")
    assert r.status_code == 200
    assert r.json()["status"] == "kill_switch_cleared"
    assert not kill_file.exists()


def test_kill_clear_when_no_file(client, kill_file):
    r = client.delete("/api/v1/kill")
    assert r.status_code == 200
    assert r.json()["status"] == "kill_switch_cleared"


def test_kill_engage_then_clear(client, kill_file):
    client.post("/api/v1/kill")
    assert kill_file.exists()
    client.delete("/api/v1/kill")
    assert not kill_file.exists()


def test_kill_file_stops_canonical_scheduled_cycle(client, kill_file):
    """The moved kill switch now halts *this* app's scheduler job."""
    import spec1_api.scheduler as sched
    client.post("/api/v1/kill")
    with patch("spec1_core.app.cycle.run_cycle") as run:
        sched._run_cycle_job()
    run.assert_not_called()


# ─── GET /api/v1/signals/latest ──────────────────────────────────────────────

def test_signals_latest_empty_store(client, store):
    store([])
    r = client.get("/api/v1/signals/latest")
    assert r.status_code == 200
    assert r.json() == []


def test_signals_latest_default_limit(client, store):
    store([{"signal_id": f"sig-{i:03d}"} for i in range(30)])
    r = client.get("/api/v1/signals/latest")
    assert [x["signal_id"] for x in r.json()] == [f"sig-{i:03d}" for i in range(10, 30)]


def test_signals_latest_custom_and_max_limit(client, store):
    store([{"signal_id": f"sig-{i:03d}"} for i in range(200)])
    assert len(client.get("/api/v1/signals/latest?limit=5").json()) == 5
    assert len(client.get("/api/v1/signals/latest?limit=100").json()) == 100


def test_signals_latest_limit_above_max_rejected(client):
    assert client.get("/api/v1/signals/latest?limit=101").status_code == 422


def test_signals_latest_only_records_with_signal_id(client, store):
    store([
        {"signal_id": "sig-001", "data": "a"},
        {"record_id": "rec-001", "no_signal": True},
        {"signal_id": "sig-002", "data": "b"},
    ])
    result = client.get("/api/v1/signals/latest").json()
    assert [r["signal_id"] for r in result] == ["sig-001", "sig-002"]


# ─── GET /api/v1/intelligence/latest ─────────────────────────────────────────

def test_intelligence_latest_empty_store(client, store):
    store([])
    r = client.get("/api/v1/intelligence/latest")
    assert r.status_code == 200
    assert r.json() == []


def test_intelligence_latest_default_and_custom_limit(client, store):
    store([{"record_id": f"rec-{i:03d}"} for i in range(30)])
    assert len(client.get("/api/v1/intelligence/latest").json()) == 20
    r = client.get("/api/v1/intelligence/latest?limit=10").json()
    assert [x["record_id"] for x in r] == [f"rec-{i:03d}" for i in range(20, 30)]


def test_intelligence_latest_limit_above_max_rejected(client):
    assert client.get("/api/v1/intelligence/latest?limit=101").status_code == 422


def test_intelligence_latest_reads_real_jsonl_store(client, tmp_path):
    """Against a real JsonlStore (read_all is a generator), not a mocked list."""
    from spec1_core.intelligence.store import JsonlStore
    path = tmp_path / "intel.jsonl"
    path.write_text("".join(json.dumps({"record_id": f"r{i}"}) + "\n" for i in range(3)), encoding="utf-8")
    client.app_under_test.dependency_overrides[get_intel_store] = lambda: JsonlStore(path)
    r = client.get("/api/v1/intelligence/latest?limit=2")
    assert r.status_code == 200
    assert [x["record_id"] for x in r.json()] == ["r1", "r2"]
    client.app_under_test.dependency_overrides.clear()


# ─── GET /api/v1/brief/prompts/latest ────────────────────────────────────────

@pytest.fixture
def briefs_dir(tmp_path, monkeypatch):
    import spec1_core.briefing.writer as writer
    d = tmp_path / "briefs"
    d.mkdir()
    monkeypatch.setattr(writer, "BRIEFS_DIR", d)
    return d


def test_brief_prompts_latest_404_when_missing(client, briefs_dir):
    assert client.get("/api/v1/brief/prompts/latest").status_code == 404


def test_brief_prompts_latest_returns_prompts(client, briefs_dir):
    (briefs_dir / "spec1_prompts_latest.md").write_text(
        "# Prompts\n**CLAUDE PROMPT:** one\n**CLAUDE PROMPT:** two\n", encoding="utf-8")
    (briefs_dir / "brief_index.jsonl").write_text(
        "NOT JSON\n" + json.dumps({"date": "2026-12-01"}) + "\n" + json.dumps({"date": "2026-12-02"}) + "\n",
        encoding="utf-8")
    r = client.get("/api/v1/brief/prompts/latest")
    assert r.status_code == 200
    body = r.json()
    assert body["lead_count"] == 2
    assert body["date"] == "2026-12-02"
    assert body["prompts"].startswith("# Prompts")


def test_brief_prompts_latest_not_shadowed_by_brief_date(client, briefs_dir):
    """/brief/{date} must not swallow /brief/prompts/latest."""
    r = client.get("/api/v1/brief/prompts/latest")
    assert r.json() == {"detail": "No prompts file generated yet."}


def test_daily_brief_by_date_rejects_bad_date(client, briefs_dir):
    assert client.get("/api/v1/brief/daily/not-a-date").status_code == 400


def test_daily_brief_index_skips_invalid_json_lines(client, briefs_dir):
    (briefs_dir / "brief_index.jsonl").write_text(
        "NOT VALID JSON\n" + json.dumps({"run_id": "run-ok"}) + "\n", encoding="utf-8")
    assert client.get("/api/v1/brief/daily/index").json() == [{"run_id": "run-ok"}]


# ─── GET /api/v1/cycle/status (canonical; replaces the legacy status tests) ───

def test_cycle_status_before_any_run(client, monkeypatch):
    import spec1_api.routers.cycle as cycle_router
    monkeypatch.setattr(cycle_router, "_last_run", {})
    assert client.get("/api/v1/cycle/status").json() == {
        "status": "no_run", "message": "No cycle has been run yet"}


def test_cycle_status_reflects_last_run(client, monkeypatch):
    import spec1_api.routers.cycle as cycle_router
    monkeypatch.setattr(cycle_router, "_last_run", {"run_id": "run-testxyz", "records_stored": 10})
    data = client.get("/api/v1/cycle/status").json()
    assert data == {"status": "completed", "run_id": "run-testxyz", "records_stored": 10}
