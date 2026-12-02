# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
- **structured-logging-pass** (task 6.2, 2026-12-02): added single-line `key=value` logging (`run_start`, `llm_call`, `tool_call`, `tool_error`, `run_end`, `run_failed`) and `summarize_arguments` in `src/assistant/agent.py`, removed duplicate `tool=` log from `src/assistant/tools/registry.py`, and added `tests/test_logging.py`. Merged as `0e1b17a`.
- **retries-and-timeouts** (task 6.3, 2026-12-02): added `RetryingLLMClient` with capped exponential backoff (`MAX_RETRY_DELAY_S = 30.0`) and `llm_retry` warning logs in `src/assistant/llm.py`, `MAX_RETRIES`/`RETRY_BASE_DELAY_S` in `src/assistant/config.py`, `.env.example`, and `tests/test_retries.py` (687 passed). Merged as `b47c2c9`.
- **tool-result-injection-awareness** (task 6.4, 2026-12-02): added `DEFAULT_MAX_TOOL_OUTPUT_CHARS=4000` in `src/assistant/config.py`, `truncate_tool_output` & untrusted-data `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py`, wired `max_tool_output_chars` in `src/assistant/cli.py`, documented honest limitation in `README.md`, and added `tests/test_tool_output_handling.py` (719 passed). Merged as `2fc13ef`.
- **code-audit** (task 7.1, 2026-12-02): full audit against `python-standards.md` and `project-structure.md`; extracted shared `src/assistant/tools/_text.py`, hardened `agent.py`/`llm.py`/`cli.py`/`models.py`, documented `docs/code-audit.md`, and cleaned up `errors.py`, `registry.py`, and `spec-roadmap.md`. Merged as `07e3c03`.
