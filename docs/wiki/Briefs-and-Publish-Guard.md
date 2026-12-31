# [Briefs and the Publish Guard]

## [How a Brief Is Written]

`spec1_core.briefing.generator.generate_brief(records, cycle_stats, mode)`:

1. **Local model**: `LocalTier3Client().chat()` with the system and user prompts built from
   `core/prompts/*.md` (default `llama3.2:3b`).
2. **Claude**: only if `ANTHROPIC_API_KEY` is set; uses the writer model (`claude-sonnet-5-5`).
3. **Rule-based fallback**: `_fallback_brief()` with the reason it fell back.

`cycle_stats["brief_backend"]` records `local` or `claude`; the fallback sets
`brief_fallback`. A reply under the content floor counts as a failed generation.

`mode="legislative"` uses the legislative prompts and the `spec1_legislative_` file prefix.

## [The Handoff (Claude by Hand)]

`handoff_doc()` puts the exact system and user prompts into
`briefs/spec1_handoff_<date>.md` (and `_latest`). Paste it into Claude in chat to write the
brief by hand, with no API key. Then mark it:

```bash
PYTHONPATH=src python -m spec1_core.briefing.writer --mark-hand-written briefs/spec1_brief_<date>.md
```

A hand-written brief is publishable only if the records behind it are `llm_verified`.

## [Sidecars]

Every brief gets `<brief>.meta.json` with `records_tier`, `brief_source` and `analysis_tier`.
It also lists `summary_problems`: a missing executive summary, a missing line in it, or a number
that appears nowhere below it. They are notes for the writer and never block a brief.

```
brief analysis_tier = llm_verified  only if  records_tier == llm_verified
                                     and  brief_source in {model, hand_written}
                    = rule_based     otherwise
```

## [The Publish Guard]

```bash
PYTHONPATH=src python -m spec1_core.briefing.writer --check briefs/spec1_brief_<date>.md
```

Exits 1 when the brief has no sidecar, is not `llm_verified`, or is under
`BRIEF_MIN_WORDS` = 150 content words (rules like `━━━` and the PDF footer aren't counted).
The floor exists because on run `run-fe8f2b8df1af` (2026-10-26) a small model returned 62
`━` characters that were stamped `llm_verified` and passed. The same guard is used by
`scripts/inject_brief_to_template.py` and the Narrative Desk release.

## [Narrative Desk]

`spec1_api/routers/narrative_desk.py`, page `ui/narrative.html`. Draft, review and release
the daily brief on the local machine:

| Route | Does |
|-------|------|
| `GET /api/v1/narrative/status` | engine, today's brief + receipt, job state |
| `POST /api/v1/narrative/generate` | draft job `{desk, voice, date?}`; voices `standard`, `world_state`, `notitia_civica` |
| `GET /api/v1/narrative/handoff` | the run's prompts as one file |
| `POST /api/v1/narrative/hand-written` | save a hand-written brief as a draft |
| `GET /api/v1/narrative/drafts[/{id}]` | draft index / draft with Hed, Dek, Lead and readiness |
| `GET …/drafts/{id}/evidence` | records behind the draft |
| `GET …/drafts/{id}/export` | release files + [Notitia Civica] print preview |
| `POST /api/v1/narrative/publish` | release a draft as the canonical brief |

Drafts live only in `briefs/drafts/`. Release is the only writer of
`briefs/spec1_brief_<date>.md`, runs the publish guard plus a confidence floor, and refuses a
date that already has a receipt unless `force` (which archives the old one). Nothing leaves
the machine from here.

## [Other Brief Outputs]

- `cls_world_brief`: structured `WorldBrief` (headline, sections, sources, confidence).
- `spec1_core.tools.render_world_state_brief`: World State Brief rendering.
- `spec1_core.tools.publication_generator`: ReportLab PDF (Psyche-Ops issue layout).
- `spec1_core.tools.pdf_render`: WeasyPrint in a subprocess so the engine never imports it.
- `cls_leg_jud.produce_brief`: the rule-based Leg-Jud desk view.
