# [Doc Drift]

Where the written docs no longer match the code on `develop` at `2efca8a`. The code is right
in every row; the doc is what needs updating. `CLAUDE.md` needs operator approval to edit.

| Doc says | Code says | Where |
|----------|-----------|-------|
| `CLAUDE.md`: brief chat model `qwen2.5:3b`; triage stamper `qwen2.5:3b`; "run exclusively on qwen2.5:3b" host profile; `.env.example` ships `qwen2.5:3b` | Triage default `llama3.2:triage`, brief default `llama3.2:3b`; any model name containing `qwen` raises `ValueError`; `.env.example` sets `OLLAMA_MODEL=llama3.2:3b` | `spec1_core/llm/model_config.py`, `.env.example` |
| `CLAUDE.md`: local route picks `llama3` on ≥8 GB RAM, else `qwen2.5:3b` | `preferred_model()` returns the configured `ollama_model`; `MODEL_LOW_RAM` is `llama3.2:3b` | `spec1_core/llm/ollama_manager.py` |
| `CLAUDE.md`: Claude backend default `claude-haiku-4-5-20251001`; brief via "Claude Sonnet" | `claude-haiku-5-5` fallback, `claude-sonnet-5-5` writer (`SPEC1_LLM_CLAUDE_WRITER_MODEL`) | `model_config.py` |
| `CLAUDE.md` rule 10 and data-flow diagram: "Qwen → Claude → rules" | Local model (llama3.2:3b) → Claude → rules | `briefing/generator.py` |
| `CLAUDE.md`: triage runs in `run-cycle.yml` **and** `notitia_civica_publish.yml`; publishing guarded by that workflow | Only `run-cycle.yml`, `python-package.yml`, `install-gate.yml` exist. [SPEC-1] no longer publishes; the newsroom does | `.github/workflows/` |
| `narrative_desk.py` docstring: "the Notitia Civica workflow still publishes" | That workflow isn't in this repo anymore | `spec1_api/routers/narrative_desk.py` |
| `CLAUDE.md` routes: `/api/v1/leg-jud/...` | Prefix is `/api/v1/leg_jud`; also `/desk/legislative`, `/narrative`, `/runs`, `/congress_brief` | `spec1_api/routers/` |
| `CLAUDE.md`: `titan` TIER_1 required for publication | `anomaly_publication_gate` passes TIER_1 **and** TIER_2; only the auto-trigger needs TIER_1 | `titan/gates.py`, `titan/triggers.py` |
| `CLAUDE.md` layout omits `cls_congress`, `cls_civica`, `src/agent`, narrative desk, `ui/` | They exist and are wired in | `src/` |
| `CLAUDE.md`: tests "~60 files" | 93 `test_*.py` files | `tests/` |
| `.env.example`: `LLM_FALLBACK_TIER_PRIORITY=claude,ollama,mock` | No code reads it; routing is `SPEC1_LLM_ROUTE[_<TASK>]` | `fallback_client.py` |

## [Gaps Worth a Look]

- **`llama3.2:triage` isn't defined anywhere in the repo.** No Modelfile. If the tag doesn't
  exist in Ollama and `OLLAMA_MODEL` is unset, local verification fails and records fall
  through to `rule_based`.
- **Three sources have weights but no feeds:** `reuters_world`, `reuters_us`, `ap_top`.
- **`ARCHIVE_THRESHOLD` (0.40)** is defined in calibration but nothing reads it.
