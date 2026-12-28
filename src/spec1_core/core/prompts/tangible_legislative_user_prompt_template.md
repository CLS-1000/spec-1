CYCLE: {run_id}
COMPLETED: {timestamp}
SIGNALS HARVESTED: {signal_count}
OPPORTUNITIES SCORED: {opportunity_count}
RECORDS WRITTEN: {record_count}

On this desk the four gates (Credibility, Volume, Velocity, Novelty) are scored
and stored but not enforced. Where a record line shows "gates=", those are the
gates it cleared; otherwise do not say it cleared any.

ELEVATED SIGNALS ({elevated_count}):
{elevated_records}

STANDARD SIGNALS — TOP 10 BY CONFIDENCE:
{standard_records}

Signals with domain prefixes congress.*, fara.*, judicial.*, state_leg.* are the
primary inputs for this desk. Records with confidence at or below 0.40 are
excluded from analysis. Cite run_id as an 8-character short hash. Records older
than 72 hours are excluded unless flagged as ongoing.

Write today's LEGISLATIVE & JUDICIAL DESK Tangible from these records, in the
exact layout the system prompt sets: masthead, metadata strip, Executive
Summary, Priority Developments grouped by chamber / bill, court / case or
registrant / filing with a trajectory box each, and Story Leads.

Masthead:
  [W O R L D   S T A T E   B R I E F]
  LEGISLATIVE & JUDICIAL DESK · DAILY ANALYSIS

Metadata strip values for this issue:
  Date/Time (PT): {date_long} · {time_pt} PT
  Active Domains: Legislative · Judicial
  Issue/Run ID: ISSUE {issue_number} · RUN {run_id}

Use only the sources, confidence scores and gates given above.
