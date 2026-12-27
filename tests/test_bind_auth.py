# @domain:   spec-1
# @module:   test_bind_auth
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""CLS-1000 audit F-04 / F-05: the API must not listen off-loopback without a key.

- ``check_bind_auth`` refuses a non-loopback host when ``SPEC1_API_KEY`` is blank.
- Both entry points (``python -m spec1_api.main`` and ``python -m spec1_core.main``)
  exit non-zero with a clear message instead of serving.
- Only one FastAPI app remains: the legacy ``spec1_core.api`` package is gone and
  its unique routes are served (and key-protected) by ``spec1_api``.
- Every non-public route on ``spec1_api`` returns 403 without the key.
"""

from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Route as StarletteRoute

SRC = Path(__file__).resolve().parents[1] / "src"
KEY = "test-bind-auth-key"


# ── check_bind_auth ────────────────────────────────────────────────────────────

class TestCheckBindAuth:
    @pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "10.0.0.5", "example.org", ""])
    def test_non_loopback_without_key_refused(self, host, monkeypatch):
        from spec1_api.auth import BindAuthError, check_bind_auth
        monkeypatch.delenv("SPEC1_API_KEY", raising=False)
        with pytest.raises(BindAuthError, match="SPEC1_API_KEY"):
            check_bind_auth(host)

    def test_blank_key_counts_as_unset(self, monkeypatch):
        from spec1_api.auth import BindAuthError, check_bind_auth
        monkeypatch.setenv("SPEC1_API_KEY", "   ")
        with pytest.raises(BindAuthError):
            check_bind_auth("0.0.0.0")

    @pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "localhost", "LOCALHOST", "::1", "[::1]"])
    def test_loopback_without_key_allowed_with_warning(self, host, monkeypatch, caplog):
        from spec1_api.auth import check_bind_auth
        monkeypatch.delenv("SPEC1_API_KEY", raising=False)
        with caplog.at_level("WARNING", logger="spec1_api.auth"):
            check_bind_auth(host)
        assert "auth is off" in caplog.text

    def test_non_loopback_with_key_allowed(self, monkeypatch):
        from spec1_api.auth import check_bind_auth
        monkeypatch.setenv("SPEC1_API_KEY", KEY)
        check_bind_auth("0.0.0.0")


# ── Entry points ───────────────────────────────────────────────────────────────

# Run the entry module with uvicorn.run replaced, so a missing guard prints
# SERVED instead of opening a real socket.
_RUNNER = (
    "import sys, runpy, uvicorn\n"
    "uvicorn.run = lambda *a, **k: print('SERVED', k.get('host'), a[0] if a else k.get('app'))\n"
    "runpy.run_module(sys.argv[1], run_name='__main__', alter_sys=True)\n"
)


def _run_entry(module: str, tmp_path: Path, **env_overrides: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPEC1_")}
    env["PYTHONPATH"] = str(SRC)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Empty-but-set so spec1_core.main's load_dotenv() cannot refill it from a .env.
    env["SPEC1_API_KEY"] = ""
    env["SPEC1_HOME"] = str(tmp_path)
    env["SPEC1_DB_PATH"] = str(tmp_path / "spec1.db")
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", _RUNNER, module],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )


@pytest.mark.parametrize("module", ["spec1_api.main", "spec1_core.main"])
class TestEntryPoints:
    def test_all_interfaces_without_key_exits_nonzero(self, module, tmp_path):
        r = _run_entry(module, tmp_path, SPEC1_API_HOST="0.0.0.0")
        assert r.returncode != 0, r.stdout + r.stderr
        assert "SERVED" not in r.stdout
        assert "SPEC1_API_KEY" in r.stderr
        assert "0.0.0.0" in r.stderr

    def test_all_interfaces_with_key_serves_spec1_api(self, module, tmp_path):
        r = _run_entry(module, tmp_path, SPEC1_API_HOST="0.0.0.0", SPEC1_API_KEY=KEY)
        assert r.returncode == 0, r.stderr
        assert "SERVED 0.0.0.0 spec1_api.main:app" in r.stdout

    def test_default_host_is_loopback(self, module, tmp_path):
        r = _run_entry(module, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "SERVED 127.0.0.1 spec1_api.main:app" in r.stdout


def test_lifespan_refuses_non_loopback_host_without_key(monkeypatch):
    """`uvicorn spec1_api.main:app` with SPEC1_API_HOST=0.0.0.0 (the Docker env) fails startup."""
    from spec1_api.auth import BindAuthError
    monkeypatch.setenv("SPEC1_API_HOST", "0.0.0.0")
    monkeypatch.delenv("SPEC1_API_KEY", raising=False)
    with patch("spec1_api.main.start_scheduler") as start:
        from spec1_api.main import create_app
        with pytest.raises(BindAuthError):
            with TestClient(create_app()):
                pass
    start.assert_not_called()


# ── One app ────────────────────────────────────────────────────────────────────

def test_legacy_spec1_core_api_package_is_gone():
    # A stale __pycache__/ left in an old checkout is harmless; source files are not.
    assert not list((SRC / "spec1_core" / "api").glob("*.py"))
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("spec1_core.api.app")


def test_only_one_fastapi_app_outside_cls_congress():
    """spec1_api is the only FastAPI() app in the spec-1 pipeline packages.

    cls_congress.api builds its own app for the separate Congress Brief product, so
    it is excluded here; it carries the same bind check and key middleware
    (tests/test_congress_api_auth.py).
    """
    hits = []
    for path in SRC.rglob("*.py"):
        if "cls_congress" in path.parts:
            continue
        if re.search(r"\bFastAPI\(", path.read_text(encoding="utf-8")):
            hits.append(path.relative_to(SRC).as_posix())
    assert hits == ["spec1_api/main.py"]



def test_cls_congress_api_has_no_serve_entry_point():
    """cls_congress.api only builds an app (create_app); it never binds a port itself."""
    for path in (SRC / "cls_congress" / "api").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "__main__" not in text, path.name
        assert "uvicorn.run" not in text, path.name

# ── Every non-public route is closed without the key ──────────────────────────

# Routes that were unique to the legacy spec1_core.api app and now live in spec1_api.
MOVED_ROUTES = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/signals/latest"),
    ("GET", "/api/v1/intelligence/latest"),
    ("GET", "/api/v1/brief/prompts/latest"),
    # The legacy /brief/latest|index|{date} served the daily markdown brief; in
    # spec1_api those paths serve the world brief store, so they moved here.
    ("GET", "/api/v1/brief/daily/latest"),
    ("GET", "/api/v1/brief/daily/index"),
    ("GET", "/api/v1/brief/daily/{date}"),
    ("POST", "/api/v1/kill"),
    ("DELETE", "/api/v1/kill"),
}


@pytest.fixture
def keyed_app(monkeypatch):
    monkeypatch.setenv("SPEC1_API_KEY", KEY)
    monkeypatch.setenv("SPEC1_ENVIRONMENT", "production")
    # Mount the conditional political-web routers too, so the walk covers them.
    monkeypatch.setenv("SPEC1_POLITICAL_WEB", "true")
    monkeypatch.delenv("SPEC1_API_HOST", raising=False)
    with patch("spec1_api.main.start_scheduler"), \
         patch("spec1_api.main.stop_scheduler"), \
         patch("spec1_api.main.maybe_run_on_start"):
        from spec1_api.main import create_app
        app = create_app()
        with TestClient(app, raise_server_exceptions=False) as client:
            yield app, client


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _all_routes(app) -> set[tuple[str, str]]:
    """Every (METHOD, path) the app serves.

    The OpenAPI schema lists every router route (no router sets
    include_in_schema=False); the app's own top-level routes add the
    UI pages that are hidden from the schema.
    """
    found = {
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        for method in ops
        if method in _HTTP_METHODS
    }
    for route in app.routes:
        if isinstance(route, (APIRoute, StarletteRoute)):
            for method in (route.methods or set()) - {"HEAD", "OPTIONS"}:
                found.add((method, route.path))
    return found


def _walk(app) -> list[tuple[str, str]]:
    """Every route that must refuse a request without the key."""
    from spec1_api.auth import _PUBLIC_PATHS
    return sorted((m, p) for m, p in _all_routes(app) if p not in _PUBLIC_PATHS)


def test_moved_legacy_routes_are_served_by_spec1_api(keyed_app):
    app, _ = keyed_app
    assert MOVED_ROUTES <= _all_routes(app)


def test_api_v1_health_is_public(keyed_app):
    _, client = keyed_app
    assert client.get("/api/v1/health").status_code == 200


def test_every_non_public_route_403_without_key(keyed_app):
    app, client = keyed_app
    routes = list(_walk(app))
    assert len(routes) > 50  # sanity: the walk saw the whole API
    with patch("spec1_api.scheduler.KILL_FILE") as kill:
        failures = []
        for method, path in routes:
            for headers in ({}, {"X-API-Key": "wrong-" + KEY}):
                r = client.request(method, _concrete(path), headers=headers)
                if r.status_code != 403:
                    failures.append((method, path, headers, r.status_code))
    assert failures == []
    kill.touch.assert_not_called()
    kill.unlink.assert_not_called()


def test_static_ui_mount_403_without_key(keyed_app):
    _, client = keyed_app
    assert client.get("/legislative.html").status_code == 403
