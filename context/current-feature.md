# Current Feature: tool-dispatch-in-loop

## Status
In Progress

## Goals
Task 4.2 · Phase 4 · branch `feature/tool-dispatch-in-loop` · spec `context/specs/tool-dispatch-in-loop.md`.
Turn `Agent.run` into the real loop: when the model requests tools, run them through the `ToolRegistry`, append the results to the history, call the model again, and stop on a plain-text answer.

### Deliverables
1. `src/assistant/agent.py` (modified): `Agent` takes a `ToolRegistry`; `run` loops; new `_dispatch`.
2. `tests/test_agent_dispatch.py` (new): scenarios 1-8 below.
3. `tests/fakes.py` (modified): add `assert_history_valid(history)`.
4. `tests/test_agent_core.py` (modified): pass a registry to `Agent(...)`, delete `test_tool_request_raises_not_implemented`, and change `test_no_tools_are_sent_yet` to assert `tools == registry.schemas()`.

### Key Signatures
Existing (`src/assistant/agent.py`): `DEFAULT_SYSTEM_PROMPT`, `Agent.history -> tuple[Message, ...]`, `Agent.run(user_input: str) -> str`, `Agent.reset() -> None`. Current `run` raises `ValueError` on blank input, appends `Message.user`, calls `self._llm.send(self._messages, tools=[], system=...)`, raises `NotImplementedError` on tool requests (to be removed).

```python
class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None: ...
    # history, run, reset keep their signatures

    def _dispatch(self, requests: Sequence[ToolRequest]) -> Message: ...  # role="tool" message
```

Dependencies (existing, unchanged):
- `ToolRegistry.schemas() -> list[ToolSchema]`; `ToolRegistry.execute(name: str, arguments: dict[str, Any]) -> str` (validates arguments, raises only `ToolError` subclasses).
- `Message.user/assistant(text, tool_requests)/tool(results)`; `ToolRequest(id, name, arguments)`; `ToolResult(tool_request_id, content, is_error=False)`; `LLMResponse.has_tool_requests`.
- `LLMClient.send(messages, tools, *, system=None) -> LLMResponse`.
- Test helpers: `FakeLLM(script)` with `.calls: list[FakeCall(messages, tools, system)]`, `text_response`, `tool_response(*requests, text="")`, `tool_request(name, arguments, id="call_1")`.

### Loop
```
append user message
while True:
    response = llm.send(history, registry.schemas(), system=...)
    if not response.has_tool_requests:
        append assistant(response.text); return response.text
    append assistant(response.text, response.tool_requests)   # BEFORE the results
    append _dispatch(response.tool_requests)                  # one tool message, N results
```
- `_dispatch` runs requests in the order given and returns one `Message.tool(...)` with one `ToolResult(request.id, output)` per request.
- Pass `registry.schemas()` to every `send` call.

### Errors
- Unchanged from 4.1: blank input raises `ValueError`; `LLMError` subclasses propagate.
- `ToolError` is NOT handled here and propagates (handled in 4.3).
- The loop is unbounded until 4.3 adds `MAX_ITERATIONS` / `MaxIterationsError`. Only the happy path is tested.

### Test Scenarios (Definition of Done)
`FakeLLM` plus a registry with a fake `add`/`echo` tool; all tests in `tests/test_agent_dispatch.py`.
1. One tool call then answer: history is `[user, assistant(tool_requests=[r1]), tool([result(r1.id)]), assistant(final)]`; the tool ran once with the model's arguments; the final text is returned.
2. The second LLM call receives the tool result (`fake.calls[1].messages[-1]`).
3. Two tool requests in one turn: both run in order; the tool message holds two results with matching IDs in the same order.
4. Chained turns (tool, tool, answer): three LLM calls; history grows correctly each time.
5. The assistant turn with tool requests keeps its `text`.
6. Every `fake.calls[i].tools == registry.schemas()`.
7. `assert_history_valid(history)` in `tests/fakes.py`: every assistant message with N requests is immediately followed by a tool message with N results, IDs matching in order. Run it at the end of tests 1, 3 and 4.
8. Arguments reach the tool exactly as the model sent them (after schema validation).

Gate: `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` all clean via `.venv`.

## Notes
### Boundaries
- Import direction: `agent.py` imports `llm`, `models` and `tools.registry`. `tools/` must not import `agent`.
- No new dependencies, no config values, no logging (6.2), no truncation (6.4), no parallel execution.
- Network timeouts are not relevant here: the fake LLM and fake tools are offline.
- Out of scope: handling `ToolError`, iteration cap, rollback on failure (4.3).

### Discrepancy to be aware of
- The History entry for **agent-loop-core** below mentions `TurnResult`, `run_turn`, `DEFAULT_MAX_ITERATIONS` and `MaxIterationsError`. None of these exist in the repo: commit `30832ea` added only the `Agent` class and `tests/test_agent_core.py`, and `errors.py` has `MaxIterationsError` but `agent.py` does not use it. This brief follows the actual code and the spec, so no `run_turn` or `TurnResult` is expected.
- The graphify graph (485 nodes) predates this change. Re-run the graphify update after the feature completes.
- Fill the spec's **Deviations** table after implementation. `spec-roadmap.md` is not edited by `/feature complete`.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
