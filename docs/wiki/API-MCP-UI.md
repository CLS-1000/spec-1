# [API, MCP and UI]

## [Starting It]

```bash
make run          # PYTHONPATH=src python -m spec1_api.main, port 8000
make mcp          # PYTHONPATH=src python mcp_server.py
```

`spec1_api.main.create_app()` adds CORS, opt-in API-key auth, request metrics, the APScheduler
daily cycle and `cycle.completed` webhooks (HMAC-SHA256 signed when `SPEC1_WEBHOOK_SECRET`
is set).

**Auth:** off unless `SPEC1_API_KEY` is set. Then every route except `/health`, `/metrics`,
`/`, `/docs`, `/redoc` and `/openapi.json` needs `X-API-Key: <key>` or `?api_key=<key>`.

## [Routes]

Public: `GET /health`, `GET /metrics` (Prometheus text), `GET /metrics/json`.
Everything below is under `/api/v1`.

| Prefix | Routes |
|--------|--------|
| `/signals` | `GET ""`, `POST /ingest` |
| `/intel` | `GET ""` |
| `/leads` | `GET ""`, `POST /generate` |
| `/brief` | `GET ""`, `/history`, `/index`, `/latest`, `/{date}`, `POST /generate` |
| `/psyop` | `GET ""`, `POST /analyse`, `POST /run` |
| `/fara` | `GET ""` |
| `/cycle` | `POST /run`, `GET /status` |
| `/runs` | `GET ""`, `/{run_id}`, `/{run_id}/records` |
| `/verdicts` | `POST ""`, `GET ""`, `GET /{record_id}` |
| `/calibration` | `GET /report`, `GET /proposals` |
| `/publication` | `GET /latest`, `/list`, `/{filename}`, `POST /generate` |
| `/workspace` | `GET/POST /cases`, `GET /cases/{case_id}`, `POST /cases/{case_id}/findings`, `POST /cases/{case_id}/close` |
| `/leg_jud` | `GET /brief`, `/brief/history`, `/judicial`, `/state_leg` |
| `/desk/legislative` | `GET /status`, `/records`, `/brief` |
| `/narrative` | see [[Briefs and the Publish Guard]](Briefs-and-Publish-Guard.md) |
| `/congress_brief` | `POST /cycle`, `GET /brief`, `/member/{member_id}`, `/entity/{entity_id}`, `/anomalies` |
| `/adapters` | `GET ""`, `GET /{name}` |
| `/nodes`, `/ingest` | only with `SPEC1_POLITICAL_WEB=true`: `GET /nodes/{node_id}/signal`, `POST /ingest/signal` |

The Portland Political Web viewer page was retired 2026-11-23 (archived under
`_ARCHIVE/political-web/`); the flag still gates the node and ingest APIs.

## [Pages]

`ui/` is mounted at `/` last, so every API route wins over it.

| Path | Page |
|------|------|
| `/` | `ui/index.html`: Triage Desk (runs index + record inspector) |
| `/legislative.html` | Legislative desk |
| `/narrative.html` | Narrative Desk (draft → review → release) |
| `/console/` | original console |
| `/verdicts/` | verdict entry |

`ui/claude_handoff.js` adds the Claude handoff buttons.

## [MCP Server]

`mcp_server.py` (`spec1-mcp-server` 0.5.0), 17 tools in `TOOLS`:

| Group | Tools |
|-------|-------|
| Cycle and data | `run_cycle`, `get_signals`, `get_intel`, `get_leads`, `get_brief`, `get_psyop`, `get_fara`, `get_stats` |
| Psyop | `analyse_psyop`, `run_psyop` |
| Verdicts and calibration | `file_verdict`, `get_verdicts`, `get_calibration` |
| Operator | `generate_brief`, `generate_leads`, `run_research`, `score_signal` |
