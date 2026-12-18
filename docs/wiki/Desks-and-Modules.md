# [Desks and Modules]

## [titan: Portland Metro Intelligence]

`src/titan/` (renamed from `cls_pdx1` on 2026-11-01). Not the separate `CLS-1000/pdx-1i` repo.
Covers the bi-state metro: Multnomah, Washington, Clackamas and Clark (WA) counties.

- **Models** (Pydantic v2): `Official`, `Affiliation`, `Bill`, `Signal`, `Anomaly`, `Issue`.
  `ConfidenceTier`: HARD_RECORD 1 · REPORTED 2 · INFERRED 3. `EdgeType`: donation, board seat,
  contract, lobbying, employment, co-mention, endorsement, family tie.
- **Gates** (`gates.py`): provenance (must have an HTTP(S) source), append-only, time bounding,
  tier corroboration (sources needed: HARD_RECORD 1, REPORTED 2, INFERRED 10), anomaly
  publication (TIER_1 or TIER_2), freshness (180 days).
- **Anomalies** (`anomaly.py`): `RollingBaseline`; TIER_1 ≥3σ, TIER_2 ≥2σ.
- **Triggers** (`triggers.py`): a TIER_1 anomaly auto-triggers an issue regardless of weight.
- **Neutrality** (`neutrality/`): tone, attribution and section checks.
- **Publication** (`publication/`): Metro Citizens Brief (Markdown + PDF), builder, diagram.
- **Demo**: `titan/demos/metro_president_vacancy`.

## [Legislative & Judicial Desk (Leg-Jud)]

`src/cls_leg_jud/` plus `spec1_core.app.legislative_desk`. Run with `--desk legislative`.
`LegJudBrief` sections: executive summary, federal members, federal lobbying, judicial,
state legislature, stated purpose vs. beneficiary, geopolitical context, story leads.
`SECTION_TITLES` strings are fixed; the PDF and X publisher depend on them.
Desk records carry `desk="legislative"` and a `domain` such as `state_leg.or.measure`; those
extra fields are in the JSONL only.

## [cls_congress]

`src/cls_congress/`: the federal counterpart of [titan] with the same shape: `Member`,
`MemberRegistry`, `Chamber`, `Bill`, `Affiliation`, `Anomaly`, gates, triggers, neutrality,
publication. Its router is served through `spec1_api/routers/congress_brief.py`.

## [cls_civica: Oregon Legislature, Verified]

`src/cls_civica/` (v0.1.0, MVP). Joins three [CLS-1000] projects into the public
[Notitia Civica] verification site:

- **proc_track** replays each bill's official action history and fails closed on any step it
  can't explain.
- **[SPEC-1]** turns each replay into a plain-language card.
- **Gatepost** records each card as a sourced finding, runs the publication gate and seals the
  chain with an Ed25519 key (`gpcanon`, vendored). Anyone can verify offline with `bin/verify.py`.

```bash
PYTHONPATH=src python -m cls_civica build --help
```

## [Research Mode]

`src/cls_research/`. Analyst-defined topics (`TopicProfile`: keywords, entities, aliases,
sub-questions) → collected signals → versioned dossier (`DRAFT`/`FINAL`). No model, no gates.

```bash
PYTHONPATH=src python -m spec1_core.tools.run_research --list-topics
PYTHONPATH=src python -m spec1_core.tools.run_research --topic research/topics/<topic>.json
```

Directories: `SPEC1_RESEARCH_TOPICS_DIR` (default `research/topics`),
`SPEC1_RESEARCH_DOSSIERS_DIR` (default `research/dossiers`).

## [Leads and the Analyst Loop]

`cls_leads` derives `Lead` objects (title, summary, priority, source records) from intelligence
records. `cls_analyst_loop` tracks a lead through custody: case → analyst output → LLM audit →
verdict.

```bash
PYTHONPATH=src python -m cls_analyst_loop new-case --lead-id <id> --analyst-id <id>
PYTHONPATH=src python -m cls_analyst_loop list-cases
PYTHONPATH=src python -m cls_analyst_loop show --case-id <case-id>
```

## [Verdicts and Calibration]

- `cls_verdicts`: human ground truth per record: `correct`, `incorrect`, `partial`, `unclear`.
  Append-only; several per record allowed.
- `cls_calibration`: scores verdicts (correct 1.0, partial 0.5, incorrect 0.0, unclear
  excluded), buckets accuracy by confidence, source weight and analyst weight, and writes
  descriptive proposals. It never changes a threshold.

```bash
make calibration
```

## [Psyop Detection]

`cls_psyop`: pattern library, scorer, evidence and store; wrapped by `spec1_core.psyop`.

```bash
make psyop
```

## [Other Packages]

- `cls_founder_brain`: deterministic four-layer decision engine (pattern → conviction → fire
  triage IGNORE/DELEGATE/ATTACK → decision). No model.
- `spec1_core.workspace`: persistent investigation case files and researcher CLI.
- `src/agent/`: a small Ollama tool-calling controller (`llama3.1`), separate from the cycle.
