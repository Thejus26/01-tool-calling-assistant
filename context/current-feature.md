# Current Feature: retries-and-timeouts

## Status
In Progress

## Goals
Task 6.3 · Phase 6 · Spec: [`context/specs/retries-and-timeouts.md`](specs/retries-and-timeouts.md) · Branch: `feature/retries-and-timeouts` · Depends on 5.1.

Survive transient API trouble (429, 5xx, timeouts, dropped connections) with a small bounded retry, and never retry errors that cannot succeed (bad request, bad key). Timeouts already exist (5.1); audit them and add the retry wrapper.

### Deliverables
1. `src/assistant/llm.py` (modify): add `RetryingLLMClient`; `build_llm_client` returns it wrapping `GroqClient`.
2. `src/assistant/config.py` (modify): `Settings.max_retries` (`MAX_RETRIES`, default 3, min 0) and `Settings.retry_base_delay_s` (`RETRY_BASE_DELAY_S`, default 1.0, > 0).
3. `.env.example` (modify): add commented `# MAX_RETRIES=3` and `# RETRY_BASE_DELAY_S=1`.
4. `tests/test_retries.py` (new); extend `tests/test_config.py`.
5. Update the two existing tests affected by the wrapper (see Notes > Affected existing tests).
6. Fill in the spec's `Deviations` table with the timeout-audit result.

### Key Signatures
Existing (verified via graphify + slice reads):
```python
# src/assistant/llm.py
class LLMClient(Protocol):                                   # L28
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...
class GroqClient: ...                                        # L179
def build_llm_client(settings: Settings) -> LLMClient:       # L293, currently `return GroqClient(settings)`

# src/assistant/errors.py
class LLMError(AssistantError):  retryable: bool = False     # L28
class APIError(LLMError):  __init__(message, *, status_code=None, retryable=False)
class LLMTimeoutError(LLMError):  retryable = True

# src/assistant/config.py
DEFAULT_MAX_ITERATIONS = 10; DEFAULT_LLM_TIMEOUT_S = 30.0; DEFAULT_TOOL_TIMEOUT_S = 10.0
def _parse_int(env, name, default, *, minimum) -> int
def _parse_positive_float(env, name, default) -> float
```
New:
```python
# src/assistant/config.py
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY_S = 1.0
# Settings gains (frozen dataclass, after tool_timeout_s, with defaults):
#   max_retries: int = DEFAULT_MAX_RETRIES
#   retry_base_delay_s: float = DEFAULT_RETRY_BASE_DELAY_S
# load_settings adds:
#   max_retries=_parse_int(env, "MAX_RETRIES", DEFAULT_MAX_RETRIES, minimum=0)
#   retry_base_delay_s=_parse_positive_float(env, "RETRY_BASE_DELAY_S", DEFAULT_RETRY_BASE_DELAY_S)

# src/assistant/llm.py
MAX_RETRY_DELAY_S = 30.0

class RetryingLLMClient:                       # satisfies LLMClient
    def __init__(
        self,
        inner: LLMClient,
        *,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_s: float = DEFAULT_RETRY_BASE_DELAY_S,
        sleep: Callable[[float], None] = time.sleep,    # injected so tests never wait
    ) -> None: ...
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

def build_llm_client(settings: Settings) -> LLMClient:
    return RetryingLLMClient(GroqClient(settings),
                             max_retries=settings.max_retries,
                             base_delay_s=settings.retry_base_delay_s)
```
`llm.py` already imports `time`, `logging`, `Sequence`; add `Callable` (from `collections.abc`) and the two `DEFAULT_*` constants from `assistant.config`. Import direction stays `llm -> config, errors, models`.

### Errors
No new exception class.
- Retryable `LLMError` (`APIError(retryable=True)`: 429, >=500, Groq 400 `failed_generation`; `LLMTimeoutError`; retryable transport errors): retried up to `max_retries` times, then the **last error is re-raised unchanged** (same object, so the CLI exit-code mapping still works; the CLI/agent surface it to the user, never to the model).
- Non-retryable `LLMError` (401/403/other 4xx, empty-response `LLMError`), `ConfigError`, and any non-`LLMError` exception (e.g. `ValueError`): propagate immediately, no sleep.
- Tool errors are untouched (tool retries are out of scope).

### Tool Schema
Not applicable (no tool change).

### Test Scenarios (Definition of Done)
`tests/test_retries.py` uses `sleep=recorded.append` and a scripted inner client (fake `LLMClient` that pops items: an exception is raised, an `LLMResponse` is returned; counts calls).
1. First-try success: one inner call, `recorded == []`.
2. `APIError(retryable=True)` twice then success: 3 inner calls, `recorded == [1.0, 2.0]` (`base_delay_s=1.0`).
3. Retryable error forever (`max_retries=3`): 4 inner calls, last error raised (identity check), `len(recorded) == 3`.
4. `APIError("...", status_code=401, retryable=False)`: raised immediately, 1 call, no sleep.
5. `LLMTimeoutError` is retried; `LLMError("empty")` (retryable False) is not.
6. Delay capped: `base_delay_s=100.0` -> every recorded delay `== MAX_RETRY_DELAY_S` (30.0).
7. `max_retries=0`: exactly one attempt, no sleep, error propagates.
8. `ValueError` (and `ConfigError`) propagate immediately, 1 call, no sleep.
9. Each retry emits exactly one `WARNING` (caplog) matching `llm_retry attempt=1/3 delay_s=1.0 error_type=APIError`; the API key / error message text never appears in the logs.
10. `build_llm_client(settings)` returns a `RetryingLLMClient` whose inner is a `GroqClient` and whose retries/base delay come from settings (assert via public read-only attributes `inner`, `max_retries`, `base_delay_s`).
11. `tests/test_config.py`: defaults (3 / 1.0); `MAX_RETRIES=0` accepted; `MAX_RETRIES=-1`, `MAX_RETRIES=abc`, `RETRY_BASE_DELAY_S=0`, `=-1`, `=nan` raise `ConfigError`.
12. Source scan: no file under `src/` contains `timeout=None` (read via `pathlib`, not shell).
Also: the wrapper satisfies `LLMClient` (callable `send`, same signature), and `system=` is forwarded to the inner client.

## Notes
### Design
- Total attempts = `1 + max_retries`. After a failed attempt `attempt` (0-based) that is a retryable `LLMError` **and** attempts remain, sleep `min(base_delay_s * 2**attempt, MAX_RETRY_DELAY_S)` then retry. Do not sleep after the final failed attempt.
- Log each retry at `WARNING` with the logger `assistant.llm`: `llm_retry attempt=%d/%d delay_s=%.1f error_type=%s` (`attempt` is 1-based in the log: first retry logs `1/max_retries`; `error_type=type(exc).__name__`). Never log the exception message, headers or key.
- The wrapper is the **only** place that sleeps; the agent loop knows nothing about retries.
- No jitter in this version (single client, single user, no thundering herd): record as a deliberate simplification in a docstring and Deviations.
- Do not wrap `ConfigError` raised at construction: `GroqClient(settings)` is built first; its `ConfigError` still surfaces from `build_llm_client` as before (existing test at `tests/test_llm_client.py:531`).
- Catch only `LLMError`; no bare `except`, no swallowing. Re-raise with bare `raise` so the traceback and identity are kept.

### Boundaries
- Edits only in `src/assistant/llm.py`, `src/assistant/config.py`, `.env.example`, tests, and the spec's Deviations table. `agent.py`, `cli.py`, tools and `errors.py` are not modified.
- Config: `MAX_RETRIES` default 3 (min 0), `RETRY_BASE_DELAY_S` default 1.0 (>0, finite); `MAX_RETRY_DELAY_S = 30.0` is a module constant in `llm.py`, not configurable.
- Worst-case added wait with defaults: 1 + 2 + 4 = 7 s; with `LLM_TIMEOUT_S=30` the worst case is about 4 x 30 s + 7 s per model call (per-attempt timeouts, no total deadline: out of scope).
- Out of scope: jitter, `Retry-After` handling, circuit breakers, retrying tool calls, per-request deadlines across retries.

### Affected existing tests (update, do not weaken)
- `tests/test_llm_client.py:537-542` `test_build_llm_client_satisfies_protocol` asserts `isinstance(client, GroqClient)`; change to expect `RetryingLLMClient` and check `client.inner` is a `GroqClient`.
- `tests/test_cli.py:32-43` `_isolated_environment` clears env vars by name; add `"MAX_RETRIES"` and `"RETRY_BASE_DELAY_S"` so a developer's shell cannot leak into CLI tests.
- `tests/test_cli.py` monkeypatches `cli.build_llm_client` with fakes, so it is otherwise unaffected.

### Timeout audit (record in spec Deviations)
Findings from graphify + grep, to be confirmed during implementation:
- LLM: `src/assistant/llm.py:235` `timeout=self._timeout_s` (from `settings.llm_timeout_s`); timeout mapped to `LLMTimeoutError` at L168-171.
- Weather: `src/assistant/tools/weather.py:120` `timeout=timeout_s`; wired from `settings.tool_timeout_s` (`tools/__init__.py:18`).
- Search: `src/assistant/tools/web_search.py:285` `timeout=timeout_s`; wired from `settings.tool_timeout_s` (`tools/__init__.py:26`).
- CLI: `src/assistant/cli.py:163` `httpx.Client(timeout=settings.tool_timeout_s)` (client default for tools).
- No `timeout=None` found in `src/`. A float timeout applies per phase (connect/read/write/pool), not as a total deadline: note this limitation.

### Rules reminder
All Python through `.venv` (`.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`). Tests never call a real LLM. Type hints on all signatures, docstrings on public classes/functions, no `print` in library code.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GroqClient` in `src/assistant/llm.py` (`httpx`, OpenAI-compatible chat completions, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
- **structured-logging-pass** (task 6.2, 2026-12-02): added single-line `key=value` logging (`run_start`, `llm_call`, `tool_call`, `tool_error`, `run_end`, `run_failed`) and `summarize_arguments` in `src/assistant/agent.py`, removed duplicate `tool=` log from `src/assistant/tools/registry.py`, and added `tests/test_logging.py`. Merged as `0e1b17a`.
