"""cls_congress.api's standalone app: same startup check and key middleware as spec1_api.

`uvicorn cls_congress.api.main:app` serves POST /api/v1/congress_brief/cycle,
which runs a pipeline cycle, so it must not start open off loopback and must
refuse every route without the key once one is set.
"""

from __future__ import annotations

import importlib
import re

import pytest
from fastapi.testclient import TestClient

from spec1_api.auth import ApiKeyMiddleware, BindAuthError

KEY = "congress-test-key"


def _fresh_app():
    from cls_congress.api.main import create_app
    return create_app()


def test_congress_app_has_the_key_middleware():
    app = _fresh_app()
    assert any(m.cls is ApiKeyMiddleware for m in app.user_middleware)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.20", "congress.example"])
def test_congress_app_refuses_non_loopback_host_without_key(monkeypatch, host):
    monkeypatch.setenv("SPEC1_API_HOST", host)
    monkeypatch.delenv("SPEC1_API_KEY", raising=False)
    with pytest.raises(BindAuthError):
        with TestClient(_fresh_app()):
            pass


def test_congress_app_starts_on_loopback_without_key(monkeypatch):
    monkeypatch.setenv("SPEC1_API_HOST", "127.0.0.1")
    monkeypatch.delenv("SPEC1_API_KEY", raising=False)
    with TestClient(_fresh_app()):
        pass


def test_congress_app_starts_off_loopback_with_key(monkeypatch):
    monkeypatch.setenv("SPEC1_API_HOST", "0.0.0.0")
    monkeypatch.setenv("SPEC1_API_KEY", KEY)
    with TestClient(_fresh_app()):
        pass


def test_every_congress_route_403_without_the_key(monkeypatch):
    congress_router = importlib.import_module("cls_congress.api.router")

    class _Explodes:
        def run_cycle(self):  # pragma: no cover - must never be reached
            raise AssertionError("cycle ran without a key")

    monkeypatch.setattr(congress_router, "_pipeline", _Explodes())
    monkeypatch.setenv("SPEC1_API_KEY", KEY)
    monkeypatch.delenv("SPEC1_API_HOST", raising=False)
    app = _fresh_app()
    # FastAPI wraps included routers, so walk the OpenAPI paths (every router route).
    routes = sorted(
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        for method in ops
        if method in {"get", "post", "put", "patch", "delete"}
    )
    assert ("POST", "/api/v1/congress_brief/cycle") in routes
    failures = []
    with TestClient(app, raise_server_exceptions=False) as client:
        for method, path in routes:
            concrete = re.sub(r"\{[^}]+\}", "x", path)
            for headers in ({}, {"X-API-Key": "wrong-" + KEY}):
                response = client.request(method, concrete, headers=headers)
                if response.status_code != 403:
                    failures.append((method, path, headers, response.status_code))
    assert failures == []
