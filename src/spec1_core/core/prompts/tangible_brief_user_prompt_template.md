CYCLE: {run_id}
COMPLETED: {timestamp}
SIGNALS HARVESTED: {signal_count}
OPPORTUNITIES SCORED: {opportunity_count}
RECORDS WRITTEN: {record_count}
DOMAIN SPLIT: Geopolitics {geo_count} · Cyber/Info Ops {cyber_count}

Every record below came through the cycle's four gates (Credibility, Volume,
Velocity, Novelty). Where a record line shows "gates=", those are the gates it
cleared.

ELEVATED SIGNALS ({elevated_count}):
{elevated_records}

STANDARD SIGNALS — TOP 10 BY CONFIDENCE:
{standard_records}

OFFICIAL RECORD LANES — FACTS, NOT ANALYSIS:
These come from SPEC-1's other lanes: stock trades reported by members of
Congress, federal and Oregon bills, court opinions, foreign agent and
lobbying registrations, software flaws CISA says attackers are using, moves
on the market watchlist, and Portland and Oregon history. No model checked
them and they did not go through the four gates, so they carry no confidence
score. Where a lane record bears on a development, cite it inside that
development by its record source and date. A lane record with no signal
behind it may stand as its own development under its REGION / DOMAIN,
attributed as "official record · no gate score", and may carry a LEAD. A lane
marked partial or failed was not fully reached this run; say so if you rely
on it. Leave out a lane with nothing new.

{lane_records}

PSYOP PATTERN MEASUREMENT (RULE-BASED, DESCRIPTIVE):
{psyop_measurement}
A pattern firing is a measurement, not a finding that an influence operation
exists. Report it only as a measurement; a human makes that call.

Write today's Tangible from these records and lanes, in the exact layout the system
prompt sets: masthead, metadata strip, Executive Summary, Priority
Developments with a trajectory box each, and Story Leads.

Masthead:
  [W O R L D   S T A T E   B R I E F]
  GEOPOLITICAL INTELLIGENCE · DAILY ANALYSIS

Metadata strip values for this issue:
  Date/Time (PT): {date_long} · {time_pt} PT
  Active Domains: {active_domains}
  Issue/Run ID: ISSUE {issue_number} · RUN {run_id}

Use only the sources, confidence scores and gates given above.
If no signal is elevated, Priority Developments reads:
"No signals cleared the elevated threshold this cycle." Do not pad.
