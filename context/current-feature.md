# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GoogleGenAIClient` in `src/assistant/llm.py` (`google-genai` SDK, `FunctionDeclaration`/`Part`/`Content` translation, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
