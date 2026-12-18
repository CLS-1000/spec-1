# [LLM Layer and Analysis Tiers]

## [Models in Code Today]

`src/spec1_core/llm/model_config.py` (mirrored byte-for-byte in the newsroom's
`spec1_bridge/model_config.py`). Precedence: `<home>/.env` → process env → defaults.

| Role | Default | Override |
|------|---------|----------|
| Triage / verification | `llama3.2:triage` | `OLLAMA_MODEL` |
| Brief writer (chat) | `llama3.2:3b` | `SPEC1_OLLAMA_CHAT_MODEL`, then `OLLAMA_MODEL` |
| Claude fallback | `claude-haiku-5-5` | `SPEC1_LLM_CLAUDE_MODEL` |
| Claude writer | `claude-sonnet-5-5` | `SPEC1_LLM_CLAUDE_WRITER_MODEL` |
| Ollama URL | `http://localhost:11434` | `SPEC1_OLLAMA_URL`, `OLLAMA_HOST`, `OLLAMA_CHAT_URL` |
| Call / chat timeout | 180 s / 600 s | `SPEC1_OLLAMA_TIMEOUT`, `SPEC1_LOCAL_CHAT_TIMEOUT` |
| Max context | 16384 | `SPEC1_OLLAMA_MAX_CTX` |

Claude is inactive unless `ANTHROPIC_API_KEY` is set (20+ characters, not ending `...`).
Each cycle logs a one-line `LLM config:` summary with model sources and license notes.

`llama3.2:triage` is a local Ollama tag. No Modelfile for it is in this repo; it has to exist
on the machine (or `OLLAMA_MODEL` must point at a pulled model).

## [Licensing Block]

`EXCLUDED_MODEL_PATTERNS = ("uncensored", "qwen")`. Any configured model whose name contains
either string raises `ValueError` at load: Qwen's license doesn't allow commercial use, and
`llama3.2:3b` replaced `qwen2.5:3b` (operator decision 2026-11-20/25).
`describe_model_license()` reports license and commercial use for Llama 3.2, Llama 3,
Mistral, Qwen 2.5 and Claude; anything else is reported "unverified".

## [Context Guard]

`compute_num_ctx()` sizes `num_ctx` per call: prompt chars ÷ 3 + 1024 reserve, rounded to
1024, capped by `SPEC1_OLLAMA_MAX_CTX`, the model's limit and 50% of `MemAvailable`
(at 64 KiB per token). Too long raises `PromptTooLong` instead of silently truncating.

## [Clients]

`spec1_core.llm.fallback_client`:

- **`FallbackLLMClient`**: task-routed. Route per task from `SPEC1_LLM_ROUTE_<TASK>`, then
  `SPEC1_LLM_ROUTE`, else `claude,local,mock` (`local,mock` with `SPEC1_DEV_MODE=true`).
  The verifier uses task `analyze`. `mock` is the Tier 3 rules and is always last.
  `<think>` blocks are stripped. Every call is logged to `logs/llm_fallback.jsonl`.
- **`LocalTier3Client`**: direct Ollama. `chat()` returns markdown or raises;
  `verify_triage_record()` returns a schema-constrained verdict or `None`.
- **`ollama_manager`**: spawn, health check, model pull; `preferred_model()` returns the
  configured `ollama_model`.
- **`triage_stamper`**: stamps `analysis_tier` on stored records (migration 011).

The verifier's `_extract_json` tries the whole reply, then each `{...}` block, then a
per-field regex, so a small model's stray quotes don't demote a record to `rule_based`.

## [analysis_tier]

From `spec1_labels`: `llm_verified` or `rule_based`.

- `llm_verified`: a real model (local or Claude) produced the classification.
- `rule_based`: Tier 3 rules or deterministic triage.

Every Outcome and stored record carries it, plus provenance columns (migrations 012, 013).
Rule-based output is never analysis and is never published. In the newsroom, `rule_based`
records arrive as leads; only `llm_verified` can publish.
