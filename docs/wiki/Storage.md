# [Storage]

## [Dual Write]

Every store writes append-only JSONL. `cls_db.dual_write` also writes SQLite so the two stay
in step. API routers read through the repository layer, not raw DB queries.

| Store | Default path |
|-------|-------------|
| Intelligence records | `spec1_intelligence.jsonl` (`SPEC1_STORE_PATH`) |
| Legislative desk records | `spec1_legislative.jsonl` |
| SQLite | `spec1.db` (`SPEC1_DB_PATH`) |
| Leg-Jud desk view | `leg_jud_briefs.jsonl` (`SPEC1_LEG_JUD_PATH`) |
| Verdicts | `verdicts.jsonl` |
| Research dossiers | `research/dossiers/` |
| LLM call log | `logs/llm_fallback.jsonl` |
| X thread publish log | `cls_db.publish_log` (idempotency, keyed by `run_id`) |

## [SQLite Schema]

`db/migrations/`, applied by `cls_db.migrate`:

| # | Migration | Adds |
|---|-----------|------|
| 001 | harvest_layer | `harvest_runs`, `harvest_records` |
| 002 | parse_score_layer | `parsed_signals`, `scored_signals`, `score_rejects` |
| 003 | investigate_verify | `investigations`, `outcomes`, `verification_log` |
| 004 | political_signals | `political_signals` |
| 005 | analyze_store | `intelligence_records`, `intelligence_store_log` |
| 006 | leads_briefs | `leads`, `world_state_briefs`, `psycheops_columns` |
| 007 | archive | `archive` |
| 008 | analyst_loop | `analyst_cases`, `analyst_outputs`, `audit_results`, `analyst_verdicts` |
| 009 | missing_tables | `signals`, `briefs`, `psyop_scores`, `verdicts`, `congress_records`, `fara_records`, `intel_records`, `osint_records` |
| 010 | record_excerpt_reasoning | excerpt and reasoning columns |
| 011 | analysis_tier | `analysis_tier` |
| 012 | record_provenance | record provenance |
| 013 | analysis_provenance | analysis provenance |

Legislative desk fields (`desk`, `domain`, `composite_confidence`, `metadata`, …) are in the
JSONL only; `intelligence_records` has no columns for them.

## [Tools]

```bash
# JSONL → SQLite, insert-only, then a parity check
PYTHONPATH=src python -m spec1_core.tools.backfill_jsonl_to_db --jsonl spec1_intelligence.jsonl --table intelligence_records --pk record_id --db spec1.db --missing-only
PYTHONPATH=src python -m spec1_core.tools.backfill_jsonl_to_db --jsonl spec1_intelligence.jsonl --table intelligence_records --db spec1.db --verify
```

Also in `spec1_core/tools/`: `dedup_store.py` and `export_record_pack.py`. In `scripts/`:
`restore_from_data_branch.py`, `backfill_tier3_stamps.py`, `harvest_index.py`, and the
historical `restore_stores.py`.

To get the stores back from the data branch, run `git fetch origin data`, then
`python scripts/restore_from_data_branch.py`. It writes `spec1_intelligence.jsonl` and
`spec1.db` into a new `restored_<UTC time>/` directory (or `--out-dir`), checks that the
JSONL parses and the database passes `PRAGMA integrity_check`, and prints the counts. It
refuses if a target exists, or if the output directory is the repo root, so it never
replaces a live store. Moving a restored store into service is a separate step:
stop the writer, move the live file aside, then move the restored one in.
`restore_stores.py` was a one-time recovery from git history. It now refuses to run when
either store exists.

## [The data Branch]

An orphan branch written only by `run-cycle.yml`. It holds the daily state: stores, DB,
`data/`, `briefs/`, `logs/` and `publications/`. Each Action restores from it, runs triage and
commits back. The JSONL predates the DB (first migration 2026-10-09), which is why the
Action backfills missing rows on every run.
