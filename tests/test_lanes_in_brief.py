# @domain:   spec-1
# @module:   test_lanes_in_brief
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Every lane reaches the Tangible: quant and psyop lanes, the lane digest, the cycle's lane refresh,
and polite retries for the congress sources. Offline."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from spec1_core.app import cycle
from spec1_core.briefing import generator, lane_digest
from spec1_core.congressional import collector
from spec1_core.intelligence.store import anchor_to_home
from spec1_core.psyop import scorer
from spec1_labels import BRIEF_PSYOP_WORDING
from spec1_lanes import psyop, quant, runner, store, web
from spec1_lanes.record import LaneRecord
from spec1_lanes.registry import LANES
from spec1_lanes.types import LaneContext

CONTEXT = LaneContext(run_id="run-test")
DAY = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setattr(web, "now", lambda: DAY)


def chart(closes, volumes=None, opens=None, gap_at=None):
    n = len(closes)
    start = int(datetime(2026, 10, 1, tzinfo=timezone.utc).timestamp())
    quote = {"open": list(opens or closes), "high": [c * 1.01 for c in closes],
             "low": [c * 0.99 for c in closes], "close": list(closes), "volume": list(volumes or [1000] * n)}
    if gap_at is not None:
        quote["close"][gap_at] = None
    return {"chart": {"result": [{"timestamp": [start + i * 86400 for i in range(n)],
                                  "indicators": {"quote": [quote]}}], "error": None}}


# ── Quant lane ───────────────────────────────────────────────────────────────

def test_quant_reads_real_prices_and_skips_days_with_a_gap(monkeypatch):
    monkeypatch.setattr(web, "get_json", lambda url, headers=None, **params: chart([100, 101, 102, 104], gap_at=1))
    bars = quant.fetch_bars("LMT")
    assert [b.close for b in bars] == [100, 102, 104]


def test_quant_record_states_the_move_and_the_gates(monkeypatch):
    closes = [100.0] * 30 + [110.0]
    volumes = [1000] * 30 + [5000]
    opens = [100.0] * 30 + [100.0]
    monkeypatch.setattr(web, "get_json", lambda url, headers=None, **p: chart(closes, volumes, opens))
    record = quant.to_record(quant.adapter._WATCHLIST["LMT"], quant.fetch_bars("LMT"))
    assert record.key.startswith("LMT-") and record.kind == "market_day"
    assert record.facts["change_from_prior_close_pct"] == 10.0
    assert set(record.facts["gates_cleared"]) >= {"credibility", "volume", "velocity"}
    assert record.analysis_tier is None and record.data_status == "live"


def test_quant_never_invents_prices_when_the_source_is_down(monkeypatch):
    def down(url, headers=None, **params):
        raise ConnectionError("blocked")
    monkeypatch.setattr(web, "get_json", down)
    result = quant.collect(CONTEXT)
    assert result.records == [] and result.fetched == 0
    assert len(result.errors) == len(quant.adapter._WATCHLIST)
    assert "LHX" in quant.adapter._WATCHLIST and "L3H" not in quant.adapter._WATCHLIST


# ── Psyop lane ───────────────────────────────────────────────────────────────

def write_measurements(*rows):
    path = anchor_to_home(psyop.MEASUREMENTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_psyop_lane_keeps_recent_measurements_as_rule_based():
    recent = {"run_id": "run-a", "timestamp": (DAY - timedelta(hours=2)).isoformat(), "topic": "missile",
              "score": 3, "classification": "NOISE", "patterns_fired": ["NARRATIVE_CLUSTER", "CONSENSUS_SPIKE"],
              "evidence_chains": [{"pattern_name": "NARRATIVE_CLUSTER", "summary": "5 sources"}]}
    old = {**recent, "run_id": "run-old", "timestamp": (DAY - timedelta(days=5)).isoformat()}
    write_measurements(recent, old)
    result = psyop.collect(CONTEXT)
    assert [r.facts["run_id"] for r in result.records] == ["run-a"]
    record = result.records[0]
    assert record.analysis_tier == "rule_based"
    assert "not a finding" in record.facts["label_is"]
    assert result.skipped == {"older_than_36_hours": 1}


def test_psyop_lane_with_nothing_measured_is_an_empty_day():
    result = psyop.collect(CONTEXT)
    assert result.records == [] and result.errors == []


# ── Lane digest ──────────────────────────────────────────────────────────────

def stored(lane, key, title, created, facts=None):
    record = LaneRecord(lane=lane, key=key, kind="x", title=title, source="src",
                        source_url=f"https://records.test/{key}", occurred_at=created.isoformat(),
                        facts=facts or {})
    path = store.lanes_dir() / f"{lane}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record.to_envelope(created_at=created)) + "\n")


def test_digest_holds_only_records_first_stored_in_the_window():
    stored("threats", "CVE-1", "CVE-1: new flaw", DAY - timedelta(hours=3), {"used_in_ransomware": "Known"})
    stored("threats", "CVE-0", "CVE-0: old flaw", DAY - timedelta(days=3))
    stored("threats", "CVE-0", "CVE-0: old flaw, edited", DAY - timedelta(hours=1))   # update, not new
    digest = lane_digest.collect_lane_digest(now=DAY)
    assert [r["record_id"] for r in digest["threats"]["records"]] == ["threats:CVE-1"]
    assert "news" not in digest and "psyop" not in digest
    text = lane_digest.format_lane_digest(digest)
    assert "[THREATS] CVE-1: new flaw" in text and "used_in_ransomware=Known" in text
    assert "https://records.test/CVE-1" in text


def test_digest_says_when_a_lane_was_only_partly_reached():
    store.save_run({"lane": "congress", "status": "partial", "finished_at": DAY.isoformat(),
                    "errors": ["capitol_trades: 429 Client Error: Too Many Requests"]})
    text = lane_digest.format_lane_digest(lane_digest.collect_lane_digest(now=DAY))
    assert "CONGRESS — last run partial" in text and "Too Many Requests" in text
    assert "BILLS — last run never_run" in text


def test_digest_shows_lists_of_facts_plainly():
    stored("foreign_agents", "7000", "Registrant filed", DAY - timedelta(hours=1),
           {"foreign_principals": [{"name": "Ministry X", "country": "Ruritania"}], "registration_number": "7000"})
    text = lane_digest.format_lane_digest(lane_digest.collect_lane_digest(now=DAY))
    assert "foreign_principals=Ministry X · Ruritania" in text


# ── The Tangible prompt ──────────────────────────────────────────────────────

def test_standard_prompt_carries_lanes_and_the_psyop_measurement():
    stored("bills", "BILLS-119hr1ih", "H.R. 1 (IH)", DAY - timedelta(hours=2), {"chamber": "House"})
    stats = {"run_id": "run-x", "psyop_classification": "PSYOP_CANDIDATE", "psyop_score": 6,
             "psyop_patterns_fired": ["NARRATIVE_CLUSTER"], "psyop_evidence_chains": []}
    records = [{"signal_source": "rand", "pattern": "p", "confidence": 0.7, "classification": "INVESTIGATE"}]
    _, user = generator.build_brief_prompts(records, stats)
    assert "OFFICIAL RECORD LANES" in user and "[BILLS] H.R. 1 (IH)" in user
    assert "Result: Pattern score above the review threshold · score 6 · patterns: NARRATIVE_CLUSTER" in user
    assert "{lane_records}" not in user and "{psyop_measurement}" not in user
    assert stats["brief_lanes"]["bills"] >= 1


@pytest.mark.parametrize("label, score", [("PSYOP_CANDIDATE", 6), ("PSYOP_CONFIRMED", 9)])
def test_scorer_labels_never_reach_a_brief(label, score):
    stats = {"run_id": "run-x", "psyop_classification": label, "psyop_score": score,
             "psyop_patterns_fired": ["NARRATIVE_CLUSTER"], "psyop_evidence_chains": []}
    wording = BRIEF_PSYOP_WORDING[label]
    for mode in ("standard", "geopolitics", "legislative"):
        text = "\n".join(generator.build_brief_prompts([], stats, mode=mode))
        assert "PSYOP_C" not in text
        assert wording in text or mode == "legislative"      # that desk's prompt carries no psyop line
    fallback = generator._fallback_brief(stats, [], reason="test")
    assert "PSYOP_C" not in fallback and wording in fallback
    assert "PSYOP_C" not in generator.handoff_doc([], stats)
    assert stats["psyop_classification"] == label            # the stored label is untouched


def test_brief_wording_covers_every_label_the_scorer_gives_over_its_threshold():
    over = {scorer._classify(score) for score in range(scorer.THRESHOLD_CANDIDATE, 20)}
    assert over == set(BRIEF_PSYOP_WORDING)


def test_a_noise_measurement_gives_the_brief_nothing_to_print():
    stats = {"run_id": "run-x", "psyop_classification": "NOISE", "psyop_score": 2,
             "psyop_patterns_fired": ["NARRATIVE_CLUSTER"],
             "psyop_evidence_chains": [{"pattern_name": "NARRATIVE_CLUSTER", "summary": "62 sources, topic north"}]}
    _, user = generator.build_brief_prompts([], stats)
    assert "leave psyop out of the brief" in user
    assert "NARRATIVE_CLUSTER" not in user and "topic north" not in user


@pytest.mark.parametrize("due, where", [
    ("2026-12-27", "already passed"), ("2026-12-28", "inside the 48-hour window"),
    ("2026-12-30", "inside the 48-hour window"), ("2026-12-31", "after the 48-hour window"), ("", ""), ("soon", ""),
])
def test_due_dates_are_placed_against_the_window_in_code(due, where):
    # 15:18 Pacific on December 28, the time of the brief that got this wrong.
    now = datetime(2026, 12, 28, 23, 18, tzinfo=timezone.utc)
    assert lane_digest.due_window(due, now) == where


def test_the_threats_lane_line_says_where_the_deadline_falls():
    stored("threats", "CVE-9", "CVE-9: new flaw", DAY - timedelta(hours=1), {"fix_due": "2026-12-31"})
    text = lane_digest.format_lane_digest(lane_digest.collect_lane_digest(now=DAY))
    assert "fix_due=2026-12-31 (after the 48-hour window)" in text


def test_desk_prompts_do_not_take_the_daily_lane_block():
    records = [{"signal_source": "rand", "pattern": "p", "confidence": 0.7}]
    for mode in ("geopolitics", "legislative"):
        _, user = generator.build_brief_prompts(records, {"run_id": "r"}, mode=mode)
        assert "OFFICIAL RECORD LANES" not in user


def test_handoff_carries_the_lanes_too():
    stored("courts", "op-1", "A v. B", DAY - timedelta(hours=1))
    doc = generator.handoff_doc([{"signal_source": "rand", "pattern": "p", "confidence": 0.7}], {"run_id": "r"})
    assert "[COURTS] A v. B" in doc


# ── The cycle runs the other lanes before the brief ──────────────────────────

def test_cycle_refresh_runs_every_lane_but_news(monkeypatch):
    seen = []
    monkeypatch.setattr(runner, "run_lanes", lambda names: seen.extend(names) or
                        [{"lane": n, "status": "ok"} for n in names])
    result = cycle.refresh_other_lanes()
    assert "news" not in seen and "quant" in seen and "psyop" in seen
    assert result["quant"] == "ok"


def test_cycle_refresh_never_raises(monkeypatch):
    def boom(names):
        raise RuntimeError("disk full")
    monkeypatch.setattr(runner, "run_lanes", boom)
    assert "disk full" in cycle.refresh_other_lanes()["all"]


def test_running_all_lanes_puts_news_after_the_records_and_psyop_last():
    order = runner.default_order()
    assert order[-2:] == ["news", "psyop"]
    assert set(order) == set(LANES)


# ── Congress sources: polite retries, Quiver's documented header ─────────────

class Answer(SimpleNamespace):
    def raise_for_status(self):
        if self.status_code >= 400:
            raise collector_http_error(self.status_code)


def collector_http_error(code):
    import requests
    return requests.HTTPError(f"{code} Client Error")


def test_rate_limited_answer_is_tried_again_after_the_wait_it_asks_for(monkeypatch):
    answers = [Answer(status_code=429, headers={"Retry-After": "5"}, text=""),
               Answer(status_code=200, headers={}, text="ok")]
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    fake = SimpleNamespace(get=lambda url, headers, timeout: answers.pop(0))
    assert collector._get_with_backoff(fake, "https://x.test", headers={}).text == "ok"
    assert waits == [5.0]


def test_rate_limit_waits_are_capped_and_tries_are_limited(monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    fake = SimpleNamespace(get=lambda url, headers, timeout: Answer(status_code=429,
                                                                    headers={"Retry-After": "9999"}, text=""))
    import requests
    with pytest.raises(requests.HTTPError):
        collector._get_with_backoff(fake, "https://x.test", headers={})
    assert waits == [collector.RETRY_AFTER_MAX, collector.RETRY_AFTER_MAX]


def test_quiver_sends_the_key_as_a_bearer_token(monkeypatch):
    sent = {}

    def get(url, headers, timeout):
        sent.update(headers)
        return Answer(status_code=200, headers={}, json=lambda: [])
    import requests
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setenv("QUIVER_API_KEY", "k-123")
    assert collector._fetch_quiver() == []
    assert sent["Authorization"] == "Bearer k-123" and "Cookie" not in sent
