# Spec 1.2: Config Loading

- **Task**: 1.2 `config-loading` · Phase 1 Foundations · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 1.1
- **Branch**: `feature/config-loading`

## Goal
Load settings from the environment (and `.env`) into one immutable `Settings` object, with safe defaults and clear errors. Secrets never appear in messages, `repr()`, or logs.

## Deliverables
1. `src/assistant/config.py`
2. `tests/test_config.py`

## Key Signatures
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

## Behavior / Design Notes
- Environment variables: `LLM_API_KEY`, `MODEL_NAME`, `MAX_ITERATIONS`, `LLM_TIMEOUT_S`, `TOOL_TIMEOUT_S`.
- When `env is None`: call `dotenv.load_dotenv()` (with `override=False`, so real environment variables win), then read `os.environ`. When `env` is given (tests), read only from it and never touch `.env` or the real environment.
- `MODEL_NAME` is required (`ConfigError` if missing or empty). `LLM_API_KEY` is required unless `require_api_key=False` (for a local model such as Ollama that needs no key).
- Validation: `max_iterations >= 1`; both timeouts `> 0`. Numeric parse failures raise `ConfigError` naming the variable (the numeric value may be shown; the API key never).
- Later tasks add fields: `search_api_key` (6.1), `max_retries` and `retry_base_delay_s` (6.3), `max_tool_output_chars` (6.4). Add them in those tasks, not now.
- No module-level `load_settings()` call. Importing `config` must have no side effects.

## Errors
| Situation | Raised | Message (example) |
|---|---|---|
| `MODEL_NAME` missing/empty | `ConfigError` | `MODEL_NAME is not set. Add it to .env (see .env.example).` |
| `LLM_API_KEY` missing/empty and required | `ConfigError` | `LLM_API_KEY is not set. Add it to .env (see .env.example).` |
| `MAX_ITERATIONS=abc` | `ConfigError` | `MAX_ITERATIONS must be an integer, got 'abc'.` |
| `MAX_ITERATIONS=0` | `ConfigError` | `MAX_ITERATIONS must be at least 1.` |
| `LLM_TIMEOUT_S=-1` | `ConfigError` | `LLM_TIMEOUT_S must be greater than 0.` |

## Test Scenarios (Definition of Done)
1. Minimal valid env (`MODEL_NAME`, `LLM_API_KEY`) returns defaults for the other fields.
2. All five variables set returns the overridden values with the right types (`int`, `float`).
3. Missing/empty `MODEL_NAME` raises `ConfigError`.
4. Missing key with `require_api_key=True` raises `ConfigError`; with `require_api_key=False` returns `api_key=None`.
5. Non-numeric and out-of-range numbers raise `ConfigError`.
6. The key never appears in `repr(settings)`, in `str(error)`, or in any error message (use a recognisable fake key such as `sk-test-123` and assert it is absent).
7. `Settings` is frozen (assigning an attribute raises `FrozenInstanceError`).
8. Passing `env={}` does not read the real environment (set a real variable with `monkeypatch` and confirm it is ignored).

## Out of Scope
`.env` file parsing details (delegated to `python-dotenv`), provider-specific settings.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | `MODEL_NAME` / `LLM_API_KEY` "missing or empty" raise `ConfigError` | Values are stripped first, so whitespace-only counts as empty; surrounding whitespace is removed from kept values | A stray space in `.env` should not produce a key or model name that looks set but is invalid. |
| D-02 | Numeric parse failures raise `ConfigError` | A blank optional number (`MAX_ITERATIONS=`) falls back to the default instead of raising | A half-edited `.env` with an empty value should behave like an unset variable. |
| D-03 | Timeouts must be `> 0` | Non-finite timeouts (`nan`, `inf`) raise `ConfigError` ("must be a finite number"); non-numeric timeouts say "must be a number" | `inf` passes `> 0` but would mean "never time out", which breaks the every-call-has-a-timeout rule. |
| D-04 | Example messages for the five error cases | Those five messages are produced exactly; the timeout parse error wording ("must be a number, got ...") is new since the spec only showed the integer case | The spec gave no example for a non-numeric timeout. |
