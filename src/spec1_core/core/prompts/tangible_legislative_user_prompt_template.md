CYCLE: {run_id}
COMPLETED: {timestamp}
SIGNALS HARVESTED: {signal_count}
OPPORTUNITIES SCORED: {opportunity_count}
RECORDS WRITTEN: {record_count}

On this desk the four gates (Credibility, Volume, Velocity, Novelty) are scored
and stored but not enforced. Where a record line shows "gates=", those are the
gates it cleared; otherwise do not say it cleared any.

How to read a record line:
- Elevated means one thing: the check returned CORROBORATED or ESCALATE. Only the
  signals listed under ELEVATED SIGNALS are elevated. A standard signal may stand
  as its own development under its own classification; do not call it elevated.
- check_confidence is how sure the check is of its classification, not how likely
  the story is to be true. It is the number to print, as "check confidence".
- blended_score mixes in source and analyst weights, and gate_score is how strongly
  the item cleared the gates. Both are for ordering. Do not print them.
- Excerpt is the opening of the item's feed text, 600 characters at most. It is not
  the full article, which you have not read. Never say or imply that an article,
  a source or an official lacks something, gave no response or has no evidence
  because the excerpt does not show it. If a gap matters, write "not in the excerpt
  SPEC-1 holds" and tell the reader to open the link.
- published is when the item ran, not when its events happened. Date an event only
  from the excerpt. If the excerpt gives no date, do not present the event as new.
- Do not explain the scores or counts to the reader.

ELEVATED SIGNALS ({elevated_count}):
{elevated_records}

STANDARD SIGNALS — TOP 10, ORDERED BY CLASSIFICATION, THEN SCORE:
{standard_records}

Signals with domain prefixes congress.*, fara.*, judicial.*, state_leg.* are the
primary inputs for this desk. Records with a blended_score (or, where there is
none, a check_confidence) at or below 0.40 are excluded from analysis. Cite
run_id as an 8-character short hash. Records older than 72 hours are excluded
unless flagged as ongoing.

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

The 48-hour window runs from {window_start} to {window_end} PT. Under "Next 48
hours", put only events dated inside it; a date with no time counts as inside if
it is on or before the last day. Put later dates under "7-day outlook". The
Executive Summary and the boxes must agree on which side of the window a date falls.

Write the Executive Summary last, from the finished developments and leads, so
that nothing in it is missing below. It opens on the news, not on this run.

Use only the sources, check confidence numbers and gates given above.
