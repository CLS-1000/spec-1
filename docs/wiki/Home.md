# [SPEC-1 Wiki]

Written from the code on `develop` at `2efca8a` (PR #239, 2026-12-12), package version `0.8.0`.
The code is the source of truth. Where a README or `CLAUDE.md` says something different,
see [[Doc Drift]](Doc-Drift.md).

## [What SPEC-1 Is]

[SPEC-1] is the OSINT engine of the [CLS-1000] family. It harvests open sources, scores
every item through four gates, classifies what passes, stamps each record with how it was
classified (`llm_verified` or `rule_based`), and writes everything to JSONL and SQLite. It
then hands the operator a brief, leads and evidence to work from.

It does not publish to the public site. The [Notitia Civica] newsroom (Penfield Desk) is
the sole publisher; [SPEC-1] stops at ingestion, scoring, triage and the brief.

## [Pages]

| Page | What it covers |
|------|----------------|
| [[Architecture]](Architecture.md) | Packages, the seven-step cycle, data flow |
| [[Running the Cycle]](Running-the-Cycle.md) | `cycle` flags, desks, triage-only, the daily Action |
| [[Sources and Adapters]](Sources-and-Adapters.md) | RSS feeds, `cls_osint` adapters, [titan] sources and watch list |
| [[Scoring and Gates]](Scoring-and-Gates.md) | The four gates, thresholds, composite and confidence math |
| [[LLM Layer and Analysis Tiers]](LLM-Layer-and-Analysis-Tiers.md) | Models, routing, licensing block, `analysis_tier` |
| [[Briefs and the Publish Guard]](Briefs-and-Publish-Guard.md) | Brief generation, sidecars, Narrative Desk, handoff |
| [[Desks and Modules]](Desks-and-Modules.md) | [titan], Leg-Jud, [cls_congress], [cls_civica], Research Mode, analyst loop, verdicts, calibration, psyop |
| [[Storage]](Storage.md) | JSONL stores, SQLite, migrations, the `data` branch |
| [[API, MCP and UI]](API-MCP-UI.md) | Every HTTP route, the 17 MCP tools, the desk pages |
| [[Operations]](Operations.md) | Install, `make` targets, environment, tests, branch rules |
| [[Doc Drift]](Doc-Drift.md) | Where the docs and the code disagree today |

## [Ground Rules That Shape the Code]

- Nothing `rule_based` is ever published. Only `llm_verified` records and briefs pass the guard.
- GitHub Actions runs triage only. It has no model, so it never writes analysis or a brief.
- Calibration is descriptive. It reports drift; a human changes thresholds.
- `src/spec1_core/core/` (including `core/prompts/*.md`) is frozen: import from it, don't edit it without approval.
- Canonical label strings live in `src/spec1_labels.py`; nothing hard-codes them.
- Agent work goes on `claude/*` or `agent/*` branches and lands by PR into `develop`.
