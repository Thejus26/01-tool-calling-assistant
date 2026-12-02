# Current Feature: code-audit

## Status
In Progress

## Goals
Task 7.1 (spec: `context/specs/code-audit.md`, branch `feature/code-audit`). A full, independent review of the finished project against `.claude/rules/python-standards.md`, with every critical finding fixed and every other finding fixed or consciously deferred.

### Deliverables
1. `docs/code-audit.md`: findings by severity, each marked `fixed`, `deferred (reason)`, or `not an issue (reason)`.
2. Fixes as small commits (one concern each), with regression tests wherever behavior changes.
3. Non-trivial bugs logged with `/error log` and fixed with `/error fix`.
4. `context/project-structure.md` updated if it no longer matches the module layout.

### Procedure
1. **Baseline**: `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src` all pass (all via `.\.venv\Scripts\python.exe -m ...`).
2. **`/cleanup check`**: stray `print`/`breakpoint`, unused code, stale TODOs, orphaned modules, bare `except`, unmarked unsafe constructs, secrets, missing hints/docstrings, dependency drift.
3. **`code-scanner` agent** over `src/` and `tests/` (loop correctness, tool safety, error handling, secrets, logging, tests, scope). Delegate to a subagent to keep context clean.
4. **Manual checks**:
   - Secret search of the working tree and project git history (`git log -p -S"<first 6 chars of key>"`, limited to this project's paths); confirm `.env` was never committed.
   - Any test that would hit the network if its mock were removed.
   - Layering: no module imports something it must not (see `context/project-structure.md`).
   - `requirements*.txt` pinned and nothing unused.
   - No out-of-scope agent frameworks present.
5. Triage, fix, re-run the gates.

### Definition of Done (test scenarios)
1. `docs/code-audit.md` exists and every finding has a disposition.
2. No critical finding remains open.
3. `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src` are clean (offline; no real LLM calls).
4. `/cleanup check` reports no leftover debug output, bare `except`, or unmarked unsafe constructs.
5. Secret search of the working tree and git history finds no API key.
6. `context/project-structure.md` matches the actual layout.

## Notes
- **Out of scope**: new features, performance tuning, rewriting working code for style alone. The demo follow-ups in `spec-roadmap.md` (ambiguous city names, UTF-8 on redirected output, plain-text prompt) stay unscheduled unless the audit surfaces them as real defects.
- **Modules under audit** (from graphify): `src/assistant/` has `agent.py` (`Agent`, `_loop`, `_dispatch`, `truncate_tool_output`, `summarize_arguments`), `llm.py` (`LLMClient`, `GroqClient`, `RetryingLLMClient`, `build_llm_client`), `models.py`, `errors.py`, `config.py`, `cli.py`, `__main__.py`, and `tools/` (`registry.py`, `calculator.py`, `weather.py`, `web_search.py`). Tests: 21 modules in `tests/` with `FakeLLM` in `tests/fakes.py`; `tests/test_llm_live.py` must stay marked `@pytest.mark.live` and skipped by default.
- **Errors**: audit fixes must keep the `AssistantError` hierarchy intact. Tool failures are returned to the model as tool results, and `LLMError` / `MaxIterationsError` / `ConfigError` are surfaced to the user by `cli.py` with a non-zero exit.
- **Git scope**: stage explicit paths inside this project only. Never stage `.venv/`, `.env`, caches, or `graphify-out/`.
- **Roadmap upkeep**: `spec-roadmap.md` checkboxes and progress table are stale (most tasks done but unticked). Fixing that is a docs change that can ride along with this feature or 7.2.
- Fill the spec's **Deviations** table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
- **structured-logging-pass** (task 6.2, 2026-12-02): added single-line `key=value` logging (`run_start`, `llm_call`, `tool_call`, `tool_error`, `run_end`, `run_failed`) and `summarize_arguments` in `src/assistant/agent.py`, removed duplicate `tool=` log from `src/assistant/tools/registry.py`, and added `tests/test_logging.py`. Merged as `0e1b17a`.
- **retries-and-timeouts** (task 6.3, 2026-12-02): added `RetryingLLMClient` with capped exponential backoff (`MAX_RETRY_DELAY_S = 30.0`) and `llm_retry` warning logs in `src/assistant/llm.py`, `MAX_RETRIES`/`RETRY_BASE_DELAY_S` in `src/assistant/config.py`, `.env.example`, and `tests/test_retries.py` (687 passed). Merged as `b47c2c9`.
- **tool-result-injection-awareness** (task 6.4, 2026-12-02): added `DEFAULT_MAX_TOOL_OUTPUT_CHARS=4000` in `src/assistant/config.py`, `truncate_tool_output` & untrusted-data `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py`, wired `max_tool_output_chars` in `src/assistant/cli.py`, documented honest limitation in `README.md`, and added `tests/test_tool_output_handling.py` (719 passed). Merged as `2fc13ef`.
