# @domain:   intelligence
# @module:   adapters_pdx911
# @loc:      gh_main
# @status:   stable
# @depends:  cls_db, spec1_core

"""Portland 911 incidents adapter.

Fetches the live KML feed from PortlandMaps and parses it into Pdx911Record instances.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Iterator, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

from cls_osint.schemas import OSINTRecord, Pdx911Record

FEED_URL = "https://www.portlandmaps.com/scripts/911incidents-kml_link.cfm"
TIMEOUT = 15
# PortlandMaps prints incident times in Portland local time (Pacific).
_LOCAL_TZ = ZoneInfo("America/Los_Angeles")

logger = logging.getLogger("spec1.osint.pdx911")
_KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}

_HEADERS = {
    "User-Agent": "spec1-engine/0.3 (research; contact: research@spec1.io)",
}

_TIMESTAMP_RE = re.compile(
    r"[A-Za-z]+,\s[A-Za-z]+\s\d+,\s\d{4}\s\d+:\d+\s[A-Z]{2}"
)
# "[Portland Police #PP24001234]", "[Multnomah County Sheriff #SO24...]",
# "[Portland Fire #RP24...]" — any agency name, then " #", then the case id.
_CASE_RE = re.compile(r"\[([^\[\]#]+?)\s+#([^\]]+)\]")


def _parse_timestamp(desc: str) -> Optional[datetime]:
    m = _TIMESTAMP_RE.search(desc)
    if not m:
        return None
    try:
        dt = datetime.strptime(m.group(0), "%A, %B %d, %Y %I:%M %p")
        return dt.replace(tzinfo=_LOCAL_TZ).astimezone(timezone.utc)
    except ValueError:
        return None


def _parse_agency_case(desc: str) -> Tuple[str, Optional[str]]:
    m = _CASE_RE.search(desc)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "Unknown Agency", None


def _parse_coords(coord_el) -> Tuple[Optional[float], Optional[float]]:
    if coord_el is None or not coord_el.text:
        return None, None
    parts = [c.strip() for c in coord_el.text.strip().split(",")]
    if len(parts) < 2:
        return None, None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None, None


def fetch_incidents(url: str = FEED_URL, timeout: int = TIMEOUT) -> list[Pdx911Record]:
    """Fetch and parse the Portland 911 KML feed.

    Returns [] (and logs a warning) on an XML parse error. HTTP and network
    errors are raised to the caller.
    """
    resp = requests.get(url, headers=_HEADERS, timeout=timeout)
    resp.raise_for_status()

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        logger.warning("pdx911: could not parse KML feed: %s", exc)
        return []

    records: list[Pdx911Record] = []
    for placemark in root.findall(".//kml:Placemark", _KML_NS):
        raw_title = placemark.find("kml:name", _KML_NS)
        raw_desc = placemark.find("kml:description", _KML_NS)
        coord_el = placemark.find(".//kml:coordinates", _KML_NS)

        title = raw_title.text.strip() if raw_title is not None else "UNKNOWN"
        desc = raw_desc.text.strip() if raw_desc is not None else ""

        incident_type = "UNKNOWN"
        location = "UNKNOWN"
        if " at " in title:
            left, right = title.split(" at ", 1)
            incident_type = left.strip()
            location = right.replace(", PORT", "").replace(", GRSM", "").strip()

        agency, case_id = _parse_agency_case(desc)
        timestamp = _parse_timestamp(desc)
        longitude, latitude = _parse_coords(coord_el)

        records.append(
            Pdx911Record(
                record_id=Pdx911Record.make_id(case_id, incident_type, location),
                case_id=case_id,
                agency=agency,
                incident_type=incident_type,
                location_block=location,
                timestamp=timestamp,
                longitude=longitude,
                latitude=latitude,
                metadata={"source_title": title, "raw_desc": desc[:500]},
            )
        )

    return records


def collect_with_error(timeout: int = TIMEOUT) -> Tuple[list[Pdx911Record], Optional[str]]:
    """Collect incidents and report any failure.

    Returns ``(records, error)``. ``error`` is None on success, or a short
    "ExceptionType: message" string when the fetch failed (records is then []).
    Failures are logged at WARNING.
    """
    try:
        return fetch_incidents(timeout=timeout), None
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        logger.warning("pdx911: fetch failed: %s", error)
        return [], error


def collect(timeout: int = TIMEOUT) -> list[Pdx911Record]:
    """Main entry point — returns [] on any network or parse failure (logged)."""
    records, _error = collect_with_error(timeout=timeout)
    return records


def iter_records(timeout: int = TIMEOUT) -> Iterator[OSINTRecord]:
    """Yield OSINTRecord instances from the live Portland 911 feed."""
    for record in collect(timeout=timeout):
        yield record.to_osint_record()
