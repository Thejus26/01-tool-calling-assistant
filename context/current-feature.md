# Current Feature: end-to-end-live-demo

## Status
In Progress

## Goals
Task 5.3 · Phase 5 · spec: [`specs/end-to-end-live-demo.md`](specs/end-to-end-live-demo.md) · branch `feature/end-to-end-live-demo` · depends on 5.2, 3.2, 3.3 (all merged).

Prove the whole system works against the real model and record what actually happens, including failures. This is the first run with real API calls, so it also tests the wire-format assumptions from 5.1. It is a **run-and-document** feature: the code under `src/` should only change to fix a bug the demo finds.

### Deliverables
1. `docs/live-demo-transcripts.md`: one section per question with the full transcript (stdout answer plus the `-v` stderr log) and the observations table.
2. A fix for each bug found, in its own small commit with an offline regression test (use `/error log` for anything non-trivial).
3. A short "surprises" list to copy into the README "Notes" section (finalised in 7.2).
4. Spec `Deviations` table filled in.

### Procedure
Run from the project root, through the venv, with `-v` (tool logs on stderr, answer on stdout). Capture both streams, for example `2>&1 | Tee-Object`, or redirect them to separate files:
```powershell
.\.venv\Scripts\python.exe -m assistant -v "<question>"
```
| # | Question | Expected |
|---|---|---|
| 1 | `What is (1234 * 5678) / 12?` | `calculator` called; about `583,887.67` (1234 × 5678 = 7,006,652; ÷ 12 = 583,887.666...) |
| 2 | `What is the weather in Kochi right now?` | `get_weather`; the answer matches the tool output |
| 3 | `What is the temperature in Kochi in Fahrenheit, and what is that number divided by 3?` | `get_weather(units="fahrenheit")`, then `calculator` with that temperature, then a combined answer; at least 3 LLM calls |
| 4 | `What is 10 divided by 0?` (bonus, failure path) | the calculator returns an error result; the model explains it; exit code 0 |

### Observations table (one per question, in the transcript file)
Question · tools called in order with arguments · LLM calls (iterations) · total time · answer correct vs ground truth · problems / surprises.

### Test Scenarios (Definition of Done)
1. Questions 1 to 3 each complete with a correct final answer and the expected tool calls.
2. Question 4 ends with a model-written explanation, exit code 0, and the error tool result visible (see the logging gap below).
3. Every failure is written down in the transcript file with its cause and fix, or the reason it was left open.
4. `.\.venv\Scripts\python.exe -m pytest -q` (offline) is still green, and ruff and mypy are clean after any fix.
5. The transcript file contains no secrets: search it for the `LLM_API_KEY` value before committing (compare against the value in `.env` without printing it).

## Notes
### Preconditions
- `.env` exists with `LLM_API_KEY` and `MODEL_NAME` (keys only checked, values not read). Provider is **Groq** via `httpx` (roadmap D-1, decided 2026-12-01), default model `openai/gpt-oss-120b`. D-1 says the model is "still to be confirmed by a live call", and this demo is that call. If the model name is rejected or tool calling misbehaves, record it and try a documented alternative from `docs/tool-use-message-format.md` before changing code.
- Questions 2 and 3 need network access to Open-Meteo (no key). Weather values change, so judge answer correctness against that run's `get_weather` output, not a fixed number.
- This spends real API calls (free tier): keep to the four questions, plus one re-run per bug fix.
- Never paste the API key, the `.env` contents or request headers into the transcript. Strip them if they appear in the `-v` log.

### Existing behaviour the demo relies on (verified in source)
- CLI: `python -m assistant [-v] "question"`; answers go to stdout, errors and logs to stderr; exit codes 0 ok / 1 other / 2 config / 3 LLM / 4 max iterations / 130 interrupt (`src/assistant/cli.py`).
- Default registry: `calculator` and `get_weather` (`build_default_registry`). `Agent.run` turns tool failures into `ToolResult(..., is_error=True)` and continues, so question 4 should reach a model answer.
- Settings: `MAX_ITERATIONS` default 10, `LLM_TIMEOUT_S` 30, `TOOL_TIMEOUT_S` 10.

### Known gap to expect (task 6.2 is not built yet)
Spec scenario 2 expects an `is_error` result "visible in the `-v` log". Today the code logs only: `tool=<name> latency_ms=...` at INFO from `tools/registry.py` (after a call), a DEBUG `get_weather upstream=... status=...` line from `weather.py`, and LLM warnings from `llm.py`. **Tool arguments and results, and the `is_error` flag, are not logged**, and `agent.py` does not log at all. So expect question 4's error result to be visible only through the model's explanation. Record it in the transcript and Deviations. Do **not** build the logging here; that is 6.2 `structured-logging-pass`. If the full tool round trip is needed as evidence, take it from the model's answer or a throwaway local script that is not committed.

### Boundaries
- No new dependencies, no new modules, no scope creep (automated live tests beyond the two from 5.1, benchmarking and cost tracking are out of scope).
- Any fix must keep the offline suite free of real network and LLM calls. Add a regression test that reproduces the bug with `FakeLLM` or `httpx.MockTransport`.
- Docs-only changes need no new tests. Commits of fixes follow the repo commit-message lint (conventional commits).
- Every shell command goes through `.\.venv\Scripts\python.exe`; never the global interpreter.

### Open items carried over
- The `real-llm-client` History line and commit `be336be` say `GoogleGenAIClient`, but the code is `GroqClient` (D-1). Worth correcting the wording when the history is archived.
- `spec-roadmap.md` checkboxes and progress table are stale from task 3.2 onwards; tick 5.2 and catch the rest up in the same commit as this feature.
- Deferred CLI items (S1, S3, S5, S6, S7, S8 in the 5.2 review) may show up as real surprises during the demo, for example the unclosed `GroqClient` HTTP client or `-v` also enabling httpx debug logs.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GoogleGenAIClient` in `src/assistant/llm.py` (`google-genai` SDK, `FunctionDeclaration`/`Part`/`Content` translation, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
