# Spec 5.2: CLI Entrypoint

- **Task**: 5.2 `cli-entrypoint` · Phase 5 Real LLM & CLI · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 4.3, 5.1 (and tools 3.2, 3.3 for the default registry)
- **Branch**: `feature/cli-entrypoint`

## Goal
`python -m assistant` runs the assistant end to end: one-shot (`python -m assistant "question"`) or an interactive chat. It wires settings, the LLM client, the tools and the agent together, prints answers, configures logging, and returns clear exit codes.

## Deliverables
1. `src/assistant/cli.py`, `src/assistant/__main__.py`
2. `src/assistant/tools/__init__.py`: `build_default_registry(settings, http)`
3. `tests/test_cli.py`

## Key Signatures
```python
# tools/__init__.py
def build_default_registry(settings: Settings, http: httpx.Client) -> ToolRegistry:
    """Registry with the calculator and weather tools (web search is added in 6.1)."""

# cli.py
EXIT_OK = 0
EXIT_ERROR = 1            # any other AssistantError
EXIT_CONFIG = 2           # ConfigError
EXIT_LLM = 3              # LLMError (including timeouts and empty replies)
EXIT_MAX_ITERATIONS = 4   # MaxIterationsError
EXIT_INTERRUPTED = 130    # Ctrl+C

def main(argv: Sequence[str] | None = None, *, agent_factory: Callable[[Settings], Agent] | None = None) -> int: ...

# __main__.py
raise SystemExit(main())
```

## Behavior / Design Notes
- Arguments (`argparse`): optional positional `question`; `-v/--verbose` sets log level `DEBUG` (default `WARNING`).
- **Modes**: with a `question`, answer once and return. Without one, start a chat: prompt `> `, send each line to `agent.run`, print the answer, repeat until `exit`, `quit`, an empty EOF (Ctrl+Z / Ctrl+D), or Ctrl+C. The same `Agent` is reused so the conversation has memory within the session.
- **Output**: answers go to **stdout**; error messages and logs go to **stderr**. `print()` is allowed here and only here.
- **Logging** is configured once here: `logging.basicConfig(level=..., format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)`.
- **Wiring** (in a private `_build_agent(settings)`): `build_llm_client(settings)`, a single `httpx.Client(timeout=settings.tool_timeout_s)` shared by the tools, `build_default_registry`, `Agent(llm, registry, max_iterations=settings.max_iterations)`. Close the HTTP client on exit (`try/finally`). `agent_factory` lets tests inject a fake agent without any network.
- **Errors**: catch `AssistantError` subclasses and print `Error: <message>` to stderr.
  - One-shot: return the matching exit code.
  - Chat: print the error and continue (the agent has already rolled back its history); `ConfigError` at startup exits immediately with `EXIT_CONFIG`.
  - Unexpected exceptions are not caught (they are bugs; let the traceback show).
- Never print the API key, settings `repr`, or full tracebacks for expected errors.
- Layering: `cli` may import `agent`, `llm`, `config`, `errors` and `tools.build_default_registry` (see [`../project-structure.md`](../project-structure.md)).

## Errors
| Situation | stderr | Exit code |
|---|---|---|
| Missing `LLM_API_KEY` / `MODEL_NAME` | `Error: LLM_API_KEY is not set. ...` | 2 |
| API failure / timeout / empty reply | `Error: <message>` | 3 |
| Max iterations | `Error: Stopped after N model calls without a final answer.` | 4 |
| Ctrl+C | `Interrupted.` | 130 |

## Test Scenarios (Definition of Done)
Use an injected fake `agent_factory`; capture output with `capsys`; use `env` monkeypatching for settings.
1. One-shot: `main(["what is 2+2"])` prints the fake agent's answer to stdout and returns 0.
2. Chat mode: scripted input (`monkeypatch` `input`) of two questions then `exit` calls `agent.run` twice with the same agent and returns 0.
3. Each of `ConfigError`, `LLMError`, `MaxIterationsError`, generic `AssistantError` returns the documented exit code in one-shot mode and writes `Error: ...` to stderr, nothing to stdout.
4. In chat mode a `MaxIterationsError` on the first question prints an error but the second question is still answered.
5. `-v` sets the root logger to `DEBUG`; default is `WARNING`.
6. With no `.env` and no environment, `main(["hi"])` returns 2 and the message does not contain any key.
7. `KeyboardInterrupt` in chat returns 130.
8. `build_default_registry` registers exactly `calculator` and `get_weather` (a test that is extended in 6.1).
9. The HTTP client is closed after `main` returns (assert on an injected spy client or `is_closed`).
10. `python -m assistant --help` exits 0 (run via `runpy` or `subprocess` with the `.venv` interpreter).

## Out of Scope
Streaming output, colors, command history, config files other than `.env`, a web UI.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | `_build_agent(settings)` creates and owns the HTTP client | `_build_agent(settings, http)` takes the client; `main` creates it and closes it in `try/finally` | `main` must close the client even if `build_llm_client` raises, and tests need to observe the client |
| D2 | `agent_factory` replaces the agent wiring | The factory path skips `_build_agent` and creates no HTTP client | Injected fake agents need no network client, so nothing can leak |
| D3 | Logging "configured once" | `basicConfig(..., force=True)` | Repeated `main()` calls (tests) must each apply their own level |
| D4 | Not specified: blank question | `main([""])` / `main(["  "])` prints `Error: the question must not be blank.` and returns `EXIT_ERROR` (1) before any wiring | `Agent.run` raises a plain `ValueError` on blank input, which would surface as a traceback |
| D5 | Not specified: HTTP client construction failure | `OSError`/`ValueError`/`ImportError`/`httpx.InvalidURL` from `httpx.Client(...)` prints a fixed `Error: could not create the HTTP client; ...` and returns `EXIT_CONFIG` (2) | The raw message can echo proxy credentials; expected errors must not show tracebacks |
| D6 | Not specified: console encoding | `main` reconfigures stdout/stderr with `errors="replace"` | Redirected output on Windows is cp1252; a model answer with `→` or emoji would otherwise crash after the paid call |
| D7 | Error handling per mode | One `_report(exc) -> int` helper prints `Error: ...` and maps the code for both modes | Removes eight near-identical handlers; catch order (Config, MaxIterations, LLM, other) preserved via `isinstance` order |
