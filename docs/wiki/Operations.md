# [Operations]

## [Install]

```bash
pip install -e ".[dev]"
cp .env.example .env
```

Python ≥ 3.11.5. `SPEC1_HOME` sets the root that stores, `.env` and logs resolve against
(default: repo root).

## [Local Model (Kali/WSL)]

```bash
ollama pull llama3.2:3b
ollama serve
```

`.env.example` sets `OLLAMA_MODEL=llama3.2:3b`, which overrides both the triage default
(`llama3.2:triage`) and the brief default. Offline run with no Claude:

```bash
SPEC1_LLM_ROUTE=local,mock ANTHROPIC_API_KEY= make cycle
```

An empty-but-set `ANTHROPIC_API_KEY` keeps `.env` from refilling it.

## [make Targets]

| Target | Runs |
|--------|------|
| `make install` | `pip install -e ".[dev]"` |
| `make test` / `test-fast` / `test-cov` | pytest (verbose / stop on first failure / coverage) |
| `make lint` | `ruff check src/ tests/` (same as CI) |
| `make run` | API server on 8000 |
| `make mcp` | MCP server |
| `make cycle` | full cycle (pass flags with `ARGS='…'`) |
| `make triage` | `--triage-only` |
| `make backfill` | `historical_briefs` |
| `make calibration` | calibration proposal from `data/spec1_intelligence.jsonl` + `data/verdicts.jsonl` into `generated/` |
| `make brief` / `leads` / `psyop` / `research` | operator tools |
| `make workspace` | workspace CLI |

```bash
make brief ARGS='--run-id run-abc123'
```

## [Environment]

The variables the code reads, grouped:

| Group | Variables |
|-------|-----------|
| Paths | `SPEC1_HOME`, `SPEC1_STORE_PATH`, `SPEC1_DB_PATH`, `SPEC1_LEGISLATIVE_STORE`, `SPEC1_LEG_JUD_PATH`, `SPEC1_LEADS_PATH`, `SPEC1_PSYOP_PATH`, `SPEC1_OSINT_PATH`, `SPEC1_VERDICTS_PATH`, `SPEC1_BRIEFS_DIR`, `SPEC1_BRIEFS_PATH`, `SPEC1_RUN_LOG_DIR`, `SPEC1_UI_DIR`, `SPEC1_PUBLISH_LOG`, `SPEC1_GATE_LOG_PATH` |
| Local model | `OLLAMA_MODEL`, `SPEC1_OLLAMA_CHAT_MODEL`, `SPEC1_OLLAMA_URL` / `OLLAMA_HOST`, `SPEC1_OLLAMA_TIMEOUT`, `SPEC1_OLLAMA_MAX_CTX`, `SPEC1_LOCAL_CHAT_TIMEOUT`, `OLLAMA_AUTO_SPAWN`, `SPEC1_LOCAL_BACKEND`, `SPEC1_LOCAL_URL`, `SPEC1_LOCAL_MODEL`, `SPEC1_LOCAL_API_KEY`, `SPEC1_LOCAL_TIMEOUT` |
| Routing | `SPEC1_LLM_ROUTE`, `SPEC1_LLM_ROUTE_<TASK>`, `SPEC1_DEV_MODE`, `SPEC1_LLM_LOG_PATH` |
| Claude | `ANTHROPIC_API_KEY`, `SPEC1_LLM_CLAUDE_MODEL`, `SPEC1_LLM_CLAUDE_WRITER_MODEL` |
| Cycle | `SPEC1_ENVIRONMENT`, `SPEC1_TRIAGE_ONLY`, `SPEC1_HEADERS`, `SPEC1_RECORD_SCHEMA_VERSION` |
| API | `SPEC1_API_HOST`, `SPEC1_API_PORT`, `SPEC1_API_KEY`, `SPEC1_CORS_ORIGINS`, `SPEC1_POLITICAL_WEB` |
| Scheduler | `SPEC1_CRON_HOUR`, `SPEC1_CRON_MINUTE`, `SPEC1_TIMEZONE`, `SPEC1_RUN_ON_START`, `SPEC1_CONGRESSIONAL_CRON_HOUR` |
| Webhooks | `SPEC1_WEBHOOK_URLS`, `SPEC1_WEBHOOK_SECRET`, `SPEC1_WEBHOOK_TIMEOUT` |
| Research | `SPEC1_RESEARCH_TOPICS_DIR`, `SPEC1_RESEARCH_DOSSIERS_DIR` |
| Cross-repo | `SPEC1_GATEPOST_HOME`, `SPEC1_PROC_TRACK_HOME`, `SPEC1_NOTITIA_TEMPLATE`, `OPENSTATES_API_KEY` |

## [Tests]

```bash
make test
PYTHONPATH=src pytest tests/ -q --ignore=tests/test_olis_live.py --ignore=tests/test_orestar_resolver.py
```

93 test files in `tests/`. Tests never reach a real model: `tests/conftest.py` drops
`ANTHROPIC_API_KEY`, turns off Ollama auto-spawn and makes `LocalTier3Client.chat` fail
(except in the fallback-client and routing tests). The two ignored files make live network
calls. No `pass` stubs, no `pytest.skip`.

## [Branches and PRs]

| Branch | Use |
|--------|-----|
| `Main` | human-curated releases |
| `develop` | default and integration branch; agent PRs target it |
| `claude/*`, `agent/*` | agent work, merged by PR into `develop` |
| `data` | orphan; daily cycle state, written only by `run-cycle.yml` |

Every PR states its version bump (MAJOR: `/core` contracts or schemas · MINOR: new module,
scorer, adapter or prompt surface · PATCH: fix, CI, infra, tests, docs), confirms `/core` was
not touched, and reports `pytest` + `ruff` status.

Agents may not change without approval: `src/spec1_core/core/` (and its prompts),
the `pyproject.toml` version, `CLAUDE.md`, `.github/pull_request_template.md`.
