# @domain:   intelligence
# @module:   lanes_quant
# @loc:      gh_main
# @status:   testing
# @depends:  cls_osint

"""Quant lane: the day's move for each ticker on the market watchlist, as facts.

The watchlist, the indicators and the four market gates are the quant adapter's
(``cls_osint.adapters.quant``). This lane only changes where the prices come
from and what happens when they don't come: it reads Yahoo Finance's public
chart data directly and, unlike the adapter, never falls back to invented
prices. A ticker that does not answer is reported as an error and stored as
nothing.

One record per ticker per trading day. ``gates_cleared`` lists which of the
adapter's four market gates the day cleared; that is a measurement, not a call
that anything is wrong.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from cls_osint.adapters import quant as adapter
from spec1_lanes import web
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "quant"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
PAGE = "https://finance.yahoo.com/quote/{ticker}"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; spec1-engine/0.8; +https://github.com/CLS-1000/spec-1)",
           "Accept": "application/json"}
HISTORY = "3mo"     # enough for a 14-day RSI and 20-day volume baseline


def collect(context: LaneContext) -> LaneResult:
    result = LaneResult(source="yahoo_chart")
    for ticker, meta in adapter._WATCHLIST.items():
        try:
            bars = fetch_bars(ticker)
        except Exception as exc:
            result.errors.append(f"{ticker}: {type(exc).__name__}: {exc}"[:300])
            continue
        if len(bars) < 2:
            result.errors.append(f"{ticker}: too little price history ({len(bars)} days)")
            continue
        result.fetched += 1
        result.records.append(to_record(meta, bars))
    return result


def fetch_bars(ticker: str) -> list[adapter._Bar]:
    """Daily bars, oldest first, from Yahoo's chart data. Days with a missing price are left out.

    Raises:
        ValueError: If the answer has no chart for the ticker.
    """
    answer = web.get_json(CHART.format(ticker=ticker), headers=HEADERS, range=HISTORY, interval="1d")
    chart = (answer or {}).get("chart") or {}
    found = chart.get("result") or []
    if not found:
        raise ValueError(f"no chart: {chart.get('error') or 'empty answer'}")
    data = found[0]
    quote = ((data.get("indicators") or {}).get("quote") or [{}])[0]
    bars = []
    for i, stamp in enumerate(data.get("timestamp") or []):
        row = {k: _at(quote.get(k), i) for k in ("open", "high", "low", "close", "volume")}
        if any(v is None for v in row.values()):
            continue
        day = datetime.fromtimestamp(stamp, tz=timezone.utc).date().isoformat()
        bars.append(adapter._Bar(ticker, day, float(row["open"]), float(row["high"]), float(row["low"]),
                                 float(row["close"]), float(row["volume"])))
    return bars


def _at(values: list[Any] | None, i: int) -> Any:
    return values[i] if values and i < len(values) else None


def to_record(meta: Any, bars: list[adapter._Bar]) -> LaneRecord:
    bar, prior = bars[-1], bars[-2]
    rsi = adapter._rsi(bars)
    rel_vol = adapter._relative_volume(bars)
    gates = {
        "credibility": meta.credibility >= adapter._CREDIBILITY_MIN,
        "volume": rel_vol >= adapter._REL_VOL_MIN,
        "velocity": abs(bar.daily_return) >= adapter._VELOCITY_MIN,
        "novelty": math.isnan(rsi) or rsi < adapter._RSI_NEUTRAL_LOW or rsi > adapter._RSI_NEUTRAL_HIGH,
    }
    change = (bar.close - prior.close) / prior.close if prior.close else 0.0
    return LaneRecord(
        lane=LANE, key=f"{meta.ticker}-{bar.date}", kind="market_day",
        title=f"{meta.ticker} ({meta.name}) closed {bar.close:.2f}, {change * 100:+.2f}% on the day",
        source="yahoo_chart", source_url=PAGE.format(ticker=meta.ticker),
        occurred_at=web.day_iso(bar.date),
        entities=[{"type": "ticker", "name": meta.ticker}, {"type": "company", "name": meta.name}],
        facts={
            "sector": meta.sector,
            "close": round(bar.close, 2),
            "change_from_prior_close_pct": round(change * 100, 2),
            "open_to_close_pct": round(bar.daily_return * 100, 2),
            "relative_volume": rel_vol,
            "rsi": None if math.isnan(rsi) else rsi,
            "gates_cleared": [name for name, passed in gates.items() if passed],
            "pattern": adapter._detect_pattern(bar, rel_vol, rsi),
            "date_is": "the trading day the prices are for",
        },
    )
