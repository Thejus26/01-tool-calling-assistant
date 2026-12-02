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
| D1 | Not specified: the registry's own log line | Removed `tool=%s latency_ms=%.1f` (INFO) from `ToolRegistry.execute`, and its two tests in `test_registry.py`; the unused logger and `import logging` went with it | Together with the new `tool_call` line it would make two timing lines per tool call, and the spec asks for one. `tool_call` also covers validation time and the `ok` flag. The intent of the removed tests (latency logged, also on failure) now lives in `test_logging.py` |
| D2 | Argument summary at INFO | Argument **values** are logged at INFO, `repr`'d and capped at 80 characters, as the spec says. They can also appear **without `-v`**: the WARNING `tool_error` carries up to 200 characters of the error message, and some messages echo what the model passed (a schema message such as `'Paris' is not of type 'integer'`), so a value can reach stderr at default verbosity. The removed registry test "secret argument value is not logged" is not carried over | A deliberate privacy trade-off: a city or a search query can appear in the logs. Prompts and tool outputs are never logged. The stricter alternative is to log only the exception class at WARNING and keep the message at INFO |
| D3 | `run_failed` at ERROR, `tool_error` at WARNING | Implemented as specified. Consequence: the CLI's root level is WARNING, so both lines now reach stderr **without** `-v`, next to the CLI's own `Error: ...` (a failing question shows two lines), and the WARNING can include argument values (see D2). `test_cli.py`'s exact-stderr assertion for the real-Agent max-iterations case now expects the log line plus the `Error:` line. The `-v` help text now says warnings and errors are always logged | Follows the spec and `coding-standards.md` section 6. Logging `run_failed` at INFO would silence the duplication if it proves too noisy |
| D4 | `run_failed` for any aborted run | Logged at **INFO** (not ERROR) when the exception is not an `Exception` (`KeyboardInterrupt`, `SystemExit`) | A Ctrl+C is the user's choice, not an error, and the CLI already prints `Interrupted.` |
| D5 | Brief said "run_failed, then rollback" | The history is rolled back **first**, then `run_failed` is logged, so the history is valid even if a log handler raises (tested with a raising handler at ERROR and at WARNING). In `_dispatch` the error result is also appended before `tool_error` is logged, but that ordering is cosmetic: `results` is a local list that is discarded if logging raises, and the guarantee comes from the rollback in `run`. If a handler's `emit` raises (stdlib handlers swallow their own errors, so this needs a custom handler), that exception replaces the original one, but the history is still valid | Logging must not leave a dangling user message or tool request in the history |
| D6 | One `llm_call` line per model call | Not emitted when `send` raises (API error, timeout). `llm.py` logs a WARNING with the latency and error type for transport and response failures, and `run_failed` follows in every case; a request-encoding failure in `llm.py` and an exception from any other client are covered by `run_failed` only | A line without a response has no `tool_requests` to report; adding a failure variant would change the specified format |
| D7 | `summarize_arguments` shows `key=value` with repr'd values | Keys are shown plain only when they are ASCII identifiers, otherwise as a clipped `repr`; tool names are shown plain only when they match the registry's pattern (`fullmatch`), otherwise as a clipped `repr`, or `<type>` for a non-string; error text is escaped (every non-printable character written as an escape) and capped at 200 characters; the summary is built only when INFO is enabled and never raises: a non-mapping `arguments` shows as `<list>`, a Mapping that fails to iterate as `<unsummarizable>`, a key with a broken `repr` as `<TypeName>`, a deep or broken value as `<unrepresentable>`, and an exception whose `__str__` fails is reported by its class name only. The final cap can cut an escape sequence in the middle, which stays printable and on one line | The model controls names, keys and values: a newline would forge a log line and an ESC sequence would reach the terminal (WARNING lines print by default). The whole summary is escaped once more at the end (idempotent), so a custom `__repr__` cannot smuggle control characters either. Printable invisible characters (variation selectors, combining grapheme joiner, fillers, Khmer vowels, Braille blank) are not escaped; the logs are for a developer console, not for the model |
| D8 | `llm.py` "confirm" | No change. It logs the model, status, latency and error type only. Scenario 5 runs the real `GroqClient` and `web_search` over mock transports: a success path, and five failure paths (Tavily 401 echoing the key, which is only a regression guard because `web_search` never uses the body; Groq transport failure; Groq 401 echoing the key; Groq 500 echoing the key, with the Authorization header seen as a positive control; Groq read timeout), the Groq ones with DEBUG tracebacks | Confirmed by test, not just by reading |
| D9 | Two similar lines | `llm.py`'s `llm call model=... status=...` (transport level) and `agent.py`'s `llm_call iteration=...` (loop level) are both kept | They record different layers; only the underscore differs when grepping |
