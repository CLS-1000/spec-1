# Changelog

All notable changes to SPEC-1 are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versioning follows [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

### Security
- **The API refuses to listen off-loopback without a key (CLS-1000 audit F-04/F-05).** With `SPEC1_API_KEY` unset, `python -m spec1_api.main` and `python -m spec1_core.main` exit 2 with a message when `SPEC1_API_HOST` is not loopback, and the app's startup fails the same way when run under `uvicorn` with that host. On loopback they start and log a warning. `.env.example` now defaults to `127.0.0.1`. The Docker image (which listens on `0.0.0.0`) needs `-e SPEC1_API_KEY=...`. The key is compared in constant time.
- **One API app.** The legacy `spec1_core.api` app, which never checked the key, is removed. `python -m spec1_core.main` now serves `spec1_api` (after loading `.env`). Its unique routes moved, same paths and shapes, now behind the key: `GET /api/v1/signals/latest`, `GET /api/v1/intelligence/latest`, `GET /api/v1/brief/prompts/latest`, `POST|DELETE /api/v1/kill`, and a public `GET /api/v1/health`. `/kill` now halts the canonical scheduler. The daily markdown brief it served at `/api/v1/brief/latest|index|{date}` moved to `/api/v1/brief/daily/latest|index|{date}`, because in `spec1_api` those paths serve the world brief store. On that entry point `/api/v1/cycle/run` runs the cycle in the request instead of a thread, and the 07:00 congressional scheduled job is gone.

### Fixed
- **The psyop scorer's labels no longer reach a brief.** `PSYOP_CANDIDATE` and `PSYOP_CONFIRMED` were sent to the brief writer and printed in the rule-based brief, though a pattern score confirms nothing. Briefs now get plain wording ("Pattern score above the review threshold"). Stored records, scores and thresholds are unchanged.
- **A model outage no longer costs a signal its model check (CLS-1000 F-06).** When a full run got no answer from any model, both desks stored the signal as `rule_based`, and later runs skipped it for good. It now waits in `<store>_verify_queue.jsonl` beside the store, with its gate results, and the next full run takes it first, inside the `SPEC1_MAX_VERIFY` limit, however old it is. Triage-only runs skip waiting signals. The brief and run summary (`signals_queued`, `signals_waiting`) say how many are waiting. A rules-only route, and a reply that arrives but can't be read, are stored as before. The queue file is the only copy of what it holds, so back it up with the store.

### Changed
- **Briefs are written for the person writing the article again.** All three Tangible prompts now state that purpose. The executive summary has four lines (what happened, what it means, what is uncertain, strongest story), reports the news instead of the run, and may hold nothing that is not further down. Each lead prompt gets back the background memo, yes/no questions and 150-word pitch of the April briefs, and ends in an article plan with gaps marked. The rule-based brief, written when no model answers, now quotes the items to read first instead of counting records, moves run counts to Signal Notes, and gives each lead a real question, contacts, records and a full prompt; it still says that nothing was assessed and still can't be published. `world_state.py` refuses a summary that reports pack counts, and the `cls_world_brief` summary quotes its items.
- **Brief sidecars list `summary_problems`:** a missing summary, a missing line, or a number that appears nowhere below it. A note, never a block. Records also keep `signal_title` (JSONL only).
- **Brief titles are in square brackets.** The three Tangible prompts (daily, geopolitics, legislative) now ask for it on the masthead, section, group, headline, lead and trajectory box titles, and the rule-based brief prints its titles the same way. The narrative desk's check for leftover template text no longer counts an all-capitals bracketed line, such as the masthead, and the site injector still skips the brief's own title.
- **Story leads are written as prompts.** Each lead in a Tangible is now a title and one `CLAUDE PROMPT` block, ready to paste into Claude, with the facts, sources, question, contacts and window loaded before the task. `spec1_prompts_<date>.md` picks them up as before.
- **Every lane reaches the daily Tangible.** A full run (`make cycle`) now runs every lane but news before the brief (`--no-lanes` or `SPEC1_CYCLE_LANES=false` to skip), and the brief prompt gets an "Official record lanes" block: each lane's last run status and its newest records first stored in the last 36 hours (`SPEC1_BRIEF_LANE_HOURS`), up to six per lane (`briefing/lane_digest.py`). They are labelled facts with no confidence score and no gate clearance. The cycle's psyop pattern measurement is back in the prompt, stated as a measurement. The triage-only GitHub run is unchanged and still writes no brief. `spec1 lanes run` with no names now runs news after the record lanes and psyop last.
- **Congress sources:** Quiver gets the key as a Bearer token, as its API setup page shows (the old header pair would not have worked even with a key). Quiver and Capitol Trades answers of 429 or 503 are tried again twice, waiting what Retry-After asks (at most 60 s) or 10 s then 30 s.
- **The daily run also runs the other lanes.** `run-cycle.yml` runs them after the cycle and commits `data/lanes/` to the `data` branch. A lane that fails shows as a warning and never stops the commit. Congress gets individual trades only with `QUIVER_API_KEY` as a repo secret, or when Capitol Trades answers.
- **Standing roundup pages are held back.** USNI's trackers and Western Pacific Pulse, Small Wars Journal's daily link list, Just Security's Early Edition and UN News' World News in Brief hit many novelty terms and outscored real stories. They are matched by source and title (`signal/roundups.py`), logged in the gate decisions as `roundup`, and not stored. The four gates and their thresholds are unchanged.
- **An empty feed now says why:** the site refused the request (with the HTTP status), the answer is not a feed, or the feed works but lists no items right now.
- **Claude on the operator's plan writes by default (rule, 2026-12-23).** The default LLM route is now `claude_cli,claude,local,rules`: Claude Code's `claude -p` on Matthew's own Claude subscription first, then the API key, the local model and the rules. The brief tries `claude -p` with the writer model first, then the local model, the Claude API and the rule-based brief; `brief_backend` records `claude_cli`. Where `claude` isn't installed or signed in (GitHub Actions) it fails fast and the next backend answers. A route without `claude_cli` (`SPEC1_LLM_ROUTE_BRIEF=local,rules`) keeps a task off the plan. Tests can never reach the real `claude` command.

### Added
- **Narrative convergence (`cls_narrative`), standalone and not wired into any cycle.** `python -m cls_narrative.stage3` finds articles from three or more outlets with closely matching text inside 72 hours, after setting aside wire copy, press releases and credited reprints. `python -m cls_narrative.comments` finds public comments built on one template, by shared three-word sequences. Both are rule-based text measurements, not evidence of coordination or astroturfing, and their thresholds are uncalibrated. Filer names are never written out. A cluster keeps one `record_id` when unrelated items join the corpus; `content_sha256` covers the whole record.
- **Quant lane (`spec1 lanes run quant`):** the day's close, change and volume for the 18-ticker market watchlist, from Yahoo Finance's public chart data, with the quant adapter's RSI, relative volume and which of its four market gates the day cleared. Unlike the adapter it never invents prices: a ticker that does not answer is an error and stores nothing. The adapter's L3Harris ticker is corrected from `L3H` to `LHX`.
- **Psyop lane (`spec1 lanes run psyop`):** keeps the cycle's psyop pattern measurement from the last 36 hours as one rule-based record per run, with the scorer's label marked as a threshold, not a finding. It fetches and scores nothing itself.
- **Six more lanes, each from an official or public source with no key:** `bills` (GovInfo), `legislature` (Oregon measures and interim agendas, OLIS), `courts` (new opinions from five courts, CourtListener; names and links only), `foreign_agents` (new FARA registrations and who they work for), `lobbying` (new federal lobbying registrations) and `threats` (CISA's known exploited flaws, last 90 days). They store facts, not analysis, and a source that fails is listed in the run's errors. No sample data. The daily run covers every lane but news, which is the cycle itself.
- **The congress lane records House trade reports** from the Clerk of the House: who filed, when, and a link to the report. It works when Quiver and Capitol Trades don't. The trades inside the PDFs are not read, and the Senate is not covered.
- **History lane (`spec1 lanes run history`):** Portland and Oregon history articles from five history publishers: Vintage Portland (City of Portland Archives), the Oregon Historical Quarterly, the City Archives collection on PDXScholar, Lost Oregon and the Portland Mercury's history section. One record per article, keyed by its link, with the publisher, a plain-text summary, the years it names and whether it mentions Portland. No gates and no analysis (`analysis_tier` stays empty). When every article in a feed carries one identical date, that date is the feed's stamp, not publication, so it is not stored (Project MUSE dates every OHQ article with the day it is read). A dead feed is listed in the run's errors and the rest still run. **Topics** (`spec1_lanes/history_topics.py`): 32 Portland history topics, from Lewis and Clark and the 1845 coin toss to punk, the Blazers, the Jade District and Black Portland. Each is searched on Google News (articles) and the Internet Archive (books, documents, photos, oral histories), and every record from any source is tagged with the topics it names. A tag means the article names the topic, nothing more. Internet Archive items carry no event date: an upload date is not when the history happened. Live run 2026-12-23: 458 records, every topic covered, no errors.
- **Coverage counter (`--coverage`, `SPEC1_COVERAGE=true`):** adds `outlet_coverage` to each stored record: how many other outlets the GDELT Project saw running the story, how many different headlines there are among them, and up to five links. Off by default. It is a note, not a check: many outlets run the same wire story, and it never changes a gate, a score or a classification.
- **Claude on your own plan (`claude_cli`):** `SPEC1_LLM_ROUTE_ANALYZE=claude_cli,local` checks stories with `claude -p`, signed in with the operator's Claude plan, and falls back to the local model. No API key; it counts against plan limits. Opt-in: the default route is unchanged. The call gets no tools, MCP servers or settings, because the prompt contains feed text. Records carry `tier_used: claude_cli`.
- **Signal lanes (`spec1_lanes`):** `spec1 lanes run` runs every lane, `spec1 lanes run congress` runs one, and `spec1 lanes status` shows when each last ran and what it holds. The first two lanes are `news` (the standard cycle) and `congress` (reported stock trades). Every lane writes the newsroom's Exchange v1 envelope to `data/lanes/<lane>.jsonl` with a stable `record_id`, so an article or trade seen on ten runs is one record. Needs `pip install -e .` once for the `spec1` command; `python -m spec1_lanes` and `make lanes` work without it.
- **49 more RSS sources (62 in all):** think tanks, defense press, world news, US politics and courts, official releases (DOJ, State, Defense, GAO, CISA, UN), cyber and influence operations, and Oregon. Each has a `SOURCE_CREDIBILITY` weight; the new weights are starting values for operator sign-off.
- **Model budget:** a full run sends at most 40 items to the model (`SPEC1_MAX_VERIFY`, `--max-verify`, 0 = no limit), taking every source's best item before any source's second. The rest are deferred to the next run. Triage-only runs are not limited.

### Fixed
- **The brief no longer treats a short excerpt as the whole article.** It sees at most 600 characters of each item's feed text, but issue 1457 told readers a source had "no primary documents" and "no response from the administration" when the full article had both. The three Tangible prompts now say what an excerpt is and tell the writer to say "not in the excerpt SPEC-1 holds". A cut-off excerpt is marked, each record shows its publication date with a warning that this is not the event's date, and each lead's first step is to read the sources in full.
- **The brief stops printing numbers and dates it can't back up.** Seen in issue 1457 (2026-12-28), fixed in all three Tangibles:
  - "Elevated" means only a CORROBORATED or ESCALATE check. The gate-score band with the same name no longer reaches the prompt, which now gets the score itself. INVESTIGATE signals and official records may still carry a lead.
  - The confidence shown is the check's own, labelled "check confidence". It was a blend with source and analyst weights. The blend is still sent for ordering and for the legislative desk's 0.40 floor, marked not for print.
  - The sample "(~65%)" and the instruction to calculate probabilities are gone. A percentage may appear only when a record states it.
  - The prompt states when the 48-hour window starts and ends, and each CISA fix deadline is marked passed, inside or after it, worked out in code.
  - A NOISE psyop measurement is left out of the brief. The psyop lane still stores it.
- **Story leads reach the prompts file again.** The Tangible format writes leads as `LEAD:` blocks, but `spec1_prompts_<date>.md` was still filled only from `CLAUDE PROMPT` quotes, so it came out empty. Each lead is now copied there in its own words. Older briefs work as before.
- **The brief's masthead shows its issue number.** It is picked before the brief is written, so the masthead and the PDF agree.
- **Briefs no longer end with PDF conversion commands.** The cycle already makes the PDF. Readers still drop that section from older briefs.
- **The congress brief no longer invents records.** When the FEC, LDA or Senate disclosure request failed, `cls_congress` returned a made-up donation, lobbying contact or board seat for a real senator, marked `HARD_RECORD`. A failed source now returns no records, and `POST /api/v1/congress_brief/cycle` names it in `failed_sources`.
- **`confidence` now has one meaning:** how sure the check is that the classification it chose is right. The verifier's instructions never said, so the model answered differently from item to item: on 2026-12-25 archived items ranged from 0.02 to 0.95. Records stored before this change mix meanings, so leave them out of calibration.
- **Top records are picked by label first, then confidence** (`intelligence/ranking.py`), in the daily brief, the rule-based brief and the world brief. Before, an item that surely belonged in ARCHIVE could lead the list. Archived records no longer become leads.
- **The run summary prints one line per psyop evidence chain** instead of its full contents, which ran to about a million characters.
- **Invented trades stored as live:** when Quiver and Capitol Trades both failed, the congressional cycle fell back to three sample trades and stored them with `mode: live`. Live runs now store nothing and report why. `--sample` still works and writes to `spec1_congressional_sample.jsonl`. Stored trades also carry `data_status` and `analysis_tier`.
- **Capitol Trades columns:** the scraper read by position and took the issuer for the ticker and the publication date for the amount. It now reads by column name and fails if a column it needs is missing.
- **Trade amounts:** `15K–50K` was read as 32 and `1001.0` as 500.
- **`make calibration`:** crashed on any verdict saved by the store (`written_at`), and read `data/` instead of the files SPEC-1 writes. It now defaults to the live intelligence and verdict stores.
- A feed that returns no items (blocked, moved or empty) is now listed in the run's errors. Before, it passed silently.
- **The congress brief no longer publishes placeholder activity.** Two watchers reported a "hit" for four hard-coded names (such as "Example PAC") on every run without reading any source. On the second run they added up to enough weight to publish a brief with nothing else in it. Both are removed; bill activity from Congress.gov is unchanged.

### Removed
- **`notitia_civica_publish.yml`:** spec-1 no longer publishes to the Notitia Civica site. The Penfield Desk in the newsroom is the only publisher. `run-cycle.yml` (daily triage to the `data` branch) is unchanged. The workflow's test, `tests/test_notitia_civica_workflow.py`, goes with it. The `NOTITIA_PAT` secret is now unused.

## [0.8.0] — 2026-10-25

### Added
- **Legislative & Judicial Desk v2.1 (#196):** `python -m spec1_core.app.cycle --desk legislative [--since-days 90]`. `cls_leg_jud.bridge` turns OLIS measures, OLIS interim committee meetings (with agenda items) and OpenStates/LegiScan bills into standard Signals tagged `domain="state_leg.<st>.<kind>"`. Each item is verified on the local model and stored to `spec1_legislative.jsonl` + SQLite `intelligence_records`. The desk writes `briefs/spec1_legislative_<date>.md` via `generate_brief(mode="legislative")` with a provenance sidecar, plus the rule-based `cls_leg_jud` view. The 4 gates are evaluated and stored but not enforced; a 90-day window and a cap of 25 replace them. Synthetic state-legislature samples are dropped.
- **OLIS:** `Bill.last_action_at` / `introduced_at` from OData `ModifiedDate` / `CreatedDate`; `latest_interim_session_key()` and `fetch_interim_meetings()`.
- **`LocalTier3Client.chat()` (#195):** free-form markdown chat against local Ollama (`qwen2.5:3b` default, `OLLAMA_MODEL` override, `SPEC1_LOCAL_CHAT_TIMEOUT`, default 600s).
- `briefing.writer.write_brief(prefix=…)` / `write_brief_meta(latest_name=…)`: a desk gets its own dated, latest, prompts and index files and never touches `spec1_brief_*` or the published `brief_index.jsonl`.
- `signal.scorer.composite_score()`.

### Changed
- **Local-first brief (#195):** `generate_brief()` tries local Qwen, then Claude, then the rule-based brief, and records `cycle_stats["brief_backend"]`.
- Low-RAM Ollama default (`MODEL_LOW_RAM`) is now `qwen2.5:3b` (was `mistral`).

### Fixed
- **Routed `FallbackLLMClient` restored (#195).** The `FallbackLLMClient = LocalTier3Client` alias from 3f80d77 made the verifier raise TypeError, which was swallowed, so every record silently became `rule_based`. The analyst-loop audit crashed.
- Verifier `_extract_json` recovers `classification` / `verified` / `confidence` / `reasoning` by regex when a small model leaves quotes unescaped inside `reasoning`, instead of demoting the record to `rule_based`.
- Tests no longer reach the real Claude API or Ollama (`.env` keys leaked in through `load_dotenv`).
- Unused `Optional` import in `schemas/models.py` that failed CI lint on `develop`.

---

## [0.7.0] — 2026-10-24

### Added
- **`analysis_tier` on every record:** `llm_verified` only when a real model answered, else `rule_based`. Migration 011 adds `analysis_tier` (plus `signal_excerpt`, `llm_reasoning`) to `intel_records`; pre-011 rows stay `NULL` and fail the publish guard closed.
- **Publish guard:** each brief gets a `<brief>.meta.json` provenance sidecar. `notitia_civica_publish.yml`, `scripts/inject_brief_to_template.py` and `python -m spec1_core.briefing.writer --check` refuse anything not `llm_verified` or without a sidecar. `--mark-hand-written` keeps the Kali hand-written-brief flow over Qwen-verified records.
- **Triage-only cloud cycle:** `--triage-only` / `SPEC1_TRIAGE_ONLY=true` / `make triage` runs harvest, the 4 gates and Tier 3 rules with no model, brief, handoff, PDF or case research. Both Actions workflows use it.

### Changed
- **License reverted to proprietary** (EVASTARARCANA LLC, all rights reserved); the Apache 2.0 `LICENSE` from `831ad7a` is withdrawn.
- `Repository` writes only existing columns and updates existing rows in place instead of `INSERT OR REPLACE`; `filter()` accepts only real column names.
- `spec1_engine` archived.

### Fixed
- `FallbackLLMClient.complete()` reports the tier that actually answered.
- `run-cycle.yml` restores past issue PDFs so the issue counter no longer restarts at 001.
- Six broken Makefile targets; `make lint` runs ruff; `cryptography` declared.
- Harvester: CSIS Korea routed to Beyond Parallel, bozo feeds handled, Yonhap wire edition slugs canonicalized; batch insert supports heterogeneous record schemas.

---

## [0.6.0] — 2026-05-19

### Added
- **API versioning (Task 1.3):** All `spec1_api` routes are now under `/api/v1/` prefix (e.g., `GET /api/v1/health`, `POST /api/v1/verdicts`). Resolves naming ambiguity with legacy `spec1_core.api` which was already versioned.
- **Verdict-filing web UI (Task 1.5):** `GET /verdicts/` serves a single-page HTML form for filing human verdicts. Loads recent intel records, lets reviewer pick a verdict kind, and submits to `POST /api/v1/verdicts`.
- **Dual-write for leads, briefs, psyop (Task 1.6):** `LeadStore`, `BriefStore`, and `PsyopStore` now accept an optional `db` parameter. When provided, every write goes to both JSONL and SQLite via `DualWriter`. `spec1_api.dependencies` wires the database automatically. JSONL remains the source of truth.
- **New documentation (Task 1.7):** `docs/quickstart.md`, `docs/deployment.md`, `docs/customization.md`, `docs/api-integration.md`.

### Changed
- `docs/runbook.md`: Updated API paths to `/api/v1/...`, removed quant section, added verdict web UI reference.
- `docs/architecture.md`: Removed re-export shim rows and `cls_quant` row.
- `Makefile`: Removed `install-quant` target.
- `.env.example`: Removed `SPEC1_QUANT_ENABLED`.
- `README.md`: Removed `SPEC1_QUANT_ENABLED` row from env var table.

### Removed
- `cls_quant` — quantitative market intelligence module removed (out of scope for core triage mission; market demand not validated). numpy/yfinance optional deps, `SPEC1_QUANT_ENABLED` env var, and `install-quant` Makefile target all cleaned up.
- `cls_quant` references across docs, Makefile, and env templates (code was never shipped).

---

## [0.4.0] — 2026-05-06

### Added
- `cls_verdicts` — append-only human ground-truth store (`Verdict`, `VerdictKind`)
- `cls_calibration` — descriptive drift surfacing (aggregator, proposer, formatter); never auto-tunes
- `cls_db` — structured persistence layer: SQLite connection pool, ORM models, dual-write, migration runner
- `spec1_api` — canonical FastAPI application with APScheduler daily cron
  - Routers: `/health`, `/signals`, `/intel`, `/leads`, `/brief`, `/psyop`, `/fara`, `/verdicts`, `/calibration`, `/cycle/run`
- `mcp_server.py` — MCP server exposing 12 tools to Claude (`run_cycle`, `get_signals`, `get_intel`, `get_leads`, `get_brief`, `get_psyop`, `get_fara`, `analyse_psyop`, `get_stats`, `file_verdict`, `get_verdicts`, `get_calibration`)
- `spec1_core.workspace` — persistent investigation case files (case, tracker, researcher, CLI)
- `spec1_core.tools` — operational CLIs: `historical_briefs`, `calibration_propose`, `pdf_render`
- DPRK/Korea intelligence layer — 38 North, NK News, CSIS Korea, Yonhap feeds + dedicated fuel-supply signal loop
- Portland Political Web signal loop — 4-gate ingest + node tooltip API
- `cls_db.publish_log` — publication audit trail
- `spec1_api.static` — portfolio and UI HTML served at `/`
- X publisher integration (`test_x_publisher.py`)
- `WorldStateBrief` value objects and brief schemas (`test_brief_schemas.py`)
- PDF render subprocess (`spec1_core.tools.pdf_render`) — weasyprint isolated out-of-process

### Changed
- Briefing template replaced with WORLD STATE BRIEF design
- `spec1_core.briefing` now always falls back to rule-based brief on API error
- `DEFAULT_FEEDS` expanded from 6 to 10 sources

### Fixed
- Missing-file guard on `GET /` UI route
- Test assertion for `DEFAULT_FEEDS` count updated for DPRK sources

---

## [0.3.0] — 2026-04-28

### Added
- `cls_psyop` — psychological-operation detection (patterns, scorer, evidence, pipeline, store)
- `cls_quant` — quantitative market intelligence (4-sector watchlist: defense, cyber, energy, macro via yfinance)
- `cls_leads` — actionable intelligence lead generation and formatting
- `cls_world_brief` — daily world intelligence brief (producer, formatter, store)
- `cls_osint.adapters` — FARA, congressional, and narrative adapters
- `spec1_core.congressional` — congressional records (collector, parser, scorer, analyzer, cycle)
- `spec1_core.quant` — market signal cycle (collector, parser, scorer, analyzer)
- `spec1_core.analysts` — analyst registry, credibility weighting, discovery
- Re-export shims: `spec1_analytics.cls_leads`, `spec1_analytics.cls_psyop`, `spec1_analytics.cls_world_brief`
- `spec1_labels.py` — canonical label/enum strings (single source of truth)
- Sacred-geometry PDF brief template (later replaced in v0.4.0)

### Changed
- Briefing generator upgraded to Claude Sonnet from rule-based only

---

## [0.2.0] — 2026-04-18

### Added
- `spec1_core.investigation` — hypothesis generator and Claude Haiku verifier
  - Outcome classifications: Corroborated, Escalate, Investigate, Monitor, Conflicted, Archive
- `spec1_core.intelligence` — analyzer (blends confidence signals) and JSONL store
- `spec1_core.briefing` — daily brief generator with rule-based fallback
- `cls_osint` — extended OSINT adapters (feed fetcher, OSINT record schemas, pipeline, store)
- `spec1_core.core.prompts/` — authoritative prompt `.md` files (frozen)
- Frozen core governance: `src/spec1_core/core/` declared off-limits for ad-hoc edits
- `spec1_core.api` — legacy in-engine FastAPI mount (superseded by `spec1_api` in v0.4.0)

### Changed
- Scorer now produces `Opportunity` objects (not raw signals) for downstream stages
- Pipeline wired end-to-end: harvest → parse → score → investigate → verify → analyze → store

---

## [0.1.0] — 2026-04-11

### Added
- `spec1_core.signal` — harvester (RSS/Atom), parser (HTML clean + NLP), scorer (4-gate framework)
  - Gate 1: Credibility (source weight ≥ 0.5)
  - Gate 2: Volume (word count ≥ 50)
  - Gate 3: Velocity (recency ≤ 48h)
  - Gate 4: Novelty (keyword domain + hash-based dedup)
- `spec1_core.core` — schemas (`Signal`, `ParsedSignal`, `Opportunity`), ID generation, logging utils
- Initial RSS feed list: War on the Rocks, Cipher Brief, Just Security, RAND, Atlantic Council, Defense One
- `pyproject.toml` with `src/` layout, dev extras, and quant extras
- Initial test suite (pytest, tmp_path fixtures, mocked network calls)
