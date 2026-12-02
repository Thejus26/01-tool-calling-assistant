# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GroqClient` in `src/assistant/llm.py` (`httpx`, OpenAI-compatible chat completions, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
- **structured-logging-pass** (task 6.2, 2026-12-02): added single-line `key=value` logging (`run_start`, `llm_call`, `tool_call`, `tool_error`, `run_end`, `run_failed`) and `summarize_arguments` in `src/assistant/agent.py`, removed duplicate `tool=` log from `src/assistant/tools/registry.py`, and added `tests/test_logging.py`. Merged as `0e1b17a`.
