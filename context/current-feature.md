# Current Feature: llm-interface-and-fake

## Status
In Progress (implementation done, gates green; awaiting `/feature test` and `/feature review`)

## Goals
Task 2.1 · Spec: `context/specs/llm-interface-and-fake.md` · Branch: `feature/llm-interface-and-fake` · Depends on: 1.1 (done)

Define the provider-neutral data types and the `LLMClient` protocol the agent loop talks to, plus a scripted `FakeLLM` for tests, so the whole loop can be built with no API key.

### Deliverables
1. `src/assistant/models.py`: shared data types (imports nothing from the package).
2. `src/assistant/llm.py`: the `LLMClient` protocol only (real client arrives in 5.1).
3. `tests/fakes.py`: `FakeLLM`, `FakeCall` and builder helpers.
4. `tests/conftest.py`: fixtures that expose the fakes.
5. `tests/test_models.py` and `tests/test_fake_llm.py`.

### Key Signatures
```python
# models.py  (all frozen dataclasses)
ToolSchema(name: str, description: str, parameters: dict[str, Any])   # JSON Schema, "type": "object"
ToolRequest(id: str, name: str, arguments: dict[str, Any])
ToolResult(tool_request_id: str, content: str, is_error: bool = False)
Role = Literal["user", "assistant", "tool"]
Message(role: Role, content: str = "",
        tool_requests: tuple[ToolRequest, ...] = (),   # assistant only
        tool_results: tuple[ToolResult, ...] = ())     # tool only
    @classmethod user(cls, text: str) -> Message
    @classmethod assistant(cls, text: str = "", tool_requests: Sequence[ToolRequest] = ()) -> Message
    @classmethod tool(cls, results: Sequence[ToolResult]) -> Message
LLMResponse(text: str = "", tool_requests: tuple[ToolRequest, ...] = ())
    @property has_tool_requests -> bool

# llm.py
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

# tests/fakes.py
FakeCall(messages: tuple[Message, ...], tools: tuple[ToolSchema, ...], system: str | None)   # frozen
class FakeLLM:
    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None
    calls: list[FakeCall]
    @property remaining -> int
    def send(self, messages, tools, *, system=None) -> LLMResponse
text_response(text: str) -> LLMResponse
tool_response(*requests: ToolRequest, text: str = "") -> LLMResponse
tool_request(name: str, arguments: dict[str, Any], id: str = "call_1") -> ToolRequest
```

### Errors
- `ValueError` for invalid `Message` construction (programmer error, not an `AssistantError`).
- `FakeLLM` re-raises any scripted `Exception` (e.g. `APIError`, `LLMTimeoutError`) to the caller; the loop (4.3) decides how to surface it.
- `AssertionError("FakeLLM script exhausted")` when the script is empty, so a runaway loop fails loudly.

### Test Scenarios (Definition of Done)
1. `Message.user("hi")`, `.assistant("x")`, `.assistant("", [req])`, `.tool([result])` build correctly. Empty user text, a tool message without results and an assistant with results each raise `ValueError`.
2. `LLMResponse.has_tool_requests` is true only when requests are present.
3. `FakeLLM` returns scripted responses in order and records one `FakeCall` per `send`.
4. `FakeLLM` raises a scripted exception, and raises `AssertionError` when exhausted.
5. `calls[0].messages` is unchanged after the caller appends to its own list (snapshot proof).
6. `client: LLMClient = FakeLLM([...])` type-checks (run `mypy src tests` once locally; the gate is `mypy src`).
7. `models.py` has no imports from other `assistant` modules (assert via `ast` or source inspection).

### Gates (all through `.venv`)
`pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src` all clean.

## Notes
- **Synchronous** API only; no `async`.
- History is provider-neutral: one assistant turn with N tool requests is followed by **one** `role="tool"` message carrying N results (same order, matching IDs). The real client (5.1) translates to each provider's wire format.
- `Message.__post_init__` validates: `user` has non-empty `content` and no requests/results; `assistant` has no `tool_results`; `tool` has at least one result, no `content`, no `tool_requests`.
- `FakeLLM.send` pops the next scripted item, stores `tuple(messages)` (a snapshot, not a live reference) in `calls`, raises if the item is an `Exception`.
- **Deviation from roadmap wording**: `FakeLLM` lives in `tests/fakes.py` (`from tests.fakes import ...`), not in `conftest.py`, which only provides fixtures.
- `LLMClient` is a `typing.Protocol`: `FakeLLM` and the real client satisfy it structurally, no inheritance.
- **Import direction**: `models.py` imports nothing from the package. `llm.py` imports `models` only. `tests/fakes.py` imports `models`. Nothing here imports `errors` or `config`.
- Standards: type hints on every signature, one-line docstrings on public items, `X | None` not `Optional`, no `print`, ruff line length 100, `mypy --strict` clean. Use `from __future__ import annotations` or quoted return types for the `Message` classmethods.
- Out of scope: real provider client (5.1), tool registry (3.1), loop (4.x), streaming.
- Record any deviations in the spec's **Deviations** table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
- **errors-hierarchy** (task 1.1, 2026-11-30): `src/assistant/errors.py` with `AssistantError` and `ToolError` (+ `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (+ `APIError`, `LLMTimeoutError`, `retryable`), `MaxIterationsError`, `ConfigError`; 24 tests in `tests/test_errors.py`. All four gates green (25 tests passed). No deviations. Open follow-ups: optional drift test listing every subclass (F-1); in task 6.3 read `e.retryable` from the instance, and handle a future `APIError` subclass that sets a class-level `retryable` (W-1). Merged as `673ba70`.
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
