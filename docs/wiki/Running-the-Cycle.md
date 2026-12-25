# [Running the Cycle]

## [Command]

```bash
PYTHONPATH=src python -m spec1_core.app.cycle [flags]
```

| Flag | Default | Meaning |
|------|---------|---------|
| `--store PATH` | resolved store | JSONL store (legislative desk defaults to `spec1_legislative.jsonl`) |
| `--desk {standard,legislative}` | `standard` | Which desk runs |
| `--since-days N` | 90 (legislative) | Lookback window for the legislative desk |
| `--env LABEL` | `production` | Environment label on records |
| `--timeout SEC` | 15 | Feed fetch timeout |
| `--max-signals N` | none (legislative: 25) | Cap on signals processed |
| `--reprocess-seen` | off | Score and store signals already in the store |
| `--triage-only` | off | No model: harvest, gates, Tier 3 rules only |

`SPEC1_TRIAGE_ONLY=true` is the same as `--triage-only`.

## [Modes]

**Full** (`make cycle`), on the Kali/WSL box with Ollama running. Verifier uses the model;
the brief, handoff, leads, psyop and PDF are written.

```bash
make cycle
```

**Triage-only** (`make triage`). Harvest, parse, four gates, Tier 3 rules. Every record is
stamped `rule_based`. No brief, handoff, PDF or case research.

```bash
make triage
```

**Legislative desk.** OLIS measures, OLIS interim committee meetings and agendas, plus
OpenStates/LegiScan when `OPENSTATES_API_KEY` is set (Oregon only without it).
Candidates come from `cls_leg_jud.bridge.collect_candidates()`; synthetic samples are dropped.
The four gates are evaluated and stored with `bypassed: true` but not enforced. A window
(`--since-days`, plus 14 days of upcoming hearings) and a cap (`--max-signals`) replace them;
priority comes from bill status. Writes `briefs/spec1_legislative_<date>.md` and
`leg_jud_briefs.jsonl`.

```bash
PYTHONPATH=src python -m spec1_core.app.cycle --desk legislative --since-days 90 --max-signals 25
```

## [The Daily GitHub Action]

`.github/workflows/run-cycle.yml`, cron `0 13 * * *` (06:00 PDT / 05:00 PST):

1. Restore state from the orphan `data` branch (stores, DB, past publications).
2. Run `cycle --store spec1_intelligence.jsonl --env production --timeout 15 --triage-only`.
3. Backfill JSONL records missing from SQLite (`backfill_jsonl_to_db --missing-only`), then a parity check that never fails the run.
4. Run the congress and history lanes. A lane that fails shows as a warning and never stops the commit.
5. Commit `spec1_intelligence.jsonl`, `spec1.db`, `data/`, `briefs/`, `logs/` and publications to `data` as `data: cycle <run_id> <timestamp>`.

The run ID comes from the run's own log, not the store tail, so a run where every signal was
already seen still commits under its own ID.

Other workflows: `python-package.yml` (tests + lint) and `install-gate.yml`.

## [What Comes Out]

| File | Written by |
|------|-----------|
| `spec1_intelligence.jsonl`, `spec1.db` | every run |
| `briefs/spec1_brief_<date>.md` + `.meta.json` | full run |
| `briefs/spec1_handoff_<date>.md` (+ `_latest`) | full run: the run's prompts to paste into Claude by hand |
| `logs/llm_fallback.jsonl` | every model call |
| `generated/briefs/` publication PDFs | full run |
