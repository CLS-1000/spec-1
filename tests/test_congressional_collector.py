# @domain:   spec-1
# @module:   test_congressional_collector
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Congressional trades: live means live, and columns are read by name."""

from __future__ import annotations

import json

import pytest

from spec1_core.congressional import collector
from spec1_core.congressional import cycle as congressional_cycle
from spec1_core.congressional.collector import _iso_date, _parse_amount, collect_trades, parse_capitol_trades
from spec1_core.congressional.cycle import run_congressional_cycle

HEADERS = ("Politician", "Traded Issuer", "Published", "Traded", "Filed After", "Owner", "Type", "Size", "Price", "")


def page(*rows, headers=HEADERS):
    head = "".join(f"<th><div>{h}</div></th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td class='c'>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def row(**kw):
    cells = {
        "who": "<h2><a>Test Person</a></h2><span>Republican</span><span>House</span><span>MI</span>",
        "issuer": "<h3>Example Realty Corp</h3><span>EXR:US</span>",
        "published": "23 Oct<br>2025", "traded": "<div>25 Sept</div><div>2025</div>", "after": "days 27",
        "owner": "Spouse", "type": "sell", "size": "15K–50K", "price": "$70.58",
        "link": '<a href="/trades/20003799999">Go</a>',
    }
    return tuple({**cells, **kw}.values())


@pytest.mark.parametrize("raw,expected", [
    ("$1,001 - $15,000", 8000), ("15K–50K", 32500), ("1M–5M", 3_000_000),
    ("1001.0", 1001), ("15001", 15001), ("N/A", 0),
])
def test_amounts(raw, expected):
    assert _parse_amount(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("25 Sept 2025", "2025-09-25"), ("2025-09-25T00:00:00", "2025-09-25"),
    ("00:00 Yesterday", ""), ("", ""),
])
def test_dates_are_never_guessed(raw, expected):
    assert _iso_date(raw) == expected


def test_capitol_trades_reads_the_right_columns():
    [trade] = parse_capitol_trades(page(row()))
    assert trade["politician"] == "Test Person"
    assert (trade["party"], trade["chamber"], trade["state"]) == ("Republican", "House", "MI")
    assert trade["ticker"] == "EXR"
    assert trade["amount"] == 32500 and trade["amount_text"] == "15K–50K"
    assert trade["trade_date"] == "2025-09-25"          # traded, not published
    assert trade["trade_type"] == "sell"
    assert trade["source_url"].endswith("/trades/20003799999")


def test_column_order_does_not_matter():
    order = [9, 7, 6, 3, 1, 0, 2, 4, 5, 8]
    shuffled = page([row()[i] for i in order], headers=[HEADERS[i] for i in order])
    assert parse_capitol_trades(shuffled) == parse_capitol_trades(page(row()))


def test_changed_layout_fails_instead_of_guessing():
    with pytest.raises(ValueError, match="traded issuer"):
        parse_capitol_trades(page(row(), headers=("Politician", "Company") + HEADERS[2:]))
    with pytest.raises(ValueError):
        parse_capitol_trades("<html>Please verify you are human</html>")


def test_incomplete_rows_are_dropped():
    rows = [row(), row(issuer="City Bond"), row(traded="00:00 Yesterday"), row(size="N/A")]
    assert len(parse_capitol_trades(page(*rows))) == 1


@pytest.fixture
def no_live_source(monkeypatch):
    def down():
        raise ConnectionError("down")
    monkeypatch.setattr(collector, "_fetch_quiver", down)
    monkeypatch.setattr(collector, "_fetch_capitol_trades", down)


def test_no_live_source_returns_nothing_and_says_why(no_live_source):
    found = collect_trades()
    assert found.trades == [] and len(found.errors) == 2
    assert collector.fetch_trades() == []


def test_live_cycle_never_stores_sample_trades(no_live_source, tmp_path):
    store = tmp_path / "live.jsonl"
    stats = run_congressional_cycle(store_path=store, verbose=False)
    assert stats["records_stored"] == 0 and stats["mode"] == "live"
    assert any("down" in e for e in stats["errors"])
    assert not store.exists()


def test_sample_mode_has_its_own_store_and_label():
    home = congressional_cycle.anchor_to_home(".")
    stats = run_congressional_cycle(sample=True, verbose=False)
    assert stats["records_stored"] == 3
    assert not (home / "spec1_congressional_intelligence.jsonl").exists()
    rows = [json.loads(x) for x in (home / "spec1_congressional_sample.jsonl").read_text().splitlines()]
    assert {r["data_status"] for r in rows} == {"sample"}
    assert all(r["analysis_tier"] == "rule_based" for r in rows)


def test_sample_cli_default_store_is_redirected_too():
    """The CLI passes the default store as an absolute path."""
    home = congressional_cycle.anchor_to_home(".")
    default = congressional_cycle.anchor_to_home(congressional_cycle.DEFAULT_STORE_PATH)
    run_congressional_cycle(store_path=default, sample=True, verbose=False)
    assert not default.exists() and (home / "spec1_congressional_sample.jsonl").exists()
