# @domain:   intelligence
# @module:   congressional_collector
# @loc:      gh_main
# @status:   stable
# @depends:  NONE

"""Congressional trade collector — live sources only.

Source 1: Quiver Quantitative API  (QUIVER_API_KEY env var required)
Source 2: Capitol Trades HTML scraper

If neither answers, the result is empty and says why. SAMPLE_TRADES (3 invented
trades) are for the explicit ``--sample`` mode and are never a fallback.

Trades are raw dicts with at least these keys:
  politician, ticker, amount, trade_type, trade_date, committee, source
"""

from __future__ import annotations

import html
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

QUIVER_URL = "https://api.quiverquant.com/beta/live/congresstrading"
QUIVER_PAGE_URL = "https://www.quiverquant.com/congresstrading/"
CAPITOL_TRADES_URL = "https://www.capitoltrades.com/trades"

# ─── Sample data ──────────────────────────────────────────────────────────────

def _recent(days_ago: int) -> str:
    from datetime import timedelta
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return dt.strftime("%Y-%m-%d")


SAMPLE_TRADES: list[dict] = [
    {
        "politician": "Sen. John Smith",
        "ticker": "LMT",
        "amount": 15001,
        "trade_type": "Purchase",
        "trade_date": _recent(8),
        "committee": "Armed Services",
        "source": "sample",
    },
    {
        "politician": "Rep. Jane Doe",
        "ticker": "PANW",
        "amount": 265000,
        "trade_type": "Purchase",
        "trade_date": _recent(4),
        "committee": "Homeland Security",
        "source": "sample",
    },
    {
        "politician": "Sen. Bob Johnson",
        "ticker": "RTX",
        "amount": 50000,
        "trade_type": "Sale",
        "trade_date": _recent(22),
        "committee": "Intelligence",
        "source": "sample",
    },
]


# ─── Field parsing ────────────────────────────────────────────────────────────

_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([KM])?", re.IGNORECASE)
_AMOUNT_UNITS = {"": 1, "K": 1_000, "M": 1_000_000}


def _parse_amount(raw: str) -> int:
    """Midpoint of an amount: '$1,001 - $15,000', '15K–50K', '1001.0' or '15001'."""
    nums = [
        float(number.replace(",", "")) * _AMOUNT_UNITS[unit.upper()]
        for number, unit in _AMOUNT_RE.findall(str(raw))
    ]
    return int(sum(nums) / len(nums)) if nums else 0


_TICKER_RE = re.compile(r"[A-Z][A-Z0-9.\-/]{0,9}")


def _iso_date(raw: str) -> str:
    """'25 Sept 2025' or '2025-09-25T00:00:00' -> '2025-09-25'; '' if it is not a full date."""
    text = re.sub(r"\bSept\b", "Sep", " ".join(str(raw).split()))
    for value, fmt in ((text[:10], "%Y-%m-%d"), (text, "%d %b %Y"), (text, "%d %B %Y"), (text, "%m/%d/%Y")):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _usable(trades: list[dict], source: str) -> list[dict]:
    """Keep trades with a name, a real ticker, an amount and a date; log how many were dropped."""
    kept = [
        t for t in trades
        if t["politician"] and _TICKER_RE.fullmatch(t["ticker"]) and t["amount"] > 0 and t["trade_date"]
    ]
    if len(kept) < len(trades):
        logger.warning("%s: dropped %d of %d rows missing a name, ticker, amount or date",
                       source, len(trades) - len(kept), len(trades))
    return kept


# ─── Polite fetching ─────────────────────────────────────────────────────────

RETRY_STATUSES = (429, 503)     # "slow down" answers worth one more polite try
RETRY_WAITS = (10.0, 30.0)      # seconds before the 2nd and 3rd try
RETRY_AFTER_MAX = 60.0          # never wait longer than this on a site's say-so


def _retry_wait(resp, default: float) -> float:
    """The wait a rate-limited answer asks for (Retry-After in seconds), capped; else *default*."""
    try:
        asked = float(resp.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        return default
    return min(max(asked, 0.0), RETRY_AFTER_MAX)


def _get_with_backoff(requests_module, url: str, headers: dict, timeout: int = 15):
    """GET *url*; on 429 or 503 wait (Retry-After, capped) and try again, at most twice.

    Raises:
        requests.HTTPError: When the last try is still refused.
    """
    import time

    for wait in (*RETRY_WAITS, None):
        resp = requests_module.get(url, headers=headers, timeout=timeout)
        if resp.status_code not in RETRY_STATUSES or wait is None:
            resp.raise_for_status()
            return resp
        pause = _retry_wait(resp, wait)
        logger.info("%s answered %d; trying again in %.0f s", url, resp.status_code, pause)
        time.sleep(pause)
    raise AssertionError("unreachable")


# ─── Source 1: Quiver Quantitative ───────────────────────────────────────────

def _fetch_quiver() -> list[dict]:
    """Fetch from Quiver Quantitative congressional trading endpoint.

    Raises:
        EnvironmentError: If QUIVER_API_KEY is not set.
        requests.RequestException: On HTTP failure.
    """
    import requests

    api_key = os.environ.get("QUIVER_API_KEY", "")
    if not api_key:
        raise EnvironmentError("QUIVER_API_KEY not set")

    # Quiver's API setup page sends the key as a Bearer token.
    headers = {"Accept": "application/json", "Authorization": f"Bearer {api_key}"}
    resp = _get_with_backoff(requests, QUIVER_URL, headers=headers)
    data = resp.json()

    result = []
    for item in data if isinstance(data, list) else []:
        result.append({
            "politician": str(item.get("Representative", "")),
            "ticker": str(item.get("Ticker", "")).upper(),
            "amount": _parse_amount(str(item.get("Range") or item.get("Amount", "0"))),
            "amount_text": str(item.get("Range") or item.get("Amount", "")),
            "trade_type": str(item.get("Transaction", "")),
            "trade_date": _iso_date(item.get("TransactionDate", "")),
            "committee": str(item.get("Committee", "")),
            "source": "quiver",
            "source_url": QUIVER_PAGE_URL,
        })
    return _usable(result, "Quiver")


# ─── Source 2: Capitol Trades HTML scraper ────────────────────────────────────

_REQUIRED_COLUMNS = ("politician", "traded issuer", "traded", "type", "size")
_PERSON_RE = re.compile(r"^(.*?)\s*(Republican|Democrat|Independent|Other)\s*(House|Senate)\s*([A-Z]{2})$")
_ISSUER_TICKER_RE = re.compile(r"([A-Z][A-Z0-9.\-/]{0,9}):US\b")
_TRADE_LINK_RE = re.compile(r"""href=["'][^"']*/trades/(\d+)""")


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())


def _cells(row: str, tag: str) -> list[str]:
    return re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", row, re.DOTALL | re.IGNORECASE)


def parse_capitol_trades(page: str) -> list[dict]:
    """Read the trades table by column name.

    Raises:
        ValueError: If a column we rely on is missing. A changed layout must fail
            loudly: reading by position once took company names for tickers and
            publication dates for dollar amounts.
    """
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.DOTALL | re.IGNORECASE)
    header = next((h for h in ([_text(c).lower() for c in _cells(r, "th")] for r in rows) if h), [])
    missing = [c for c in _REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"Capitol Trades layout changed: no column named {', '.join(missing)}")

    trades = []
    for row in rows:
        cells = _cells(row, "td")
        if len(cells) != len(header):
            continue
        col = {name: _text(cell) for name, cell in zip(header, cells)}
        person = _PERSON_RE.match(col["politician"])
        ticker = _ISSUER_TICKER_RE.search(col["traded issuer"])
        link = _TRADE_LINK_RE.search(row)
        trades.append({
            "politician": person.group(1) if person else col["politician"],
            "party": person.group(2) if person else "",
            "chamber": person.group(3) if person else "",
            "state": person.group(4) if person else "",
            "ticker": ticker.group(1) if ticker else "",
            "issuer": col["traded issuer"],
            "owner": col.get("owner", ""),
            "amount": _parse_amount(col["size"]),
            "amount_text": col["size"],
            "trade_type": col["type"],
            "trade_date": _iso_date(col["traded"]),
            "committee": "",
            "source": "capitol_trades",
            "source_url": f"{CAPITOL_TRADES_URL}/{link.group(1)}" if link else CAPITOL_TRADES_URL,
        })
    return _usable(trades, "Capitol Trades")


def _fetch_capitol_trades() -> list[dict]:
    """Scrape recent trades from the Capitol Trades table.

    Raises:
        requests.RequestException: On HTTP failure.
        ValueError: If the table layout changed.
    """
    import requests

    resp = _get_with_backoff(
        requests, CAPITOL_TRADES_URL,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SPEC-1/0.2)", "Accept": "text/html"},
    )
    return parse_capitol_trades(resp.text)


# ─── Public entry point ───────────────────────────────────────────────────────

@dataclass
class TradeCollection:
    """Live trades, where they came from, and why any other source was skipped."""

    trades: list[dict] = field(default_factory=list)
    source: str = ""
    errors: list[str] = field(default_factory=list)


def collect_trades() -> TradeCollection:
    """Collect live congressional trades. Never raises, and never returns sample data.

    Tries, in order: Quiver Quantitative (needs QUIVER_API_KEY), then the Capitol
    Trades table. If both fail, ``trades`` is empty and ``errors`` says why.
    """
    result = TradeCollection()
    for name, fetch in (("quiver", _fetch_quiver), ("capitol_trades", _fetch_capitol_trades)):
        try:
            trades = fetch()
        except Exception as exc:
            logger.warning("%s fetch failed: %s", name, exc)
            result.errors.append(f"{name}: {exc}")
            continue
        if trades:
            logger.info("%s: %d congressional trades", name, len(trades))
            result.trades, result.source = trades, name
            return result
        result.errors.append(f"{name}: no usable trades")
    return result


def fetch_trades() -> list[dict]:
    """The live trades from :func:`collect_trades`; empty when no live source answered."""
    return collect_trades().trades
