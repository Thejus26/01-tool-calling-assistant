# Spec 1.1: Errors Hierarchy

- **Task**: 1.1 `errors-hierarchy` · Phase 1 Foundations · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 0.1
- **Branch**: `feature/errors-hierarchy`

## Goal
One small exception tree rooted at `AssistantError`, so every layer raises and catches precise errors. The agent loop will catch `ToolError` (and return it to the model) but let everything else escape to the CLI. See [`../coding-standards.md`](../coding-standards.md) section 4.

## Deliverables
1. `src/assistant/errors.py`
2. `tests/test_errors.py`

## Key Signatures
```python
class AssistantError(Exception):
    """Base class for all assistant errors."""

class ToolError(AssistantError):
    def __init__(self, message: str, *, tool_name: str | None = None) -> None: ...
    tool_name: str | None

class UnknownToolError(ToolError): ...
class InvalidArgumentsError(ToolError): ...
class ToolExecutionError(ToolError): ...

class LLMError(AssistantError):
    retryable: bool = False            # class attribute, overridden below

class APIError(LLMError):
    def __init__(self, message: str, *, status_code: int | None = None,
                 retryable: bool = False) -> None: ...
    status_code: int | None
    retryable: bool                    # instance attribute

class LLMTimeoutError(LLMError):
    retryable = True

class MaxIterationsError(AssistantError):
    def __init__(self, max_iterations: int) -> None: ...
    max_iterations: int

class ConfigError(AssistantError): ...
```

## Behavior / Design Notes
- `ToolError` messages are written for the **model** to read: one plain sentence, no traceback, no file paths, no secrets.
- `MaxIterationsError` builds its own message: `"Stopped after {n} model calls without a final answer."`
- `retryable` on `LLMError` is what the retry wrapper in 6.3 checks. Only transient failures (timeouts, 429, 5xx, connection errors) are retryable.
- Keep the module free of imports from the rest of the package.

## Errors
This task defines them. No other behavior.

## Test Scenarios (Definition of Done)
1. Every class is a subclass of `AssistantError`; `UnknownToolError`, `InvalidArgumentsError` and `ToolExecutionError` are subclasses of `ToolError`; `APIError` and `LLMTimeoutError` of `LLMError`.
2. `str(error)` returns the message for each class; `ToolError(...).tool_name` defaults to `None` and stores the given name.
3. `APIError("x", status_code=429, retryable=True)` exposes both attributes; defaults are `None` and `False`.
4. `LLMTimeoutError("x").retryable is True`; `LLMError("x").retryable is False`.
5. `MaxIterationsError(5).max_iterations == 5` and the message mentions `5`.
6. `except AssistantError` catches every class above; `except ToolError` does not catch `LLMError`.
7. `raise ToolExecutionError("x") from original` keeps `__cause__`.

## Out of Scope
Where each error is raised or caught (later tasks).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
