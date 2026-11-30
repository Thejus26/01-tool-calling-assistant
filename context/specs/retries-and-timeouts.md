# Spec 6.3: Retries and Timeouts

- **Task**: 6.3 `retries-and-timeouts` · Phase 6 Third tool & hardening · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 5.1
- **Branch**: `feature/retries-and-timeouts`

## Goal
Survive transient API trouble (rate limits, 5xx, timeouts, dropped connections) with a small, bounded retry, and never retry errors that cannot succeed (bad request, bad key). Timeouts already exist (5.1); this task audits them and adds the retry wrapper.

## Deliverables
1. `src/assistant/llm.py` (modified): `RetryingLLMClient`; `build_llm_client` returns the wrapped client.
2. `src/assistant/config.py` (modified): `max_retries` (`MAX_RETRIES`, default 3, minimum 0) and `retry_base_delay_s` (`RETRY_BASE_DELAY_S`, default 1.0, greater than 0).
3. `.env.example`: commented `# MAX_RETRIES=3`, `# RETRY_BASE_DELAY_S=1`.
4. `tests/test_retries.py`; extend `tests/test_config.py`.

## Key Signatures
```python
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY_S = 1.0
MAX_RETRY_DELAY_S = 30.0

class RetryingLLMClient:                       # satisfies LLMClient
    def __init__(
        self,
        inner: LLMClient,
        *,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_s: float = DEFAULT_RETRY_BASE_DELAY_S,
        sleep: Callable[[float], None] = time.sleep,     # injected so tests do not wait
    ) -> None: ...

    def send(self, messages, tools, *, system=None) -> LLMResponse: ...
```

## Behavior / Design Notes
- Total attempts = `1 + max_retries`. After a failure that is `LLMError` **with `retryable=True`**, wait `min(base_delay_s * 2**attempt, MAX_RETRY_DELAY_S)` seconds (`attempt` starts at 0) and try again. Log each retry at `WARNING`: `llm_retry attempt=%d/%d delay_s=%.1f error_type=%s`.
- Non-retryable `LLMError` (`retryable=False`), `ConfigError`, and any non-`LLMError` exception propagate **immediately**, with no sleep.
- When retries are exhausted, raise the **last** error unchanged (so the exit code mapping in the CLI still works).
- No jitter in this version (single client, single user, no thundering herd). Note this as a deliberate simplification.
- The wrapper is the only place that sleeps. The agent loop knows nothing about retries.
- `max_retries=0` means one attempt and no sleeping.
- Timeout audit checklist (record the result in Deviations): LLM client requests use `llm_timeout_s`; weather and search requests use `tool_timeout_s`; no `httpx` call anywhere runs with `timeout=None`.

## Errors
Unchanged types. The retry wrapper adds no new exception class.

## Test Scenarios (Definition of Done)
Inject `sleep=recorded.append` and a scripted inner client.
1. Succeeds on the first try: no sleep, inner called once.
2. `APIError(retryable=True)` twice then success: three inner calls, sleeps recorded as `[1.0, 2.0]` with `base_delay_s=1.0`.
3. Retryable error forever: after `1 + max_retries` calls the last error is raised; sleeps count equals `max_retries`.
4. `APIError(status_code=401, retryable=False)`: raised immediately, one call, no sleep.
5. `LLMTimeoutError` is retried (it is retryable); an empty-response `LLMError` (retryable `False`) is not.
6. Delay is capped at `MAX_RETRY_DELAY_S` with a large `base_delay_s`.
7. `max_retries=0` makes exactly one attempt.
8. Non-`LLMError` exceptions (`ValueError`) propagate immediately.
9. Each retry emits one `WARNING` log line without the API key.
10. `build_llm_client(settings)` returns a `RetryingLLMClient` configured from settings.
11. Config: `MAX_RETRIES=-1` and `RETRY_BASE_DELAY_S=0` raise `ConfigError`.
12. A test greps the source for `timeout=None` and finds nothing.

## Out of Scope
Jitter, `Retry-After` header handling, circuit breakers, retrying tool calls, per-request deadlines across retries.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
