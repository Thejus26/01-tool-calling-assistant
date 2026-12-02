# Current Feature: cli-entrypoint

## Status
In Progress

## Goals
Task 5.2 · Phase 5 · spec: [`specs/cli-entrypoint.md`](specs/cli-entrypoint.md) · branch `feature/cli-entrypoint` · depends on 4.3, 5.1, 3.2, 3.3.

`python -m assistant` runs the assistant end to end, one-shot (`python -m assistant "question"`) or as an interactive chat, with logging configured once and clear exit codes.

### Deliverables
1. `src/assistant/cli.py`: `main`, exit-code constants, private `_build_agent`, one-shot and chat loops.
2. `src/assistant/__main__.py`: `raise SystemExit(main())`.
3. `src/assistant/tools/__init__.py`: `build_default_registry(settings, http)` (currently a docstring-only file).
4. `tests/test_cli.py`.

### Key Signatures
```python
# tools/__init__.py  (imports: httpx, Settings, ToolRegistry, calculator, weather)
def build_default_registry(settings: Settings, http: httpx.Client) -> ToolRegistry:
    """Registry with the calculator and weather tools (web search is added in 6.1)."""
    registry = ToolRegistry()
    registry.register(calculator.SCHEMA, calculator.calculate)                # name "calculator"
    registry.register(weather.SCHEMA, weather.make_get_weather(http, timeout_s=settings.tool_timeout_s))  # "get_weather"
    return registry

# cli.py
EXIT_OK = 0; EXIT_ERROR = 1; EXIT_CONFIG = 2; EXIT_LLM = 3; EXIT_MAX_ITERATIONS = 4; EXIT_INTERRUPTED = 130
def main(argv: Sequence[str] | None = None, *,
         agent_factory: Callable[[Settings], Agent] | None = None) -> int: ...
def _build_agent(settings: Settings, http: httpx.Client) -> Agent: ...   # D1: main owns and closes the client (see spec Deviations D1-D7)

# existing APIs used (verified in source)
load_settings(env: Mapping[str, str] | None = None, *, require_api_key: bool = True) -> Settings   # raises ConfigError
Settings(model_name, api_key, max_iterations, llm_timeout_s, tool_timeout_s)   # frozen dataclass, key hidden in repr
build_llm_client(settings: Settings) -> LLMClient          # llm.py; may raise ConfigError (bad key / HTTP env)
Agent(llm, registry, *, system_prompt=DEFAULT_SYSTEM_PROMPT, max_iterations=DEFAULT_MAX_ITERATIONS)
Agent.run(user_input: str) -> str                          # rolls back history on failure; reusable afterwards
make_get_weather(client: httpx.Client, *, timeout_s: float) -> ToolFunction
```

### Errors
| Raised | Where | Surfaced as |
|---|---|---|
| `ConfigError` | `load_settings`, `build_llm_client` | stderr `Error: <msg>`, exit 2 (chat: exits immediately at startup) |
| `LLMError` (`APIError`, `LLMTimeoutError`, empty reply) | `Agent.run` | stderr `Error: <msg>`, exit 3 (chat: print and continue) |
| `MaxIterationsError` | `Agent.run` | stderr `Error: Stopped after N model calls without a final answer.`, exit 4 (chat: continue) |
| other `AssistantError` | anywhere | stderr `Error: <msg>`, exit 1 (chat: continue) |
| `KeyboardInterrupt` | chat or one-shot | stderr `Interrupted.`, exit 130 |
| any other exception | n/a | not caught (bug; traceback shows) |

Catch order: `ConfigError`, `MaxIterationsError`, `LLMError`, then `AssistantError` (most specific first). Tool errors never reach the CLI: the agent turns them into tool results.

### Test Scenarios (`tests/test_cli.py`, fake `agent_factory`, `capsys`, env monkeypatch, no real LLM)
1. One-shot `main(["what is 2+2"])` prints the fake answer to stdout, returns 0.
2. Chat: scripted `input` of two questions then `exit` calls `agent.run` twice on the same agent, returns 0.
3. Parametrized `ConfigError`/`LLMError`/`MaxIterationsError`/`AssistantError` in one-shot: documented exit code, `Error: ...` on stderr, empty stdout.
4. Chat: `MaxIterationsError` on question 1 prints an error, question 2 is still answered.
5. `-v` sets root logger to `DEBUG`; default `WARNING`.
6. No `.env`/environment: `main(["hi"])` returns 2 and output contains no key.
7. `KeyboardInterrupt` in chat returns 130.
8. `build_default_registry(...).names()` equals exactly `["calculator", "get_weather"]`.
9. The HTTP client is closed after `main` returns (spy client or `is_closed`).
10. `python -m assistant --help` exits 0 (`runpy` or `.venv` subprocess).

## Notes
### Behavior
- `argparse`: optional positional `question`; `-v/--verbose` sets log level `DEBUG` (default `WARNING`).
- One-shot with `question`; otherwise chat with prompt `> `, exiting on `exit`, `quit`, EOF (`EOFError`) or Ctrl+C. One `Agent` is reused so the session has memory. Skip blank lines.
- Answers go to **stdout**; errors and logs go to **stderr**. `print()` allowed here only (ruff `T20` already ignored for `cli.py`).
- Logging configured once: `logging.basicConfig(level=..., format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)`.
- Wiring in `_build_agent(settings)`: `build_llm_client(settings)`, one `httpx.Client(timeout=settings.tool_timeout_s)` shared by tools, `build_default_registry`, `Agent(llm, registry, max_iterations=settings.max_iterations)`. Close the HTTP client in `try/finally`. When `agent_factory` is injected, the CLI must still not leak a client (create the client only in the default path, or let `_build_agent` own it, so the spy test in scenario 9 can assert closure; decide at `start` and record in Deviations).
- Never print the API key, `repr(settings)` with secrets, or tracebacks for expected errors. Never log prompts at INFO or above.

### Boundaries
- Import direction: `cli -> agent, llm, config, errors, tools.build_default_registry`. `tools/__init__.py` may import `tools.calculator`, `tools.weather`, `tools.registry`, `config`; it must not import `agent`/`llm`/`cli`.
- Config values come from `Settings` (`max_iterations` default 10, `llm_timeout_s` 30, `tool_timeout_s` 10); no new env vars.
- Out of scope: streaming, colors, command history, config files other than `.env`, web UI, web search tool (6.1).

### Discrepancies found while loading (for `start` to handle)
- The spec's `Agent` and `build_llm_client` exist as described. The weather factory is `make_get_weather(client, *, timeout_s)`, not `make_weather_tool` (an older History line uses that name).
- `src/assistant/llm.py` contains `GroqClient` and `build_llm_client` returns `GroqClient(settings)`, and `.env.example` mentions Groq, although commit `be336be` and the History entry say `GoogleGenAIClient`. The CLI only depends on `build_llm_client`, so this does not block 5.2, but worth confirming with the user.
- The graphify graph (`graphify-out/`) is stale: it still shows `GroqClient` and no `GoogleGenAIClient`. Consider re-running graphify via `.venv` after the feature is done.
- `ruff` per-file ignore for `T20` already covers `src/assistant/cli.py`; no `[project.scripts]` entry exists (not required; run via `python -m assistant`).

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GoogleGenAIClient` in `src/assistant/llm.py` (`google-genai` SDK, `FunctionDeclaration`/`Part`/`Content` translation, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
