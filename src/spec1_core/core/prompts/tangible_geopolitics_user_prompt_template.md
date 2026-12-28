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

PSYOP / NARRATIVE DETECTION:
psyop_classification: {psyop_classification}
psyop_score: {psyop_score}
patterns_fired: {psyop_patterns_fired}

Evidence chains ({evidence_count}):
{evidence_chains}

Write today's GEOPOLITICS & POLICY DESK Tangible from these records, in the
exact layout the system prompt sets: masthead, metadata strip, Executive
Summary, Priority Developments with a trajectory box each, and Story Leads.

Masthead:
  [W O R L D   S T A T E   B R I E F]
  GEOPOLITICS & POLICY DESK · DAILY ANALYSIS

Metadata strip values for this issue:
  Date/Time (PT): {date_long} · {time_pt} PT
  Active Domains: {active_domains}
  Issue/Run ID: ISSUE {issue_number} · RUN {run_id}

Use only the sources, confidence scores and gates given above.
If no signal is elevated, Priority Developments reads:
"No signals cleared the elevated threshold this cycle." Do not pad.
