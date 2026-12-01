# Current Feature: agent-loop-core

## Status
In Progress

## Goals
Task 4.1 (`context/specs/agent-loop-core.md`), branch `feature/agent-loop-core`, ~1.5h. Depends on 2.1 (done).

The smallest working `Agent`: it keeps a message history, sends it to the LLM, and returns the model's text when there is no tool request. This is the skeleton that 4.2 (tool dispatch) and 4.3 (guards and errors) grow into the full loop.

### Deliverables
1. `src/assistant/agent.py`
2. `tests/test_agent_core.py`

### Key Signatures
```python
DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)

class Agent:
    def __init__(self, llm: LLMClient, *, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None: ...

    @property
    def history(self) -> tuple[Message, ...]: ...      # read-only snapshot

    def run(self, user_input: str) -> str: ...
    def reset(self) -> None: ...                       # clear the history
```

Existing code the agent builds on (verified from the graph and source slices):
```python
# assistant/llm.py
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

# assistant/models.py  (all frozen dataclasses)
Message.user(text) / Message.assistant(text="", tool_requests=()) / Message.tool(results)
LLMResponse(text: str = "", tool_requests: tuple[ToolRequest, ...] = ())
LLMResponse.has_tool_requests   # a @property, not a method

# tests/fakes.py
FakeLLM(script: Sequence[LLMResponse | Exception])   # .calls: list[FakeCall], .remaining
FakeCall(messages: tuple[Message, ...], tools: tuple[ToolSchema, ...], system: str | None)
text_response(text) / tool_response(*requests, text="") / tool_request(name, arguments, id="call_1")
# tests/conftest.py: fixture make_fake_llm(script) -> FakeLLM
```

### Behavior
`run(user_input)`:
1. Reject empty or whitespace-only input with `ValueError` before anything is appended. `Message.user` only rejects the empty string, so the agent must check `user_input.strip()` itself.
2. Append `Message.user(user_input)`.
3. Call `self._llm.send(self._messages, tools=[], system=self._system_prompt)`.
4. No tool requests: append `Message.assistant(response.text)` and return `response.text`.
5. Tool requests present: raise `NotImplementedError("Tool dispatch is added in 4.2")` (deliberate placeholder for this task only).

History persists across `run` calls (a conversation). `reset()` clears it. `history` returns a tuple copy.

### Errors
| Situation | Raised | Surfaced |
|---|---|---|
| Empty or whitespace-only input | `ValueError` | to the caller, history unchanged |
| `llm.send` raises | propagates unchanged (guards come in 4.3) | to the caller |
| Response has tool requests | `NotImplementedError` | placeholder, removed in 4.2 |

### Test Scenarios (Definition of Done)
Use `FakeLLM` from `tests/fakes.py` (never a real LLM).
1. Direct answer: `run("hi")` returns the scripted text; `fake.calls` has exactly one call.
2. History after one run is `[user("hi"), assistant(text)]` in that order.
3. A second `run` on the same agent sends the full earlier history to the LLM (inspect `fake.calls[1].messages`).
4. `system` passed to the LLM equals the configured prompt; a custom prompt overrides the default.
5. `tools` passed to the LLM is empty in this task.
6. `reset()` empties the history.
7. `history` cannot mutate agent state (it is a tuple; changing a copy has no effect).
8. Empty and whitespace-only input raise `ValueError` and leave the history unchanged.
9. A scripted response with tool requests raises `NotImplementedError` (this test is deleted in 4.2).

## Notes
- **Boundaries**: `agent.py` imports only `assistant.llm` (`LLMClient`) and `assistant.models` (`Message`). No provider code, no registry yet, no `config`. Nothing imports `agent` yet.
- **Snapshots**: `FakeLLM` snapshots `messages` into a tuple at call time, so passing the internal list is safe for tests, but keep `self._messages` private.
- **Logging**: none at this stage (logging is task 6.2). No `print`.
- **Standards**: type hints on all signatures, one-line docstrings on the module, class and public methods, ruff line length 100, `mypy --strict` clean on `src`. Test module is `tests/test_agent_core.py`.
- **Out of scope**: tool dispatch (4.2), iteration limit and error handling (4.3), logging (6.2), streaming.
- **Deviations**: record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
