# Current Feature: config-loading

## Status
In Progress

## Goals
Spec: `context/specs/config-loading.md` · Task 1.2 · Phase 1 Foundations · ~1.0h · Branch: `feature/config-loading` · Depends on: 1.1 (done)

Load settings from the environment (and `.env`) into one immutable `Settings` object, with safe defaults and clear errors. Secrets never appear in messages, `repr()`, or logs.

### Deliverables
1. `src/assistant/config.py`
2. `tests/test_config.py`

### Key Signatures
```python
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_LLM_TIMEOUT_S = 30.0
DEFAULT_TOOL_TIMEOUT_S = 10.0

@dataclass(frozen=True)
class Settings:
    model_name: str
    api_key: str | None = field(default=None, repr=False)   # never shown in repr
    max_iterations: int = DEFAULT_MAX_ITERATIONS
    llm_timeout_s: float = DEFAULT_LLM_TIMEOUT_S
    tool_timeout_s: float = DEFAULT_TOOL_TIMEOUT_S

def load_settings(
    env: Mapping[str, str] | None = None,
    *,
    require_api_key: bool = True,
) -> Settings: ...
```
Existing dependency (from graph): `ConfigError(AssistantError)` in `src/assistant/errors.py` (L63). Import it as `from assistant.errors import ConfigError`.

### Errors
All raised as `ConfigError`, surfaced **to the user** by the CLI (task 5.2, exit code 2). Never returned to the model.

| Situation | Message (example) |
|---|---|
| `MODEL_NAME` missing/empty | `MODEL_NAME is not set. Add it to .env (see .env.example).` |
| `LLM_API_KEY` missing/empty and required | `LLM_API_KEY is not set. Add it to .env (see .env.example).` |
| `MAX_ITERATIONS=abc` | `MAX_ITERATIONS must be an integer, got 'abc'.` |
| `MAX_ITERATIONS=0` | `MAX_ITERATIONS must be at least 1.` |
| `LLM_TIMEOUT_S=-1` | `LLM_TIMEOUT_S must be greater than 0.` |

The numeric value may appear in a message. The API key never does.

### Test Scenarios (Definition of Done) — `tests/test_config.py`
1. Minimal valid env (`MODEL_NAME`, `LLM_API_KEY`) returns defaults for the other fields.
2. All five variables set returns the overridden values with the right types (`int`, `float`).
3. Missing/empty `MODEL_NAME` raises `ConfigError`.
4. Missing key with `require_api_key=True` raises `ConfigError`; with `require_api_key=False` returns `api_key=None`.
5. Non-numeric and out-of-range numbers raise `ConfigError`.
6. The key never appears in `repr(settings)`, in `str(error)`, or in any error message (use a fake key such as `sk-test-123` and assert it is absent).
7. `Settings` is frozen (assigning an attribute raises `FrozenInstanceError`).
8. Passing `env={}` does not read the real environment (set a real variable with `monkeypatch` and confirm it is ignored).

All tests pass `env=` explicitly (offline, no real `.env`, no LLM).

### Out of Scope
`.env` file parsing details (delegated to `python-dotenv`), provider-specific settings.

## Notes
- **Environment variables**: `LLM_API_KEY`, `MODEL_NAME`, `MAX_ITERATIONS`, `LLM_TIMEOUT_S`, `TOOL_TIMEOUT_S`. Defaults match `.env.example` (10, 30, 10).
- **Loading rule**: when `env is None`, call `dotenv.load_dotenv()` with `override=False` (real environment variables win), then read `os.environ`. When `env` is given, read only from it and never touch `.env` or the real environment.
- **No import side effects**: no module-level `load_settings()` call. Importing `config` must do nothing.
- **Validation**: `max_iterations >= 1`; both timeouts `> 0`. Numeric parse failures name the variable.
- **Secrets**: `api_key` uses `field(default=None, repr=False)`. Never log the key, and never put it in an exception message. Secrets come from the environment only.
- **Later fields, not now**: `search_api_key` (6.1), `max_retries` and `retry_base_delay_s` (6.3), `max_tool_output_chars` (6.4).
- **Boundaries**: `config.py` may import `assistant.errors` and `python-dotenv` (already in `requirements.txt`, no new dependency). Nothing else from the package.
- **Judgement calls (spec is silent, decide on `/feature start` and record in Deviations if you add behavior)**: treat a whitespace-only `MODEL_NAME` or `LLM_API_KEY` as empty (strip before checking); `float("nan")` already fails the `> 0` check, but `float("inf")` would pass, so consider rejecting non-finite timeouts.
- **Lint**: ruff `S` rules apply; test fake keys are allowed by the `tests/**` ignore for `S105`/`S106`.
- **Git**: `git add` explicit paths. Branch `feature/config-loading` is created on `/feature start`.
- **Deviations**: record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
- **errors-hierarchy** (task 1.1, 2026-11-30): `src/assistant/errors.py` with `AssistantError` and `ToolError` (+ `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (+ `APIError`, `LLMTimeoutError`, `retryable`), `MaxIterationsError`, `ConfigError`; 24 tests in `tests/test_errors.py`. All four gates green (25 tests passed). No deviations. Open follow-ups: optional drift test listing every subclass (F-1); in task 6.3 read `e.retryable` from the instance, and handle a future `APIError` subclass that sets a class-level `retryable` (W-1). Merged as `673ba70`.
