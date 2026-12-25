# @domain:   intelligence
# @module:   test_lanes_official
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""The official-record lanes, offline: what they keep, what they leave out, and how they fail."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

import feedparser
import pytest
import requests

from spec1_core.congressional.collector import TradeCollection
from spec1_lanes import bills, congress, courts, foreign_agents, legislature, lobbying, threats, web
from spec1_lanes.types import LaneContext

CONTEXT = LaneContext(run_id="run-test")


@pytest.fixture(autouse=True)
def fixed_day_and_no_waiting(monkeypatch):
    monkeypatch.setattr(web, "now", lambda: datetime(2026, 12, 25, tzinfo=timezone.utc))
    monkeypatch.setattr("time.sleep", lambda seconds: None)


def feed(*items: str) -> list:
    return feedparser.parse(f'<rss version="2.0"><channel>{"".join(items)}</channel></rss>').entries


# ── Bills ────────────────────────────────────────────────────────────────────

def test_each_version_of_a_bill_is_its_own_record(monkeypatch):
    item = ("<item><title>H.R. 7 ({0}) - Test Act</title><pubDate>Wed, 23 Dec 2026 06:34:00 +0000</pubDate>"
            "<link>https://www.govinfo.gov/app/details/BILLS-119hr7{1}</link></item>")
    other = "<item><title>Notice</title><link>https://www.govinfo.gov/about</link></item>"
    monkeypatch.setattr(web, "get_entries", lambda url: feed(item.format("IH", "ih"), item.format("EH", "eh"), other))
    result = bills.collect(CONTEXT)
    assert [r.key for r in result.records] == ["BILLS-119hr7ih", "BILLS-119hr7eh"]
    assert result.records[0].facts["chamber"] == "House" and result.records[0].facts["number"] == 7
    assert result.skipped == {"not_a_bill": 1}


# ── Courts ───────────────────────────────────────────────────────────────────

def test_courts_keep_the_name_and_link_but_none_of_the_opinion(monkeypatch):
    entry = ("<item><title>A v. B</title><link>https://www.courtlistener.com/opinion/{0}/</link>"
             "<description>PRIVATE DETAIL</description></item>")

    def entries(url):
        if "/ca9/" in url:
            raise requests.ConnectionError("down")
        return feed(entry.format(url.split("/")[-2]))
    monkeypatch.setattr(web, "get_entries", entries)
    result = courts.collect(CONTEXT)
    assert len(result.records) == len(courts.COURTS) - 1
    assert result.errors == ["ca9: ConnectionError: down"]
    assert "PRIVATE DETAIL" not in json.dumps([r.to_envelope() for r in result.records])


# ── Threats ──────────────────────────────────────────────────────────────────

def test_threats_keep_the_recent_ones(monkeypatch):
    row = {"cveID": "CVE-2026-1", "vulnerabilityName": "Test Flaw", "vendorProject": "V", "product": "P",
           "dateAdded": "2026-12-23"}
    old = {**row, "cveID": "CVE-2021-1", "dateAdded": "2021-11-03"}
    monkeypatch.setattr(web, "get_json", lambda url: {"vulnerabilities": [row, old]})
    result = threats.collect(CONTEXT)
    assert [r.key for r in result.records] == ["CVE-2026-1"]
    assert result.records[0].occurred_at.startswith("2026-12-23")


# ── Foreign agents ───────────────────────────────────────────────────────────

REGISTRANT = {"REGISTRATION_x0020_NUMBER": 1, "NAME": "Firm LLC", "ADDRESS_x0020_1": "12 Home St",
              "REGISTRATION_x0020_DATE": "2026-12-11T00:00:00"}
DOCUMENT = {"DOCUMENT_TYPE": "Registration Statement", "URL": "https://efile.fara.gov/docs/1.pdf",
            "FOREIGN_PRINCIPAL_NAME": "Tourism Board", "FOREIGN_PRINCIPAL_COUNTRY": "JORDAN",
            "ADDRESS_1": "12 Home St"}


def test_foreign_agents_name_the_client_and_leave_out_addresses(monkeypatch):
    # One row arrives as a bare object, not a list.
    monkeypatch.setattr(web, "get_json", lambda url, **p: {
        "ROWSET": {"ROW": REGISTRANT if "Registrants" in url else DOCUMENT}})
    [record] = foreign_agents.collect(CONTEXT).records
    assert record.title == "Firm LLC registered for Tourism Board"
    assert record.facts["foreign_principals"] == [{"name": "Tourism Board", "country": "JORDAN"}]
    assert "Home St" not in json.dumps(record.to_envelope())


@pytest.mark.parametrize(("refusals", "stored"), [(1, 1), (2, 0)])
def test_foreign_agents_wait_once_when_told_to_slow_down(monkeypatch, refusals, stored):
    answers = [requests.HTTPError("429", response=SimpleNamespace(status_code=429))] * refusals
    answers.append({"ROWSET": {"ROW": [DOCUMENT]}})

    def get_json(url, **params):
        if "Registrants" in url:
            return {"ROWSET": {"ROW": [REGISTRANT]}}
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(web, "get_json", get_json)
    result = foreign_agents.collect(CONTEXT)
    assert (len(result.records), len(result.errors)) == (stored, 1 - stored)


def test_no_new_registrations_is_not_an_error(monkeypatch):
    monkeypatch.setattr(web, "get_json", lambda url, **p: {"ROWSET": ""})
    result = foreign_agents.collect(CONTEXT)
    assert (result.records, result.errors) == ([], [])


# ── Lobbying ─────────────────────────────────────────────────────────────────

def filing(uuid):
    return {"filing_uuid": uuid, "url": "https://lda.gov/f", "dt_posted": "2026-12-20T06:11:52-05:00",
            "registrant": {"name": "Firm", "contact_telephone": "+1 555-0100", "address_1": "12 Home St"},
            "client": {"name": "Client", "general_description": "Widgets"},
            "lobbying_activities": [{"general_issue_code_display": "Defense", "description": "Radar"}]}


def test_lobbying_reads_every_page_and_leaves_out_contact_details(monkeypatch):
    pages = {1: {"count": 2, "next": "more", "results": [filing("a")]},
             2: {"count": 2, "next": None, "results": [filing("b")]}}
    monkeypatch.setattr(web, "get_json", lambda url, **p: pages[p["page"]])
    result = lobbying.collect(CONTEXT)
    assert [r.key for r in result.records] == ["a", "b"] and result.errors == []
    text = json.dumps([r.to_envelope() for r in result.records])
    assert "555-0100" not in text and "Home St" not in text


def test_lobbying_says_when_it_stopped_short(monkeypatch):
    monkeypatch.setattr(web, "get_json", lambda url, **p: {"count": 99, "next": "more", "results": [filing(p["page"])]})
    result = lobbying.collect(CONTEXT)
    assert len(result.records) == lobbying.MAX_PAGES
    assert "79 filings not read" in result.errors[0]


# ── Legislature ──────────────────────────────────────────────────────────────

def leg_signal(domain, **meta):
    return SimpleNamespace(
        signal_id="leg-1", source="olis", url="https://olis.example/HB1", text="Last action 2026-09-28.",
        published_at=datetime(2026, 9, 28, tzinfo=timezone.utc),
        metadata={"domain": domain, "bill": "HB 1", "title": "Meetings", "sponsor": "", "state": "OR",
                  "status": "vetoed", **meta})


def test_an_edited_row_is_not_reported_as_something_that_happened_that_day():
    record = legislature.to_record(leg_signal("state_leg.or.measure"))
    assert record.occurred_at is None
    assert record.facts["record_edited"] == "2026-09-28" and record.facts["status"] == "vetoed"
    assert "Last action" not in json.dumps(record.to_envelope())


def test_an_oregon_bill_stays_one_record_when_its_row_is_edited():
    first, later = leg_signal("state_leg.or.measure"), leg_signal("state_leg.or.measure")
    later.signal_id = "leg-2"
    assert legislature.to_record(first).record_id == legislature.to_record(later).record_id


def test_a_committee_meeting_keeps_its_date():
    record = legislature.to_record(leg_signal("state_leg.or.interim_committee", sponsor="Blue Economy"))
    assert record.kind == "committee_meeting" and record.occurred_at.startswith("2026-09-28")


@pytest.mark.parametrize("key", ["", "set"])
def test_other_states_are_asked_only_with_a_key(monkeypatch, key):
    asked = {}
    monkeypatch.setenv("OPENSTATES_API_KEY", key)
    monkeypatch.setattr(legislature, "collect_candidates",
                        lambda **kw: asked.update(kw) or ([], {"counts": {"dropped_stale": 3}, "errors": []}))
    assert legislature.collect(CONTEXT).skipped == {"stale": 3}
    assert ("state_fetch" in asked) is (key == "")


# ── Congress: House trade reports ────────────────────────────────────────────

def house_zip(year):
    row = ("<Member><Prefix>Hon.</Prefix><Last>Person</Last><First>Test</First><Suffix/><FilingType>{0}</FilingType>"
           "<StateDst>OR01</StateDst><Year>{1}</Year><FilingDate>{2}</FilingDate><DocID>{3}</DocID></Member>")
    xml = "".join([row.format("P", year, "12/10/2026", "1"), row.format("C", year, "12/10/2026", "2"),
                   row.format("P", year, "4/15/2026", "3")])
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(f"{year}FD.xml", f"<FinancialDisclosure>{xml}</FinancialDisclosure>")
    return SimpleNamespace(content=data.getvalue())


def test_house_reports_work_when_both_trade_sites_fail(monkeypatch):
    monkeypatch.setattr(congress, "collect_trades", lambda: TradeCollection(errors=["quiver: no key"]))
    monkeypatch.setattr(web, "get", lambda url: house_zip(2026))
    result = congress.collect(CONTEXT)
    [record] = result.records      # not the annual form, and not the report from April
    assert record.key == "house-1" and record.kind == "trade_report"
    assert record.source_url.endswith("/ptr-pdfs/2026/1.pdf")
    assert result.source == "house_clerk" and result.errors == ["quiver: no key"]


def test_a_dead_house_index_is_reported(monkeypatch):
    def down(url):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(congress, "collect_trades", lambda: TradeCollection(errors=["quiver: no key"]))
    monkeypatch.setattr(web, "get", down)
    assert congress.collect(CONTEXT).errors == ["quiver: no key", "house_clerk: ConnectionError: down"]


# ── Fetching ─────────────────────────────────────────────────────────────────

def test_a_page_that_is_not_a_feed_is_an_error(monkeypatch):
    monkeypatch.setattr(web, "get", lambda url: SimpleNamespace(content=b"<html><p>Blocked & sorry"))
    with pytest.raises(ValueError, match="not a readable feed"):
        web.get_entries("https://example.com")


def test_dates_that_are_not_dates_are_left_empty():
    assert web.day_iso("") is None
    assert web.day_iso("4/15/2026", "%m/%d/%Y") == "2026-04-15T00:00:00+00:00"
