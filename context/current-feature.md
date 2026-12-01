# Current Feature: tool-registry

## Status
In Progress

## Goals
Task 3.1 (Phase 3 Tools, ~2.0h). Spec: [`context/specs/tool-registry.md`](specs/tool-registry.md). Branch: `feature/tool-registry`.

One place that holds every tool: its JSON schema (sent to the model) and its Python function. The registry validates the model's arguments against the schema and turns every failure into a `ToolError`, so the agent loop has a single safe call: `registry.execute(name, arguments)`.

### Deliverables
1. `src/assistant/tools/__init__.py` (module docstring only; `build_default_registry` arrives in 5.2)
2. `src/assistant/tools/registry.py`
3. `tests/test_registry.py`

### Key Signatures
Existing (do not change):
```python
# src/assistant/models.py
@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]

# src/assistant/errors.py
class ToolError(AssistantError):
    def __init__(self, message: str, *, tool_name: str | None = None) -> None: ...  # sets .tool_name
class UnknownToolError(ToolError): ...
class InvalidArgumentsError(ToolError): ...
class ToolExecutionError(ToolError): ...
```
New:
```python
ToolFunction = Callable[..., str]      # called with validated arguments as keyword arguments

class ToolRegistry:
    def register(self, schema: ToolSchema, func: ToolFunction) -> None: ...
    def schemas(self) -> list[ToolSchema]: ...         # registration order
    def names(self) -> list[str]: ...
    def __contains__(self, name: str) -> bool: ...
    def execute(self, name: str, arguments: dict[str, Any]) -> str: ...
```

### Errors
| Error | Raised when | Surfaced as |
|---|---|---|
| `ValueError` | bad/duplicate name, non-object or invalid JSON Schema at `register` | programmer error, crashes at startup (never reaches the model) |
| `UnknownToolError` | name not registered. Message: `Unknown tool 'x'. Available tools: a, b.` | tool result text to the model (handled in 4.3) |
| `InvalidArgumentsError` | `arguments` not a `dict`, or schema validation fails. One-line message from the first up to 3 errors, e.g. `Invalid arguments for 'calculator': 'expression' is a required property.` | tool result text to the model |
| `ToolExecutionError` | tool raises a non-`ToolError` `Exception` (`from exc`, message `Tool 'x' failed: ZeroDivisionError: ...`), or returns a non-`str` (`Tool 'x' returned a non-text result.`) | tool result text to the model |
| `ToolError` raised by the tool | passes through unchanged; set `tool_name` if missing | tool result text to the model |

`BaseException` (e.g. `KeyboardInterrupt`) is never caught.

### Test Scenarios (Definition of Done) — `tests/test_registry.py`
Small fake tools: echo, adder (two ints), one raising `ZeroDivisionError`, one raising `ToolExecutionError`, one returning `5`. No LLM and no network needed here.
1. Register and execute a valid call; the string result is returned unchanged.
2. `schemas()` and `names()` return registration order; `"echo" in registry` works.
3. Duplicate name, bad name, non-object schema, invalid JSON Schema each raise `ValueError`.
4. Unknown tool raises `UnknownToolError`; the message lists available tools.
5. Missing required argument, wrong type (`"2"` for an integer), and extra argument each raise `InvalidArgumentsError` with a readable message.
6. Non-dict `arguments` (e.g. a list) raises `InvalidArgumentsError`.
7. `ZeroDivisionError` in a tool becomes `ToolExecutionError` with `__cause__` set; a tool raising `ToolExecutionError` passes through with the same message.
8. A tool returning a non-string becomes `ToolExecutionError`.
9. `KeyboardInterrupt` raised inside a tool is not swallowed.

Done when: `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` are all clean through `.venv`.

## Notes
- **Decision D-4 resolved**: `jsonschema.Draft202012Validator`. `jsonschema==4.26.0` and `types-jsonschema` are already pinned in `requirements.txt` / `requirements-dev.txt` and installed in `.venv`; no new dependency.
- **Import direction**: `tools/registry.py` imports from `assistant.models` (`ToolSchema`) and `assistant.errors` only. It must not import `llm`, `config`, or `agent`.
- **Safety**: the registry executes nothing the model sends except by calling the registered function with schema-validated keyword arguments. No `eval`/`exec`/`shell=True`. Every tool schema must set `additionalProperties: false` so extra keys are rejected, not passed to `func`.
- **Name rule**: `^[a-zA-Z0-9_-]{1,64}$`. `parameters` must pass `Draft202012Validator.check_schema` and have `"type": "object"`.
- **Order of `execute` steps**: unknown name, then dict check + validate, then call, then pass-through of `ToolError`, then wrap other `Exception`, then check return type.
- **Logging**: use `logger = logging.getLogger(__name__)`; log tool name and latency only, never argument values (structured logging pass is task 6.2). No `print`.
- **Config/timeouts**: none here. Pure-Python tools get no timeout; network tools (3.3, 6.1) set their own.
- **Out of scope**: concrete tools (3.2, 3.3, 6.1), truncating long output (6.4), `build_default_registry` (5.2).
- **Deviations**: record in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
- **errors-hierarchy** (task 1.1, 2026-11-30): `src/assistant/errors.py` with `AssistantError` and `ToolError` (+ `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (+ `APIError`, `LLMTimeoutError`, `retryable`), `MaxIterationsError`, `ConfigError`; 24 tests in `tests/test_errors.py`. All four gates green (25 tests passed). No deviations. Open follow-ups: optional drift test listing every subclass (F-1); in task 6.3 read `e.retryable` from the instance, and handle a future `APIError` subclass that sets a class-level `retryable` (W-1). Merged as `673ba70`.
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
