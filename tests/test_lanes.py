# @domain:   spec-1
# @module:   test_lanes
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""spec1_lanes: stable IDs, no sample data, one lane or all, failures stay contained."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from spec1_core.congressional import collector
from spec1_core.congressional.collector import SAMPLE_TRADES, TradeCollection
from spec1_core.intelligence.store import resolve_store_path
from spec1_lanes import congress, news, runner, store
from spec1_lanes.cli import main
from spec1_lanes.record import LaneRecord, stable_key
from spec1_lanes.registry import LANES, Lane, LaneResult
from spec1_lanes.runner import lane_status, run_lanes

TRADE = {
    "politician": "Test Person", "ticker": "EXR", "amount": 32500, "amount_text": "15K–50K",
    "trade_type": "sell", "trade_date": "2025-09-25", "owner": "Spouse", "committee": "",
    "source": "capitol_trades", "source_url": "https://www.capitoltrades.com/trades/1",
}


def article(signal_id="a1", **kw):
    return {"signal_id": signal_id, "signal_source": "rand", "signal_url": "https://example.com/a",
            "signal_excerpt": "Northrop Grumman wins contract", "signal_published_at": "2026-12-20T10:00:00+00:00",
            "record_id": "rec-1", "classification": "INVESTIGATE", "confidence": 0.7,
            "analysis_tier": "rule_based", **kw}


def write_intel(*rows):
    path = resolve_store_path()
    with path.open("a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in rows)


@pytest.fixture(autouse=True)
def offline_history(monkeypatch):
    """The history lane reads the web; tests/test_lanes_history.py covers it offline."""
    monkeypatch.setitem(LANES, "history", Lane("history", "", lambda context: LaneResult()))


@pytest.fixture(autouse=True)
def offline_official_records(monkeypatch):
    """These lanes read government services; tests/test_lanes_official.py covers them offline."""
    for name in ("bills", "courts", "foreign_agents", "legislature", "lobbying", "threats", "quant"):
        monkeypatch.setitem(LANES, name, Lane(name, "", lambda context: LaneResult()))
    monkeypatch.setattr(congress, "house_trade_reports", lambda: [])


@pytest.fixture
def quiet_cycle(monkeypatch):
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return {"signals_harvested": 5, "errors": []}
    monkeypatch.setattr("spec1_core.app.cycle.run_cycle", fake)
    return calls


@pytest.fixture
def trades(monkeypatch):
    found = TradeCollection(trades=[dict(TRADE)], source="capitol_trades")
    monkeypatch.setattr(congress, "collect_trades", lambda: found)
    return found


# ── The record ───────────────────────────────────────────────────────────────

def test_envelope_is_exactly_exchange_v1():
    envelope = congress.to_record(TRADE).to_envelope()
    assert set(envelope) == {"schema_version", "producer", "record_type", "record_id", "created_at", "payload"}
    assert envelope["schema_version"] == "1" and envelope["producer"] == "spec-1"
    assert datetime.fromisoformat(envelope["created_at"]).tzinfo is not None
    json.dumps(envelope, allow_nan=False)


def test_ids_ignore_case_and_spacing_but_not_facts():
    assert stable_key("A  Person", "exr") == stable_key("a person", "EXR")
    other = congress.to_record({**TRADE, "amount": 8000})
    assert other.record_id != congress.to_record(TRADE).record_id


def test_a_record_must_say_what_it_is():
    with pytest.raises(ValueError):
        LaneRecord("news", "k", "article", "t", "s", "", None, data_status="probably")
    with pytest.raises(ValueError):
        LaneRecord("news", "", "article", "t", "s", "", None)


# ── Storage ──────────────────────────────────────────────────────────────────

def test_seeing_a_trade_again_does_not_store_it_again(trades):
    assert run_lanes(["congress"])[0]["new"] == 1
    again = run_lanes(["congress"])[0]
    assert (again["new"], again["known"]) == (0, 1)
    assert len((store.lanes_dir() / "congress.jsonl").read_text().splitlines()) == 1


def test_sample_trades_are_refused_even_if_a_source_returns_them(trades):
    trades.trades[:] = [dict(t) for t in SAMPLE_TRADES]
    run = run_lanes(["congress"])[0]
    assert (run["new"], run["sample_refused"]) == (0, 3)
    assert not (store.lanes_dir() / "congress.jsonl").exists()


def test_half_written_line_spoils_only_itself(trades):
    path = store.lanes_dir() / "congress.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"record_id": "congress:x", "pay')
    assert run_lanes(["congress"])[0]["new"] == 1
    assert len(store.latest_records("congress")) == 1


# ── News ─────────────────────────────────────────────────────────────────────

def test_news_folds_repeats_and_leaves_the_store_alone(quiet_cycle):
    write_intel(*[article(record_id=f"rec-{i}") for i in range(12)], article("a2"))
    before = resolve_store_path().read_bytes()
    run = run_lanes(["news"])[0]
    assert (run["new"], run["fetched"], run["status"]) == (2, 5, "ok")
    assert resolve_store_path().read_bytes() == before


def test_model_check_updates_a_record_and_a_rule_based_repeat_does_not_undo_it(quiet_cycle):
    write_intel(article())
    run_lanes(["news"])
    write_intel(article(analysis_tier="llm_verified", confidence=0.9))
    assert run_lanes(["news"])[0]["updated"] == 1
    write_intel(article())
    assert run_lanes(["news"])[0]["known"] == 1
    [record] = store.latest_records("news").values()
    assert record["payload"]["analysis_tier"] == "llm_verified"


def test_news_reads_old_rows_honestly(quiet_cycle):
    write_intel(article(analysis_tier=None, signal_published_at="", confidence="0.834"), {"record_id": "no-article"})
    run = run_lanes(["news"])[0]
    assert run["skipped"] == {"rows_without_article": 1}
    [record] = store.latest_records("news").values()
    assert record["payload"]["analysis_tier"] is None and record["payload"]["occurred_at"] is None
    assert record["payload"]["facts"]["confidence"] == 0.834


def test_triage_only_reaches_the_cycle(quiet_cycle):
    run_lanes(["news"], triage_only=True)
    assert quiet_cycle[0]["triage_only"] is True


# ── Running and status ───────────────────────────────────────────────────────

def test_one_lane_failing_does_not_stop_the_others(monkeypatch, trades):
    def boom(context):
        raise RuntimeError("no network")
    monkeypatch.setitem(LANES, "news", Lane("news", "", boom))
    runs = {r["lane"]: r for r in run_lanes()}
    assert runs["news"]["status"] == "failed" and "no network" in runs["news"]["errors"][0]
    assert runs["congress"]["status"] == "ok"


def test_dead_sources_are_a_failure_not_an_empty_day(monkeypatch):
    def down():
        raise ConnectionError("down")
    monkeypatch.setattr(collector, "_fetch_quiver", down)
    monkeypatch.setattr(collector, "_fetch_capitol_trades", down)
    assert run_lanes(["congress"])[0]["status"] == "failed"


def test_unknown_lane_runs_nothing(quiet_cycle):
    with pytest.raises(KeyError):
        run_lanes(["news", "psyops"])
    assert quiet_cycle == []


def test_status_tells_never_run_from_stale(monkeypatch, trades):
    run_lanes(["congress"])
    rows = {r["lane"]: r for r in lane_status()}
    assert rows["news"]["last_run"] is None and rows["news"]["stale"]
    assert rows["congress"]["records"] == 1 and not rows["congress"]["stale"]
    later = datetime.now(timezone.utc) + timedelta(days=2)
    monkeypatch.setattr(runner, "_now", lambda: later)
    assert {r["lane"]: r["stale"] for r in lane_status()}["congress"]


def test_cli(monkeypatch, trades, quiet_cycle, capsys):
    assert main(["lanes", "run"]) == 0
    out = capsys.readouterr().out
    assert "[news]" in out and "[congress] ok: 1 fetched from capitol_trades, 1 new" in out
    assert main(["lanes", "status"]) == 0
    assert "1 records held" in capsys.readouterr().out
    assert main(["lanes", "run", "nope"]) == 2
    monkeypatch.setitem(LANES, "congress", Lane("congress", "", lambda c: LaneResult(errors=["down"])))
    assert main(["lanes", "run", "congress"]) == 1


def test_news_lane_is_the_real_cycle(monkeypatch):
    """End to end through run_cycle, with only the network replaced."""
    from spec1_core.schemas.models import Signal

    text = "Pentagon military cyber defense contract. " + "Navy missile strategy and nuclear security. " * 30
    signal = Signal(signal_id="real1", source="rand", source_type="rss", text=text, url="https://example.com/r",
                    author="", published_at=datetime.now(timezone.utc), velocity=0.0, engagement=0.0,
                    run_id="", environment="production")
    monkeypatch.setattr("spec1_core.app.cycle.harvest_all", lambda **k: {"signals": [signal], "errors": {}})
    first = run_lanes(["news"], triage_only=True)[0]
    second = run_lanes(["news"], triage_only=True)[0]
    assert (first["status"], first["new"]) == ("ok", 1), first
    assert (second["new"], second["known"]) == (0, 1)
    assert news.LANE in LANES
