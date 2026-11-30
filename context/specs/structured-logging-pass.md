# Spec 6.2: Structured Logging Pass

- **Task**: 6.2 `structured-logging-pass` · Phase 6 Third tool & hardening · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 5.2
- **Branch**: `feature/structured-logging-pass`

## Goal
Make the loop observable. Every iteration and every tool call produces one searchable log line (name, argument summary, latency, outcome). No secrets, headers, or full prompts ever reach a log. See [`../coding-standards.md`](../coding-standards.md) section 6.

## Deliverables
1. `src/assistant/agent.py` (modified): logging in `run` and `_dispatch`.
2. `src/assistant/llm.py` (modified): confirm the real client logs nothing sensitive (debug logs only the request size and status).
3. `tests/test_logging.py`

## Key Signatures
```python
logger = logging.getLogger(__name__)          # in agent.py: "assistant.agent"

MAX_ARG_SUMMARY_CHARS = 80

def summarize_arguments(arguments: Mapping[str, Any], max_chars: int = MAX_ARG_SUMMARY_CHARS) -> str:
    """Return 'key=value, key=value' with each value repr'd and truncated; never the full payload."""
```

## Behavior / Design Notes
Log lines (use `%s` lazy formatting, `key=value` style so they can be grepped):
| Level | Event | Format |
|---|---|---|
| `INFO` | run start | `run_start history_messages=%d` |
| `INFO` | each LLM call | `llm_call iteration=%d/%d duration_ms=%.0f tool_requests=%d` |
| `INFO` | each tool call | `tool_call name=%s args=%s duration_ms=%.0f ok=%s` |
| `WARNING` | tool failed (returned to the model) | `tool_error name=%s error=%s` |
| `INFO` | run end | `run_end iterations=%d` |
| `ERROR` | run aborted | `run_failed error_type=%s` (no traceback unless `-v`; use `exc_info` only at `DEBUG`) |
- Time with `time.perf_counter()`.
- `summarize_arguments` shows `expression='(1234 * 5678) / 12'`; long values end with `...`; the total summary is capped.
- **Never log**: API keys, auth headers, the full message history, full tool output, or the user's full prompt at `INFO`. At `DEBUG` you may log message *counts* and tool output *length*, still not content.
- Configure handlers only in `cli.py` (already done in 5.2). Library modules only create loggers.

## Errors
None. Logging must never raise or change behavior; do not log inside `except` blocks in a way that swallows an exception.

## Test Scenarios (Definition of Done)
Use `caplog` at `DEBUG` with `FakeLLM`, a fake tool, and a recognisable fake key `sk-test-123` placed in `Settings`.
1. A one-tool run logs `run_start`, two `llm_call` lines (iterations `1/N`, `2/N`), one `tool_call` with `name`, `args`, `duration_ms` and `ok=True`, and `run_end`.
2. A failing tool logs `tool_call ... ok=False` and a `WARNING tool_error`.
3. `summarize_arguments` truncates long values, handles nested dicts and non-string values, and stays under the cap.
4. A user prompt of 5,000 characters and a 5,000-character tool output do **not** appear in any log record.
5. `sk-test-123` does not appear in any record from `assistant.*` loggers across a full run, including at `DEBUG`.
6. `MaxIterationsError` run logs `run_failed error_type=MaxIterationsError`.
7. Logging does not change return values (same results with the logger disabled).

## Out of Scope
JSON log formatting, log files or rotation, metrics, tracing backends (a later project covers observability).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
