# Current Feature: loop-guards-and-errors

## Status
In Progress

## Goals
Task 4.3 (Phase 4, ~2.0h). Spec: `context/specs/loop-guards-and-errors.md`. Branch: `feature/loop-guards-and-errors`. Depends on 4.2 and 1.2 (both done).

Make the loop safe and predictable: it always ends, a failing tool is reported to the model instead of crashing the run, and a failed run never leaves a corrupted history.

### Deliverables
1. `src/assistant/agent.py` (modified)
2. `tests/test_agent_guards.py` (new)

### Key Signatures
Current code (`src/assistant/agent.py`): `Agent.__init__(self, llm, registry, *, system_prompt=DEFAULT_SYSTEM_PROMPT)`, `history` property, `run(user_input) -> str`, `reset()`, `_dispatch(requests) -> Message`. The loop is `while True` with no cap. `_dispatch` calls `registry.execute` with no `try/except`.

Target:
```python
from assistant.config import DEFAULT_MAX_ITERATIONS   # = 10

class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
    ) -> None: ...          # ValueError if max_iterations < 1; stored as self.max_iterations
```
Existing types: `ToolResult(tool_request_id, content, is_error: bool = False)`, `LLMResponse(text, tool_requests)` with `has_tool_requests`, `MaxIterationsError(max_iterations)` (stores `.max_iterations`), `LLMError`, `APIError(message, *, status_code, retryable)`.

### Errors
| Situation | Behavior |
|---|---|
| Tool raises `ToolError` of any kind (unknown tool, invalid arguments, execution failure) | Returned to the model as `ToolResult(request.id, f"Error: {exc}", is_error=True)`; loop continues |
| `max_iterations` exhausted while the model still requests tools | `MaxIterationsError(max_iterations)`; history rolled back |
| Empty model reply (no text and no tool requests) | `LLMError("The model returned an empty response.")`; history rolled back |
| `llm.send` raises (`LLMError`, `APIError`, `LLMTimeoutError`) | Propagates after rollback |
| Non-`ToolError` exception from a tool (a bug) | Propagates after rollback |

### Test Scenarios (`tests/test_agent_guards.py`, `FakeLLM` + `assert_history_valid` from `tests/fakes.py`)
1. Tool raises `ToolExecutionError`: loop continues; tool message has `is_error=True` and text starting `Error:`; next scripted answer returned.
2. Unknown tool name: result text names the available tools; loop continues.
3. Schema-invalid arguments (`expression=5`): error result returned; the tool function was never called.
4. Two requests in one turn, first fails and second succeeds: both results present, in order, with correct `is_error` flags.
5. `max_iterations=3` with an endless tool-request script: `MaxIterationsError` after exactly 3 LLM calls and 2 tool executions; `max_iterations` attribute is 3; history equals what it was before `run`.
6. `max_iterations=1`: a direct answer works; a tool request raises.
7. `max_iterations=0` or negative raises `ValueError` at construction.
8. Empty model reply raises `LLMError`; history rolled back.
9. `FakeLLM` scripted with `APIError("boom")`: propagates; history rolled back; a following `run` on the same agent works.
10. Rollback after several successful turns: earlier conversation survives a failed later run (history length before == after).
11. `assert_history_valid` holds after every scenario that does not raise.
12. Default `max_iterations` equals `config.DEFAULT_MAX_ITERATIONS`.

## Notes
- **Iteration** = one `llm.send` call. If the model still requests tools after `max_iterations` calls, raise `MaxIterationsError`. The tools requested by that last response are not executed and its assistant turn is not kept (`max_iterations=3` with three tool-request responses means 3 LLM calls, 2 tool executions, then the error).
- **Transactional `run`**: record `start = len(self._messages)` before appending the user message. On any exception (`except BaseException`: truncate `self._messages[start:]`, then re-raise), restore the history. A failed run leaves the conversation as it was.
- `max_iterations` is per `run`, not per conversation.
- In `_dispatch`, catch only `ToolError` per request. A failing tool does not stop the other requests in the same turn; each gets its own result, in order.
- **Imports**: `agent.py` imports from `config`, `errors`, `llm`, `models` and `tools.registry`. Nothing imports `agent.py` except the future `cli.py`. Do not touch `llm.py`, `models.py` or the registry.
- Replace the `# No iteration cap yet: task 4.3 adds MAX_ITERATIONS.` comment in `run`.
- The existing 4.2 dispatch ordering (dispatch first, then append the assistant turn and tool message together) is kept.
- `src/` standards: type hints, docstrings, no `print`, ruff line length 100, `mypy src` clean. Tests are offline and use the fake LLM only.
- Out of scope: retries (6.3), logging (6.2), truncating long tool output (6.4).
- **Spec vs code check**: the History entries for 4.1 and 4.2 mention a `run_turn` function and `DEFAULT_MAX_ITERATIONS`/`MaxIterationsError` bounds in `agent.py`. The code actually has the `Agent` class with no iteration cap. The cap is built in this task. Record in the spec's Deviations table if anything differs.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
