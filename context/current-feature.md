# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
