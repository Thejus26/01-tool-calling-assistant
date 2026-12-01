# Spec 4.3: Loop Guards and Errors

- **Task**: 4.3 `loop-guards-and-errors` · Phase 4 Agent loop · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 4.2, 1.2
- **Branch**: `feature/loop-guards-and-errors`

## Goal
Make the loop safe and predictable: it always ends, a failing tool is reported to the model instead of crashing the run, and a failed run never leaves a corrupted history. See [`../coding-standards.md`](../coding-standards.md) section 5.

## Deliverables
1. `src/assistant/agent.py` (modified)
2. `tests/test_agent_guards.py`

## Key Signatures
```python
class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,    # from config.py
    ) -> None: ...          # ValueError if max_iterations < 1
```

## Behavior / Design Notes
- **Iteration** = one `llm.send` call. If the model **still requests tools after `max_iterations` calls**, raise `MaxIterationsError(max_iterations)`. The tools requested by that last response are **not** executed and its assistant turn is not kept. Example: `max_iterations=3` with three tool-request responses means three LLM calls, two tool executions, then `MaxIterationsError`.
- **Tool errors become results.** In `_dispatch`, catch `ToolError` (only that) per request and return `ToolResult(request.id, f"Error: {exc}", is_error=True)`. Covers unknown tool, invalid arguments, and execution failures. The model sees the error text and can recover. Other exceptions are bugs and propagate.
- **A failing tool does not stop the other requests in the same turn.** Each gets its own result, in order.
- **Empty model reply** (no text and no tool requests): raise `LLMError("The model returned an empty response.")`.
- **Transactional `run`**: remember `start = len(self._messages)` before appending the user message. If `run` raises **anything** (`except BaseException`: restore then re-raise), truncate the history back to `start`. A failed run leaves the conversation exactly as it was, so the next `run` starts from a valid state.
- Errors from `llm.send` (`LLMError`, `APIError`, `LLMTimeoutError`) propagate after the rollback.
- `max_iterations` is per `run`, not per conversation.

## Errors
| Situation | Behavior |
|---|---|
| Tool raises `ToolError` of any kind | Returned to the model as `Error: ...` with `is_error=True` |
| `max_iterations` exhausted | `MaxIterationsError`, history rolled back |
| Empty model reply | `LLMError`, history rolled back |
| `llm.send` raises | Propagates, history rolled back |
| Tool raises a non-`ToolError` bug | Cannot happen through the registry (it wraps), but if it does it propagates with rollback |

## Test Scenarios (Definition of Done)
1. Tool raises `ToolExecutionError`: the loop continues; history contains a tool message with `is_error=True` and text starting `Error:`; the model's next scripted answer is returned.
2. Unknown tool name: result text names the available tools; the loop continues.
3. Schema-invalid arguments (`expression=5`): error result returned; the tool function was never called.
4. Two requests in one turn where the first fails and the second succeeds: both results present, in order, with correct `is_error` flags.
5. `max_iterations=3` with an endless tool-request script: `MaxIterationsError` after exactly 3 LLM calls and 2 tool executions; `max_iterations` attribute is 3; the history equals what it was before `run`.
6. `max_iterations=1` and a direct answer works; `max_iterations=1` with a tool request raises.
7. `max_iterations=0` (or negative) raises `ValueError` at construction.
8. Empty model reply raises `LLMError`; history rolled back.
9. `FakeLLM` scripted with `APIError("boom")`: propagates; history rolled back; a following `run` on the same agent works.
10. Rollback after several successful turns: earlier conversation survives a failed later run (history length before == after).
11. `assert_history_valid` holds after every scenario that does not raise.
12. Default `max_iterations` equals `config.DEFAULT_MAX_ITERATIONS`.

## Out of Scope
Retries (6.3), logging (6.2), truncating long tool output (6.4).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Empty reply = no text and no tool requests | Whitespace-only text also counts as empty (`text.strip()`) | A reply of spaces is no more an answer than an empty string |
| D2 | `agent.py` modified, `tests/test_agent_guards.py` added | Also updated `tests/test_agent_dispatch.py::test_failing_tool_leaves_history_valid_and_agent_reusable` | It asserted that `ToolError` propagates, which 4.3 intentionally changes; it now asserts the error result reaches the model |
| D3 | Loop described as one `run` body | Split into `run` (rollback wrapper) and `_loop` (iterations) | Keeps the `except BaseException` rollback separate from the loop logic |
