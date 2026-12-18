# [Architecture]

## [The Seven-Step Cycle]

`spec1_core.app.cycle.run_cycle()` is the standard desk. Each step prints `[n/7]`.

| Step | Module | Output |
|------|--------|--------|
| 1. Harvest | `spec1_core.signal.harvester.harvest_all()` | `Signal[]` from `DEFAULT_FEEDS` |
| 2. Parse | `spec1_core.signal.parser` | `ParsedSignal[]` (clean text, keywords, entities, word count) |
| 3. Score | `spec1_core.signal.scorer.evaluate_gates()` | `Opportunity[]`: only items that pass all four gates |
| 4. Investigate | `spec1_core.investigation.generator` | `Investigation[]` (hypothesis, queries, analyst leads) |
| 5. Verify | `spec1_core.investigation.verifier` | `Outcome[]` with `classification`, `confidence`, `analysis_tier` |
| 6. Analyze | `spec1_core.intelligence.analyzer.analyze()` | `IntelligenceRecord[]` with blended confidence |
| 7. Store | `spec1_core.intelligence.store` + `cls_db` | `spec1_intelligence.jsonl` + `spec1.db` |

After step 7, a full run (not triage-only) writes the brief and its `.meta.json` sidecar,
the Claude handoff file, leads, psyop scores and the publication PDF.

Failure-first behavior: a feed error is logged and skipped; a model failure falls through
to the rules; the cycle returns a stats dict and does not crash.

With `skip_seen` (default), a `signal_id` already in the store, or repeated in the same
harvest, is not scored or stored again. Parsing and psyop scoring still see the whole
harvest so cross-outlet clustering is not affected.

## [Package Map]

```
src/
├── spec1_core/        the pipeline: schemas, frozen core + prompts, signal, investigation,
│                      intelligence, analysts, briefing, llm, config, congressional, psyop,
│                      workspace, tools, app (cycle + legislative desk), api (legacy)
├── spec1_api/         FastAPI app: routers, scheduler, webhooks, metrics, auth
├── spec1_labels.py    canonical label strings
├── cls_osint/         source registry, feed fetcher, adapters (FARA, Congress, narrative,
│                      judicial, state legislative, PDX 911, quant, verifier)
├── cls_world_brief/   world brief producer/formatter/store
├── cls_leads/         leads generator/formatter/store
├── cls_psyop/         psyop patterns, scorer, evidence
├── cls_verdicts/      human verdicts (append-only)
├── cls_calibration/   drift reports and descriptive proposals
├── cls_db/            SQLite, repository, dual write, migrations, publish log
├── cls_leg_jud/       Legislative & Judicial Desk
├── cls_research/      Research Mode (topic dossiers)
├── cls_analyst_loop/  lead → case → output → audit → verdict
├── cls_founder_brain/ deterministic decision engine (no model)
├── cls_congress/      federal counterpart to titan (members, bills, affiliations, anomalies)
├── cls_civica/        [Notitia Civica] "Oregon Legislature, Verified" site builder
├── titan/             Portland Metro Intelligence (formerly cls_pdx1)
└── agent/             small Ollama tool-calling controller (llama3.1)
```

## [Data Flow]

```
RSS feeds ──► harvest ──► parse ──► 4 gates ──► investigate ──► verify ──► analyze ──► store
                                       │                          │                     │
                             blocked items logged        model or Tier 3 rules    JSONL + SQLite
                             with every gate value       → analysis_tier                 │
                                                                                         ▼
                        brief (+ .meta.json) · handoff · leads · psyop · PDF · API · MCP
                                                                                         │
                                                       data branch (Actions) ──► newsroom intake
```

The Legislative Desk follows the same verify/analyze/store path but replaces harvest and the
gates with OLIS and OpenStates candidates. See [[Running the Cycle]](Running-the-Cycle.md).

## [Core Records]

| Model | Where | Key fields |
|-------|-------|-----------|
| `Signal` | `spec1_core.schemas.models` | source, url, title, text, published_at, velocity, metadata |
| `Opportunity` | same | gate results, composite score, priority |
| `Outcome` | same | classification, confidence, verified, reasoning, `analysis_tier` |
| `IntelligenceRecord` | same | `record_id` (`rec-…`), pattern, classification, confidence (max 0.99), source_weight, analyst_weight |

Classifications: `CORROBORATED`, `ESCALATE`, `INVESTIGATE`, `MONITOR`, `CONFLICTED`, `ARCHIVE`.
