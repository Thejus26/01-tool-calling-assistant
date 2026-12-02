# Current Feature: structured-logging-pass

## Status
In Progress

## Goals
Task 6.2 · Phase 6 · spec: [`specs/structured-logging-pass.md`](specs/structured-logging-pass.md) · branch `feature/structured-logging-pass` · depends on 5.2 (merged).

Make the loop observable: every run, model call and tool call produces **one** greppable `key=value` log line (name, argument summary, duration, outcome), and no secret, header, full prompt or full tool output ever reaches a log. This closes the gap found in the live demo (5.3) and the Tavily check (6.1): tool arguments, results and the `is_error` flag are currently invisible under `-v`.

### Deliverables
1. `src/assistant/agent.py`: `logger`, `MAX_ARG_SUMMARY_CHARS`, `summarize_arguments`, and logging in `run`, `_loop` and `_dispatch`.
2. `src/assistant/tools/registry.py`: **remove** the existing `tool=%s latency_ms=%.1f` INFO line (see Notes: it would make two lines per tool call; the spec asks for one).
3. `src/assistant/llm.py`: confirm only (no change expected): it logs model, status, latency and error type, never headers, bodies or prompts.
4. `tests/test_logging.py` (new); update `tests/test_registry.py` (the two latency-log tests, :375-391) and `tests/test_cli.py` (:488).
5. Spec `Deviations` table filled in.

### Key Signatures
```python
# agent.py (new)
logger = logging.getLogger(__name__)      # "assistant.agent"
MAX_ARG_SUMMARY_CHARS = 80

def summarize_arguments(arguments: Mapping[str, Any], max_chars: int = MAX_ARG_SUMMARY_CHARS) -> str:
    """Return 'key=value, key=value' with each value repr'd and truncated; never the full payload."""

# existing, verified in source
Agent.run(self, user_input: str) -> str                           # try: return self._loop()  except BaseException: del self._messages[start:]; raise
Agent._loop(self) -> str                                          # for iteration in range(1, self.max_iterations + 1): llm.send(...) ; dispatch ; append
Agent._dispatch(self, requests: Sequence[ToolRequest]) -> Message # per request: registry.execute(name, arguments); ToolError -> ToolResult(id, f"Error: {exc}", is_error=True)
ToolRegistry.execute(self, name: str, arguments: dict[str, Any]) -> str   # raises only ToolError subclasses; currently logs "tool=%s latency_ms=%.1f" at INFO
```

### Log lines (spec table; `%s` lazy formatting, `key=value`)
| Level | Event | Format |
|---|---|---|
| INFO | run start | `run_start history_messages=%d` (messages in the history **before** this run's user message) |
| INFO | each model call | `llm_call iteration=%d/%d duration_ms=%.0f tool_requests=%d` |
| INFO | each tool call | `tool_call name=%s args=%s duration_ms=%.0f ok=%s` |
| WARNING | tool failed, error returned to the model | `tool_error name=%s error=%s` |
| INFO | run end (final answer) | `run_end iterations=%d` (model calls made) |
| ERROR | run aborted | `run_failed error_type=%s`; traceback (`exc_info`) only when the logger is enabled for DEBUG |
Timing with `time.perf_counter()`. `summarize_arguments` example: `expression='(1234 * 5678) / 12'`; long values end with `...`; the whole summary is capped at `max_chars`.

### Errors
None are added. Logging must never raise or change behaviour: no exception is swallowed, and `run`'s rollback + re-raise stays exactly as it is. Every failure path still ends in the same `LLMError`, `MaxIterationsError`, `ToolError` handling as today.

### Test Scenarios (`tests/test_logging.py`, `caplog` at DEBUG, `FakeLLM`, a fake tool, fake key `sk-test-123`)
1. A one-tool run logs `run_start`, two `llm_call` lines (`1/N`, `2/N`), one `tool_call` with `name`, `args`, `duration_ms` and `ok=True`, and `run_end`, in that order.
2. A failing tool logs `tool_call ... ok=False` and one `WARNING tool_error`.
3. `summarize_arguments` truncates long values, handles nested dicts, lists, `None`, bools, numbers and non-string values, and stays under the cap (boundary at exactly `max_chars`).
4. A 5,000-character user prompt and a 5,000-character tool output appear in **no** log record (check `getMessage()`, `exc_text` and `args`).
5. `sk-test-123` appears in no `assistant.*` record across a full run at DEBUG. Make this meaningful: use the **real** `GroqClient` on an `httpx.MockTransport` (the key travels in the header) plus `web_search`/weather built on a mock transport, not only `FakeLLM`.
6. A `MaxIterationsError` run logs `run_failed error_type=MaxIterationsError` (and no `run_end`).
7. Return values and exceptions are identical with the `assistant` loggers disabled (`logging.disable`) and enabled.
Extras:
- Unknown tool name, a non-string name, a multi-line name and a 10,000-char name log on **one line**, bounded (see Notes: log injection).
- A tool call whose arguments are 500-level nested JSON does not make the summary raise.
- Non-`ToolError` exception from a tool: a `tool_call ... ok=False` line is still emitted, then `run_failed`, and the exception propagates.
- `LLMError` (empty reply, API error) logs `run_failed error_type=LLMError`; the rollback still happens.
- The registry no longer emits its own `tool=` line (exactly one tool-timing line per call).
- Update `tests/test_registry.py:375-391`: those two tests assert the registry's removed line; move the intent (latency is logged, also when the tool fails) into `test_logging.py`. The "secret argument value is not logged" check is deliberately not carried over (argument values are logged by design, see Deviations D2).
- Update `tests/test_cli.py:488` (`test_default_wiring_passes_max_iterations_to_the_agent`): it asserts `err == "Error: Stopped after 1 model calls...\n"` exactly, but the CLI's root logger is WARNING by default, so the new ERROR `run_failed` line now also reaches stderr. Assert the `Error: ...` line is present and that the log line names `MaxIterationsError`.

## Notes
### Boundaries
- Handlers and levels are configured only in `cli.py` (done in 5.2). `agent.py` and the registry only create loggers. No `print`.
- Import direction unchanged: `agent` imports `config`, `errors`, `llm`, `models`, `tools.registry`. No new modules, no new dependencies. Out of scope: JSON formatting, files or rotation, metrics, tracing.
- Standards: [`coding-standards.md`](coding-standards.md) section 6 (INFO for each iteration and tool call, WARNING for tool failures returned to the model, ERROR for unrecoverable states).

### Existing logging this task has to reconcile (verified in source)
- `registry.py:134` logs `tool=%s latency_ms=%.1f` at INFO from a `finally` (it times only the tool function). With the new `tool_call` line that would be **two timing lines per tool call**, but the spec says "one". Default plan: remove the registry line and update the two registry tests; the agent's `tool_call` also covers validation time and the `ok` flag.
- `llm.py:253` logs `llm call model=%s status=%d latency_ms=%.0f` at INFO per request, and WARNINGs with the error type on failures. Keep it: it is transport-level (status code), while `llm_call` is loop-level (iteration, tool request count). `test_llm_client.py:344-374,507-512` assert on it.
- `weather.py:126` and `web_search.py:292` log the upstream host and status at DEBUG. Keep.

### Decisions already implied by the spec, with consequences to expect
- **Default-mode stderr changes.** `cli.py` sets the root level to WARNING, so with no `-v` the new `WARNING tool_error` and `ERROR run_failed` lines now print on stderr (INFO lines still need `-v`). A failing question will show the log line **and** the CLI's own `Error: ...`. That follows the spec and the coding standards. If it proves too noisy, the alternative is logging `run_failed` at INFO; record whichever is chosen in Deviations. The CLI tests that use scripted `_ScriptedAgent` subclasses are unaffected (they override `run`); only tests that run the real `Agent` are.
- **Argument values are model-supplied and may contain personal data** (a city, a search query). They are logged at INFO, `repr`'d and capped at 80 characters, as the spec says, and they can also reach stderr at default verbosity inside the WARNING `tool_error` text (Deviations D2). Prompts and tool *outputs* are never logged: at DEBUG only message counts and output *length*.
- `run_failed` is emitted for any `BaseException` that aborts `run` (including `KeyboardInterrupt`) from the existing `except BaseException` block, after the rollback (so the history is valid even if logging fails, Deviations D5), then re-raises. Ctrl+C and other non-`Exception` aborts are logged at INFO, not ERROR (D4). The blank-input `ValueError` is raised before that block and is not logged.

### Safety details the brief adds (not spelled out in the spec)
- **Log injection / unbounded names.** `request.name` comes from the model and may be a non-string, huge or multi-line. Log it as-is only when it matches the registry's name pattern (`[A-Za-z0-9_-]{1,64}`); otherwise log a clipped `repr`. Argument keys are shown plain only when they are ASCII identifiers, otherwise as a clipped `repr`; values are `repr`'d, and the whole summary is escaped again so no control character reaches the console.
- **Error text.** `tool_error error=` carries the exception class name plus a one-line, capped (about 200 chars) message, never a traceback; the text is escaped (every non-printable character written as an escape) and capped here, because some tool errors embed model-supplied text.
- **Summaries must not raise.** Arguments are JSON from the model, but `repr` of deeply nested values can raise `RecursionError`; the summariser must catch that and return a placeholder. Never log the whole `arguments` dict. Placeholders: `<list>` (non-mapping arguments), `<unsummarizable>` (a Mapping that fails to iterate), `<TypeName>` (a key with a broken `repr`), `<unrepresentable>` (a deep or broken value); an exception whose `__str__` fails is reported by its class name only.
- **No new secret surface.** `exc_info` at DEBUG prints a traceback (messages, no locals). `llm.py` already avoids attaching the request (with the `Authorization` header) as an exception context; scenario 5 with the real `GroqClient` is the regression test for that.

### Open items carried over
- The live-demo follow-ups in `spec-roadmap.md` (weather city ambiguity, UTF-8 output, LaTeX in answers) are not part of this task.
- After this task, 6.3 (retries) and 6.4 (injection awareness) can use the new log lines as assertions.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GroqClient` in `src/assistant/llm.py` (`httpx`, OpenAI-compatible chat completions, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
