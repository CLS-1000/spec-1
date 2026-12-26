# @domain:   intelligence
# @module:   lanes_foreign_agents
# @loc:      gh_main
# @status:   testing
# @depends:  requests

"""Foreign agents lane: people and firms newly registered under FARA, and who they work for.

From the Justice Department's own FARA service. One record per registration; it
updates when a new foreign principal appears. Street addresses are not kept.
Registering is what the law asks for. It is not a finding of wrongdoing.
"""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

import requests

from spec1_lanes import web
from spec1_lanes.record import LaneRecord
from spec1_lanes.types import LaneContext, LaneResult

LANE = "foreign_agents"
API = "https://efile.fara.gov/api/v1"
WINDOW = timedelta(days=28)
PAUSE = 5.0         # seconds between calls: the service limits how often it may be asked
SLOW_DOWN = 20.0


def collect(context: LaneContext) -> LaneResult:
    end = web.now()
    found = rows(web.get_json(f"{API}/Registrants/json/New", **{
        "from": (end - WINDOW).strftime("%m-%d-%Y"), "to": end.strftime("%m-%d-%Y")}))
    result = LaneResult(fetched=len(found), source="doj_fara")
    for registrant in found:
        number = registrant["REGISTRATION_x0020_NUMBER"]
        time.sleep(PAUSE)
        try:
            documents = documents_for(number)
        except Exception as exc:
            # Storing it without its principals would look like an update next time.
            result.errors.append(f"registration {number}: {type(exc).__name__}: {exc}")
            continue
        result.records.append(to_record(registrant, documents))
    return result


def documents_for(number: Any) -> list[dict[str, Any]]:
    """A registration's documents. Asked to slow down, it waits once and tries again."""
    url = f"{API}/RegDocs/json/{number}"
    try:
        return rows(web.get_json(url))
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code != 429:
            raise
    time.sleep(SLOW_DOWN)
    return rows(web.get_json(url))


def rows(answer: Any) -> list[dict[str, Any]]:
    """The service sends a list for many rows, a bare object for one and nothing for none."""
    found = ((answer or {}).get("ROWSET") or {}).get("ROW") or []
    return [found] if isinstance(found, dict) else list(found)


def to_record(registrant: dict[str, Any], documents: list[dict[str, Any]]) -> LaneRecord:
    number, name = registrant["REGISTRATION_x0020_NUMBER"], str(registrant["NAME"]).strip()
    principals = sorted({
        (str(d.get("FOREIGN_PRINCIPAL_NAME") or "").strip(), str(d.get("FOREIGN_PRINCIPAL_COUNTRY") or "").strip())
        for d in documents if str(d.get("FOREIGN_PRINCIPAL_NAME") or "").strip()
    })
    statement = next((d["URL"] for d in documents
                      if d.get("DOCUMENT_TYPE") == "Registration Statement" and d.get("URL")), "")
    working_for = f" for {'; '.join(p for p, _ in principals)}" if principals else ""
    return LaneRecord(
        lane=LANE, key=str(number), kind="registration", title=f"{name} registered{working_for}"[:300],
        source="doj_fara", source_url=statement or "https://efile.fara.gov/ords/fara/f?p=1235:10",
        occurred_at=web.day_iso(str(registrant["REGISTRATION_x0020_DATE"])[:10]),
        entities=[{"type": "registrant", "name": name},
                  *({"type": "foreign_principal", "name": p} for p, _ in principals)],
        facts={"registration_number": number,
               "foreign_principals": [{"name": p, "country": c} for p, c in principals]},
    )
