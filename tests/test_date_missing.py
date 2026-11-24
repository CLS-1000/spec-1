# @domain:   intelligence
# @module:   test_date_missing
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Undated records keep a fetch-time placeholder but carry date_missing=True.

Covers every adapter that used to fall back to now() silently: the cls_osint
RSS feed, FARA (API + HTML), the congressional trade parser, and the titan
WA PDC / ORESTAR / SEI sources.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from spec1_labels import SIGNAL_DATE_MISSING_KEY as KEY

_FETCHED = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


# ── cls_osint RSS feed ─────────────────────────────────────────────────────────

_RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>t</title>
<item><title>Dated</title><link>https://example.org/a</link>
<pubDate>Mon, 20 Oct 2025 08:00:00 GMT</pubDate></item>
<item><title>Undated</title><link>https://example.org/b</link></item>
</channel></rss>"""


def _source():
    from cls_osint.sources import OsintSource
    return OsintSource(name="test_feed", source_type="rss",
                       url="https://example.org/rss", credibility=0.5)


class TestFeed:
    def test_undated_entry_flagged_dated_entry_not(self):
        from cls_osint.feed import _parse_records_from_bytes
        records = {r.content.split("\n")[0]: r for r in
                   _parse_records_from_bytes(_source(), _RSS.encode())}
        dated = next(r for r in records.values() if r.url.endswith("/a"))
        undated = next(r for r in records.values() if r.url.endswith("/b"))
        assert KEY not in dated.metadata
        assert dated.collected_at == datetime(2025, 10, 20, 8, 0, tzinfo=timezone.utc)
        assert undated.metadata[KEY] is True

    def test_fetch_feed_flags_undated(self):
        import feedparser
        from cls_osint import feed
        with patch.object(feed, "_parse_feed", return_value=feedparser.parse(_RSS)):
            records = list(feed.fetch_feed(_source()))
        flags = {r.url: r.metadata.get(KEY) for r in records}
        assert flags == {"https://example.org/a": None, "https://example.org/b": True}

    def test_parse_date_wrapper_still_falls_back_to_now(self):
        import feedparser
        from cls_osint.feed import _entry_date, _parse_date
        entry = feedparser.FeedParserDict()
        assert _entry_date(entry) is None
        assert isinstance(_parse_date(entry), datetime)


# ── FARA ───────────────────────────────────────────────────────────────────────

class TestFara:
    def _api(self, items):
        from cls_osint.adapters.fara import fetch_fara_api
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = items
        with patch("cls_osint.adapters.fara.requests.get", return_value=resp):
            return fetch_fara_api()

    def test_api_undated_flagged(self):
        recs = self._api([{"RegistrantName": "A Corp", "DateStamped": ""},
                          {"RegistrantName": "B Corp", "DateStamped": "garbage"}])
        assert [r.metadata.get(KEY) for r in recs] == [True, True]

    def test_api_dated_not_flagged(self):
        recs = self._api([{"RegistrantName": "A Corp", "DateStamped": "01/15/2024"}])
        assert KEY not in recs[0].metadata
        assert recs[0].filed_at == datetime(2024, 1, 15, tzinfo=timezone.utc)

    def test_parse_date_or_none(self):
        from cls_osint.adapters.fara import _parse_date_or_none
        assert _parse_date_or_none("not-a-date") is None
        assert _parse_date_or_none("") is None
        assert _parse_date_or_none("2024-03-20").month == 3


# ── Congressional trades ──────────────────────────────────────────────────────

_TRADE = {"politician": "Rep. Example", "ticker": "abc", "amount": 15000,
          "trade_type": "purchase", "committee": "X", "source": "test"}


class TestCongressional:
    def test_undated_trade_flagged_and_not_fresh(self):
        from spec1_core.congressional.parser import parse_trade
        sig = parse_trade({**_TRADE, "trade_date": ""})
        assert sig is not None
        assert sig.metadata[KEY] is True
        assert sig.velocity == 0.0

    def test_undated_trade_scores_zero_velocity(self):
        from spec1_core.congressional.parser import parse_trade
        from spec1_core.signal.scorer import _score_velocity
        sig = parse_trade({**_TRADE, "trade_date": "not a date"})
        assert _score_velocity(sig) == 0.0

    def test_dated_trade_not_flagged(self):
        from spec1_core.congressional.parser import parse_trade
        sig = parse_trade({**_TRADE, "trade_date": "2024-01-10"})
        assert KEY not in sig.metadata
        assert sig.velocity > 0


# ── titan sources ─────────────────────────────────────────────────────────────

class TestTitan:
    def test_wa_pdc(self):
        from titan.sources.wa_pdc import _parse_contribution
        base = {"filer_name": "Cand", "contributor_name": "Donor", "amount": "10"}
        undated = _parse_contribution({**base, "receipt_date": "bad"}, _FETCHED)
        dated = _parse_contribution({**base, "receipt_date": "2024-02-03"}, _FETCHED)
        assert undated.metadata[KEY] is True
        assert undated.valid_from == _FETCHED.date()
        assert KEY not in dated.metadata
        assert dated.valid_from == date(2024, 2, 3)

    def test_orestar(self):
        from titan.sources.orestar import _parse_row
        base = {"filer_name": "Cand", "contributor_name": "Donor", "amount": "10"}
        undated = _parse_row({**base, "transaction_date": ""}, _FETCHED)
        dated = _parse_row({**base, "transaction_date": "02/03/2024"}, _FETCHED)
        assert undated.metadata[KEY] is True
        assert KEY not in dated.metadata
        assert dated.valid_from == date(2024, 2, 3)

    def test_sei_missing_year(self):
        from titan.sources.sei import _parse_interest
        raw = {"official_name": "Official", "business_interests": [{"entity_name": "Co"}],
               "gifts": [{"donor": "Giver", "amount": 5}]}
        edges = _parse_interest(raw, _FETCHED)
        assert len(edges) == 2
        assert all(e.metadata[KEY] is True for e in edges)
        assert all(e.valid_from == date(2026, 1, 1) for e in edges)

    def test_sei_with_year(self):
        from titan.sources.sei import _parse_interest
        raw = {"official_name": "Official", "year": 2023,
               "business_interests": [{"entity_name": "Co"}]}
        edges = _parse_interest(raw, _FETCHED)
        assert KEY not in edges[0].metadata
        assert edges[0].valid_from == date(2023, 1, 1)


# ── Consumers: an undated item is never fresh ─────────────────────────────────

def _harvested(text: str, *, hours_ago: float = 0.0, undated: bool = False, velocity: float = 0.0):
    from spec1_core.schemas.models import Signal
    return Signal(
        signal_id=f"sig_{abs(hash((text, undated))) % 10**8}",
        source="reuters", source_type="rss", text=text,
        url="https://example.org/x", author="",
        published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        velocity=velocity, engagement=0.0, run_id="t", environment="test",
        metadata={KEY: True} if undated else {},
    )


class TestScorerVelocity:
    def test_flag_beats_a_preset_velocity(self):
        from spec1_core.signal.scorer import _score_velocity
        assert _score_velocity(_harvested("x", undated=True, velocity=1.0)) == 0.0

    def test_undated_item_fails_the_velocity_gate(self):
        from spec1_core.signal.parser import parse_signal
        from spec1_core.signal.scorer import evaluate_gates
        dated = _harvested("Sanctions on missile exports announced today")
        undated = _harvested("Sanctions on missile exports announced today", undated=True)
        assert evaluate_gates(dated, parse_signal(dated))["gates"]["velocity"]["passed"] is True
        ev = evaluate_gates(undated, parse_signal(undated))
        assert ev["gates"]["velocity"]["passed"] is False
        assert "velocity" in ev["failed_gates"]

    def test_undated_item_adds_no_velocity_to_the_composite(self):
        from spec1_core.signal.parser import parse_signal
        from spec1_core.signal.scorer import composite_score, evaluate_gates
        text = "Sanctions on missile exports announced today"
        dated = _harvested(text)
        undated = _harvested(text, undated=True)
        d = evaluate_gates(dated, parse_signal(dated))
        u = evaluate_gates(undated, parse_signal(undated))
        assert u["gates"]["velocity"]["value"] == 0.0
        assert composite_score(u) < composite_score(d)


class TestCongressionalPriority:
    def test_undated_large_trade_is_never_elevated(self):
        from spec1_core.congressional.parser import parse_trade
        from spec1_core.congressional.scorer import _age_days, _priority
        big = {**_TRADE, "amount": 1_000_000}
        today = datetime.now(timezone.utc).date().isoformat()
        assert _priority(parse_trade({**big, "trade_date": today})) == "ELEVATED"
        undated = parse_trade({**big, "trade_date": ""})
        assert _age_days(undated) == float("inf")
        assert _priority(undated) != "ELEVATED"


class TestLlmGateIngest:
    def _captured_signal(self, record):
        from spec1_api.routers import signals as mod
        seen = {}

        def fake_score(signal, parsed, run_id=""):
            seen["signal"] = signal
            return None  # gate out; nothing else runs

        store = MagicMock()
        with patch.object(mod, "score_signal", side_effect=fake_score):
            mod._run_llm_pipeline(record, store, "run_t")
        return seen["signal"]

    def test_missing_date_is_flagged_with_no_velocity(self):
        sig = self._captured_signal({"signal_id": "s1", "text": "t", "velocity": 0.9})
        assert sig.metadata[KEY] is True
        assert sig.velocity == 0.0

    def test_unparseable_date_is_flagged(self):
        sig = self._captured_signal({"signal_id": "s2", "text": "t", "published_at": "not a date"})
        assert sig.metadata[KEY] is True

    def test_dated_record_is_not_flagged(self):
        sig = self._captured_signal({"signal_id": "s3", "text": "t",
                                     "published_at": "2026-11-20T10:00:00+00:00"})
        assert KEY not in sig.metadata
        assert sig.velocity == 0.5


class TestResearch:
    def _profile(self):
        from cls_research.schemas import TopicProfile
        return TopicProfile.new(
            name="Missiles", core_question="q", subquestions=[], keywords=["missile"],
            entities=[], geographies=[], aliases={}, exclusions=[], time_horizon_days=30,
            source_classes=["RSS"],
        )

    def test_undated_item_is_outside_the_horizon(self):
        from cls_research.collector import collect_for_topic
        from cls_research.expansion import expand_topic
        p = self._profile()
        sigs = [_harvested("missile test one", hours_ago=24),
                _harvested("missile test two", undated=True)]
        result = collect_for_topic(p, expand_topic(p), signals=sigs)
        assert result.signals_outside_horizon == 1
        assert len(result.items) == 1

    def test_undated_item_sorts_below_dated_items(self):
        from cls_research.collector import collect_for_topic
        from cls_research.dossier import build_dossier
        from cls_research.expansion import expand_topic
        from cls_research.formatter import dossier_to_markdown
        p = self._profile()
        exp = expand_topic(p)
        sigs = [_harvested("missile older dated item", hours_ago=48),
                _harvested("missile newer dated item", hours_ago=1)]
        art = build_dossier(p, exp, collect_for_topic(p, exp, signals=sigs), run_id="r1")
        undated = dict(art.collected_items[0], item_id="undated", title="missile UNDATED item",
                       published_at=None)
        art.collected_items.append(undated)
        md = dossier_to_markdown(art)
        order = [t for t in ("newer dated", "older dated", "UNDATED") if t in md]
        assert order == ["newer dated", "older dated", "UNDATED"]
        assert md.index("newer dated") < md.index("older dated") < md.index("UNDATED")
