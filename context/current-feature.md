# Current Feature: learning-notes

## Status
In Progress

## Goals
Task 7.2 (spec: `context/specs/learning-notes.md`, branch `feature/learning-notes`, depends on 7.1, which is merged). Write down what this project taught (what failed, why, what changed), then close the project out in every tracker. This is a documentation task: no `src/` changes are planned.

### Deliverables
1. **`README.md`** (project root): fill the "Notes: what failed / what I learned" section (currently only the "Prompt injection" subsection exists, at the end of it). Required content:
   - What I built (3-4 sentences) and how to run it, using the commands from `context/code-build.md`.
   - How the loop works, in plain words (prompt, model, tool request, tool, result, repeat, answer).
   - What failed: at least three real problems, each with what happened, cause, fix, and the test that now prevents it.
   - What surprised me about how models use tools (argument quality, retries, hallucinated tool names, chaining, latency).
   - What a framework would give me, and what I would check before trusting one.
   - Prompt injection: what this does and does not do (keep and fold in the existing subsection from 6.4).
   - Open questions / next steps leading into project 02 (reasoning traces, stopping conditions).
   - Honest limits: untested areas, known weaknesses.
2. **`context/project-overview.md`**: `Status` from "Not started" to `Complete`; resolve the two **Open questions** (provider: Groq; tools: calculator, weather, web search).
3. **Root `README.md`** (`..\README.md` from this folder, i.e. `Agentic AI Systems\README.md`): row 01 from `⬜ Not started` to `✅ Done`.
4. **`context/specs/spec-roadmap.md`**: tick 7.1 (still `[~]`) with its date and 7.2 when done; update the progress table (now 17/19).
5. **`context/current-feature.md`** back to the empty template and **`context/feature-history.md`** filled with the archived completed features (it still says "No completed features yet").

### Sources for the "what failed" entries (real problems only, not invented)
- `docs/live-demo-transcripts.md`: "Surprises & Notes" section plus the four question write-ups (calculation, weather, chained Fahrenheit-then-divide, divide-by-zero failure path). Known issues: Kochi resolves to Kochi, Japan (`count=1` geocoding); cp1252 output replacing characters with `?`; LaTeX and markdown in terminal answers.
- `docs/code-audit.md`: AUD-001 (malformed tool arguments aborted the whole run; now an error result the model can correct; tests in `test_llm_client.py` and `test_agent_guards.py`), AUD-004 (HTTP client never closed), AUD-005 (weather text not sanitised), plus the deferred items for the limits section (AUD-002 per-phase timeouts, AUD-003 no response size cap).
- `Deviations` tables in `context/specs/*.md` (`calculator-tool`, `cli-entrypoint`, `config-loading` and others have filled-in rows).
- `docs/tool-use-message-format.md` and `docs/web-search-api.md` for provider facts.
- `git log` for decisions: the model default changed because `llama-3.3-70b-versatile` was past its shutdown date (D-1 in the roadmap), and commit `be336be` is titled "GoogleGenAIClient" although the project uses Groq, so check before quoting the history.
- Note: `context/errors/` does not exist, so there is no error log to mine.

### Definition of Done (test scenarios)
1. The README Notes section names at least three real problems with cause and fix.
2. A fresh clone can follow the README setup and run the offline tests green (try it in a scratch folder: new venv, `requirements-dev.txt`, `pytest -q`).
3. All five trackers (roadmap, overview, root README, current-feature, feature-history) are updated and consistent.
4. `/list-components` output matches the module list in the README and in `context/project-structure.md` (current modules: `agent`, `cli`, `config`, `errors`, `llm`, `models`, `__main__`, `tools/` with `registry`, `calculator`, `weather`, `web_search`, `_text`).
5. No secrets in any documentation file.

## Notes
- **Boundaries:** documentation only. Do not change `src/` or `tests/`. Gates still apply, so run `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` through `.venv` at the end to confirm nothing moved.
- **No errors or tool schemas** are added by this feature. The code facts to quote are: Groq via `httpx` with default model `openai/gpt-oss-120b`; `MAX_ITERATIONS` bounded loop raising `MaxIterationsError`; tool failures (including unparseable arguments) go back to the model as error results; `RetryingLLMClient` retries only retryable `LLMError`s with capped backoff; tool output is truncated to `DEFAULT_MAX_TOOL_OUTPUT_CHARS=4000` and the system prompt marks tool text as untrusted. Verify each against the code or tests before stating it.
- **Open from 7.1, not done:** the git-history search for the API key value (`git log -p -S"<first 6 chars>"`). DoD item 5 here (no secrets in docs) is a good moment to run it; it needs the first 6 characters of the key from the user.
- **Out of scope:** blog post or presentation material, README badges, CI.
- Fill the spec's **Deviations** table after implementation.
- The root `README.md` (`..\README.md`) is outside this project folder and outside this git repository (the repo root is the project folder), so it cannot be staged here. See Deviations D1 in `context/specs/learning-notes.md`.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **web-search-tool** (task 6.1, 2026-12-02): implemented Tavily-backed `web_search` in `src/assistant/tools/web_search.py`, optional `Settings.search_api_key` in `src/assistant/config.py`, conditional registration in `src/assistant/tools/__init__.py`, `docs/web-search-api.md`, and tests in `tests/test_web_search.py`. Merged as `ef5f4c7`.
- **structured-logging-pass** (task 6.2, 2026-12-02): added single-line `key=value` logging (`run_start`, `llm_call`, `tool_call`, `tool_error`, `run_end`, `run_failed`) and `summarize_arguments` in `src/assistant/agent.py`, removed duplicate `tool=` log from `src/assistant/tools/registry.py`, and added `tests/test_logging.py`. Merged as `0e1b17a`.
- **retries-and-timeouts** (task 6.3, 2026-12-02): added `RetryingLLMClient` with capped exponential backoff (`MAX_RETRY_DELAY_S = 30.0`) and `llm_retry` warning logs in `src/assistant/llm.py`, `MAX_RETRIES`/`RETRY_BASE_DELAY_S` in `src/assistant/config.py`, `.env.example`, and `tests/test_retries.py` (687 passed). Merged as `b47c2c9`.
- **tool-result-injection-awareness** (task 6.4, 2026-12-02): added `DEFAULT_MAX_TOOL_OUTPUT_CHARS=4000` in `src/assistant/config.py`, `truncate_tool_output` & untrusted-data `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py`, wired `max_tool_output_chars` in `src/assistant/cli.py`, documented honest limitation in `README.md`, and added `tests/test_tool_output_handling.py` (719 passed). Merged as `2fc13ef`.
- **code-audit** (task 7.1, 2026-12-02): full audit against `python-standards.md` and `project-structure.md`; extracted shared `src/assistant/tools/_text.py`, hardened `agent.py`/`llm.py`/`cli.py`/`models.py`, documented `docs/code-audit.md`, and cleaned up `errors.py`, `registry.py`, and `spec-roadmap.md`. Merged as `07e3c03`.
