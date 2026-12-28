from __future__ import annotations

import importlib.util
from datetime import datetime, timezone

from cls_congress.models import Provenance, Signal
from cls_congress.pipeline import Pipeline
from cls_congress.sources.base import AdapterResult, BaseAdapter
from cls_congress.watch.base import WatchModule, WatchResult


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _prov() -> Provenance:
    return Provenance(source_uri="https://example.com", source_name="test", fetched_at=_now())


class _EmptyAdapter(BaseAdapter):
    source_name = "empty"

    def fetch(self) -> AdapterResult:
        return AdapterResult(records=[], source_name=self.source_name)


class _SignalWatch(WatchModule):
    entity_id = "watch"
    entity_name = "watch"

    def collect(self) -> WatchResult:
        return WatchResult(
            entity_id=self.entity_id,
            entity_name=self.entity_name,
            signals=[
                Signal(
                    kind="watch_signal",
                    occurred_at=_now(),
                    detected_at=_now(),
                    entity_id="entity_1",
                    weight=6.0,
                    provenance=_prov(),
                )
            ],
        )


def test_zero_signals_no_issue():
    pipeline = Pipeline(adapters=[_EmptyAdapter()], watch_modules=[])
    result = pipeline.run_cycle()
    assert result.issue is None


def test_signals_can_generate_issue():
    pipeline = Pipeline(adapters=[_EmptyAdapter()], watch_modules=[_SignalWatch()])
    result = pipeline.run_cycle()
    assert result.issue is not None
    assert result.trigger is not None
    assert result.trigger.should_publish


def test_no_brief_when_no_source_has_anything():
    """The served pipeline's own watchers must not add up to a brief by themselves."""
    # A fresh copy: other tests swap the shared router's pipeline for a fake.
    spec = importlib.util.find_spec("cls_congress.api.router")
    router = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(router)
    pipeline = Pipeline(adapters=[_EmptyAdapter()], watch_modules=router._pipeline._watch_modules)
    results = [pipeline.run_cycle() for _ in range(3)]
    assert [r.signals for r in results] == [[], [], []]
    assert [r.issue for r in results] == [None, None, None]
