# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GroqClient` in `src/assistant/llm.py` (`httpx`, OpenAI-compatible chat completions, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
