"""A failed congress source returns no records and says it failed. It never fills in."""

from __future__ import annotations

import importlib

import pytest
import requests

from cls_congress.models import EdgeType
from cls_congress.pipeline import Pipeline
from cls_congress.sources import FecAdapter, LdaAdapter, SenateSeiAdapter

MODULES = {
    FecAdapter: "cls_congress.sources.fec",
    LdaAdapter: "cls_congress.sources.lda",
    SenateSeiAdapter: "cls_congress.sources.senate_sei",
}


class _Response:
    def __init__(self, payload: object = None, status: int = 200) -> None:
        self._payload = payload
        self._status = status

    def raise_for_status(self) -> None:
        if self._status >= 400:
            raise requests.HTTPError(f"{self._status} refused")

    def json(self) -> object:
        if self._payload is None:
            raise ValueError("not JSON")
        return self._payload


def _timeout() -> _Response:
    raise requests.ConnectionError("no route")


FAILURES = {
    "refused": lambda: _Response(status=403),
    "unreachable": _timeout,
    "not_json": lambda: _Response(),
}


@pytest.fixture(autouse=True)
def _no_fara(monkeypatch):
    monkeypatch.setattr("cls_congress.sources.lda.fara.collect", lambda **_: [])


def _answer(monkeypatch, adapter: type, respond) -> None:
    module = importlib.import_module(MODULES[adapter])
    monkeypatch.setattr(module.requests, "get", lambda *a, **k: respond())


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("adapter", MODULES)
def test_failed_source_returns_nothing_and_reports_it(monkeypatch, adapter, failure):
    _answer(monkeypatch, adapter, FAILURES[failure])
    result = adapter().fetch()
    assert result.records == []
    assert len(result.errors) == 1
    assert not result.ok()


def test_real_fec_rows_still_become_records(monkeypatch):
    row = {
        "recipient_name": "Test Member", "recipient_state": "OR", "recipient_chamber": "S",
        "contributor_name": "Test Committee", "contribution_receipt_amount": 100,
        "contribution_receipt_date": "2026-01-02",
    }
    _answer(monkeypatch, FecAdapter, lambda: _Response({"results": [row]}))
    result = FecAdapter().fetch()
    assert result.ok()
    assert [(r.edge_type, r.amount) for r in result.records] == [(EdgeType.DONATION, 100.0)]


def test_cycle_route_names_failed_sources_without_error_text(monkeypatch):
    router = importlib.import_module("cls_congress.api.router")
    _answer(monkeypatch, FecAdapter, FAILURES["refused"])
    monkeypatch.setattr(router, "_pipeline", Pipeline(adapters=[FecAdapter()]))
    monkeypatch.setattr(router, "_last_result", router._last_result)
    body = router.run_cycle()
    assert body["affiliations"] == 0
    assert body["failed_sources"] == ["fec"]
