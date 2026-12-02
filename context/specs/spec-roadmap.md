# Spec Roadmap: 01. Tool-calling assistant from scratch

- **Document**: `context/specs/spec-roadmap.md`
- **Goal**: A plain-Python agent loop (no framework) that sends a prompt to an LLM, lets the model request a tool, runs it, feeds the result back, and repeats until the model answers. See [`../project-overview.md`](../project-overview.md).
- **Layout & standards**: [`../project-structure.md`](../project-structure.md), [`../coding-standards.md`](../coding-standards.md), [`../code-build.md`](../code-build.md)
- **Total (rough estimate)**: 19 tasks, about 30 hours

Status key: `[ ]` not started · `[~]` in progress · `[x]` done

---

## How to use this roadmap

1. Pick the next unchecked task whose dependencies are done.
2. Open its spec at `context/specs/<spec-name>.md` (goal, deliverables, signatures, test scenarios). The spec name is the task's slug below. All 19 specs are written; refine one when you start its task and record changes in its **Deviations** table.
3. Run `/feature load <spec-name>`, then `/feature start`, `/feature test`, `/feature review`, `/feature complete`.
4. When the task is complete, tick it here (`[x]`) and add the date. `/feature complete` does not edit this file.

Each task is small enough for one branch (`feature/<spec-name>`) and one sitting. The build order is deliberate: the loop is built and tested against a scripted fake LLM first, so no API key or money is needed until Phase 5.

---

## Open decisions (resolve before the task that needs them)

| ID | Decision | Needed by | Options / proposed default |
|---|---|---|---|
| D-1 | LLM provider and model | 5.1 (also decides `requirements.txt`) | **Decided 2026-12-01: Groq (free tier) via `httpx`, OpenAI-compatible API. Default model `openai/gpt-oss-120b` (the 5.1 research found `llama-3.3-70b-versatile` past its shutdown date; still to be confirmed by a live call).** (Options were Anthropic, OpenAI, or Ollama.) |
| D-2 | Weather source | 3.3 | Proposed: Open-Meteo (free, no API key). |
| D-3 | Web search source | 6.1 | **Decided 2026-12-02: Tavily (`web_search`, optional `SEARCH_API_KEY`, free tier of 1,000 credits per month per its docs); API facts and sources in `docs/web-search-api.md`.** (Options were Tavily, Brave, or the `convert_units` alternative.) |
| D-4 | Argument validation library | 3.1 | `jsonschema` (validates the same JSON schema sent to the model) or `pydantic`. Proposed: `jsonschema`. |
| D-5 | HTTP client | 3.3 | `httpx` (supports mock transports for offline tests). Proposed default. |

---

## Phase 0: Setup

- [x] **0.1 `project-scaffold`** (~1.0h) · done 2026-11-30
  Create the `.venv`, `requirements.txt` (empty or minimal until D-1), `requirements-dev.txt` (pytest, ruff, mypy), `pyproject.toml`, `.gitignore`, `.env.example`, `src/assistant/__init__.py`, `tests/`.
  *Done when:* `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` all run cleanly on the empty package, and `.env` is git-ignored.

## Phase 1: Foundations

- [x] **1.1 `errors-hierarchy`** (~1.0h) · depends on 0.1 · done 2026-11-30
  `errors.py` with `AssistantError`, `ToolError` (`UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (`APIError`, `LLMTimeoutError`), `MaxIterationsError`, `ConfigError`.
  *Done when:* every class is tested for inheritance and message formatting.

- [x] **1.2 `config-loading`** (~1.0h) · depends on 1.1 · done 2026-11-30
  `config.py` loads `.env`, exposes `MODEL_NAME`, `MAX_ITERATIONS`, request timeouts. A missing API key raises `ConfigError` without echoing any value.
  *Done when:* tests cover defaults, overrides, and the missing-key error.

## Phase 2: Messages & LLM interface

- [x] **2.1 `llm-interface-and-fake`** (~1.5h) · depends on 1.1 · done 2026-11-30
  Define the message, tool-request and response dataclasses and the `LLMClient` protocol in `llm.py`. Add `FakeLLM` in `tests/conftest.py` that replays scripted responses (a final answer, or a tool request then an answer).
  *Done when:* `FakeLLM` is usable in tests and the types pass `mypy --strict`.

## Phase 3: Tools

- [x] **3.1 `tool-registry`** (~2.0h) · depends on 1.1, D-4 · done 2026-12-01
  `tools/registry.py`: register a tool with its JSON schema, export schemas for the model, look up by name, validate arguments, run the tool, and convert any failure into a `ToolError`.
  *Done when:* tests cover a valid call, unknown tool, schema-invalid arguments, and a tool that raises.

- [x] **3.2 `calculator-tool`** (~2.0h) · depends on 3.1 · done 2026-12-01
  `tools/calculator.py`: safe arithmetic using an `ast` walk that allows only numbers and `+ - * / ** %` and parentheses. No `eval`.
  *Done when:* normal expressions pass, and hostile input (`__import__('os')`, huge exponents, division by zero, empty string) returns a clear `ToolError`.

- [x] **3.3 `weather-tool`** (~2.0h) · depends on 3.1, D-2, D-5 · done 2026-12-01
  `tools/weather.py`: look up current weather for a city via the chosen API, with a timeout and error handling.
  *Done when:* tests use a mock HTTP transport (no network) for success, not found, HTTP error, and timeout.

## Phase 4: The agent loop (tested against `FakeLLM`)

- [x] **4.1 `agent-loop-core`** (~1.5h) · depends on 2.1 · done 2026-12-01
  `agent.py`: keep the message history, call the LLM, return the text when there is no tool request.
  *Done when:* a direct-answer test passes and the history contains the user and assistant messages in order.

- [x] **4.2 `tool-dispatch-in-loop`** (~2.0h) · depends on 3.1, 4.1 · done 2026-12-01
  When the model requests a tool, append the assistant turn, run each requested tool through the registry, append one result per request with the matching ID, then call the model again. Support several tool requests in one turn and several turns in a row.
  *Done when:* single-call, multi-call and chained-call tests pass, and a history-validity assertion (every request has a matching result, in order) holds.

- [x] **4.3 `loop-guards-and-errors`** (~2.0h) · depends on 4.2, 1.2 · done 2026-12-01
  Enforce `MAX_ITERATIONS` (raise `MaxIterationsError`). Return `ToolError` text to the model as the tool result instead of crashing. Handle an empty model response.
  *Done when:* tests cover max iterations, tool raising, unknown tool, malformed arguments, empty response, and API error propagation.

## Phase 5: Real LLM & CLI

- [x] **5.1 `real-llm-client`** (~2.5h) · depends on 2.1, 1.2, D-1 · done 2026-12-01
  Implement `LLMClient` for the chosen provider: build the request with tool schemas, parse text and tool requests from the reply, apply timeouts, map API errors to `LLMError`. Pin the SDK in `requirements.txt`.
  *Done when:* offline tests (mocked HTTP or SDK) pass, and one `@pytest.mark.live` smoke test succeeds when run manually with a real key.

- [x] **5.2 `cli-entrypoint`** (~1.5h) · depends on 4.3, 5.1 · done 2026-12-02
  `cli.py` and `__main__.py`: read a question, run the agent, print the answer. Configure `logging` here. Print a clear message and exit non-zero on `ConfigError`, `LLMError` and `MaxIterationsError`.
  *Done when:* `python -m assistant` answers a question end to end and tests cover the exit codes.

- [x] **5.3 `end-to-end-live-demo`** (~1.0h) · depends on 5.2, 3.2, 3.3 · done 2026-12-02
  Run the assistant against the real model with three questions (a calculation, a weather lookup, and one needing both). Save the transcripts and observations for the README notes.
  *Done when:* all three work, and anything that failed is written down.

## Phase 6: Third tool & hardening

- [x] **6.1 `web-search-tool`** (~2.0h) · depends on 3.1, D-3 · done 2026-12-02
  `tools/web_search.py` using the chosen search API (or the alternative third tool from D-3). Truncate results to a safe length.
  *Done when:* offline tests cover success, no results, HTTP error and timeout, and the project has 3 working tools.

- [x] **6.2 `structured-logging-pass`** (~1.0h) · depends on 5.2 · done 2026-12-02
  Log each loop iteration and tool call (name, argument summary, latency) via `logging`. Confirm no keys, headers or full prompts appear in logs.
  *Done when:* a test captures logs and asserts the fields are present and a fake API key never appears.

- [x] **6.3 `retries-and-timeouts`** (~1.5h) · depends on 5.1 · done 2026-12-02
  Bounded retry with backoff for rate-limit and transient API errors. Never retry on invalid requests.
  *Done when:* tests (with a fake clock or zero delay) cover retry then success, retry exhausted, and no retry on a client error.

- [x] **6.4 `tool-result-injection-awareness`** (~1.5h) · depends on 4.2, 6.1 · done 2026-12-02
  Treat tool output strictly as data: never execute it, truncate it, and test a tool result that contains instructions ("ignore previous instructions...") to confirm the loop does not act on it by itself. Write down what this does and does not protect against (project 12 goes deeper).
  *Done when:* the test passes and the limits are documented in the README notes.

## Phase 7: Wrap-up

- [x] **7.1 `code-audit`** (~1.5h) · depends on all code tasks · done 2026-12-02
  Run `/cleanup check` and the `code-scanner` agent over the whole project, then fix the findings.
  *Done when:* no critical findings remain, and `pytest`, `ruff check`, `ruff format --check` and `mypy src` are all clean.

- [x] **7.2 `learning-notes`** (~1.0h) · depends on 7.1 · done 2026-12-02
  Fill the README "what failed / what I learned" section. Set `Status` in `project-overview.md` to complete and mark project 01 as done in the root `README.md` progress table.
  *Done when:* the notes name at least three real problems hit while building and how each was resolved.

---

## Follow-ups found during the live demo (5.3, 2026-12-02)

Not scheduled. Pick them up when a task touches the same code, or add a task.

- **Ambiguous city names** (`tools/weather.py`): the geocoder is called with `count=1`, so "Kochi" resolves to Kochi, Japan, not Kochi, India. Options: an optional `country` argument, or return the top few matches and let the model choose. Needs a schema change plus `httpx.MockTransport` tests.
- **Force UTF-8 on redirected output** (`cli.py`): cp1252 replaces characters it cannot encode (probably narrow no-break spaces; not verified) with `?`. Reconfigure to UTF-8, or document `PYTHONUTF8=1`.
- **Model output formatting**: answers contain LaTeX (`\( \times \)`) and markdown bold in a terminal. A system-prompt tweak ("plain text only") could address it.
- Tool arguments, results and the `is_error` flag are not logged: this is task 6.2.

---

## Dependency Overview

```mermaid
flowchart LR
    T01["0.1 scaffold"] --> T11["1.1 errors"]
    T11 --> T12["1.2 config"]
    T11 --> T21["2.1 llm interface + fake"]
    T11 --> T31["3.1 registry"]
    T31 --> T32["3.2 calculator"]
    T31 --> T33["3.3 weather"]
    T21 --> T41["4.1 loop core"]
    T31 --> T42["4.2 tool dispatch"]
    T41 --> T42
    T42 --> T43["4.3 guards + errors"]
    T12 --> T43
    T21 --> T51["5.1 real LLM"]
    T12 --> T51
    T43 --> T52["5.2 CLI"]
    T51 --> T52
    T52 --> T53["5.3 live demo"]
    T32 --> T53
    T33 --> T53
    T31 --> T61["6.1 web search"]
    T52 --> T62["6.2 logging"]
    T51 --> T63["6.3 retries"]
    T42 --> T64["6.4 injection awareness"]
    T61 --> T64
    T53 --> T71["7.1 audit"]
    T61 --> T71
    T62 --> T71
    T63 --> T71
    T64 --> T71
    T71 --> T72["7.2 notes"]
```

## Progress

| Phase | Tasks | Done |
|---|---|---|
| 0 Setup | 1 | 1 |
| 1 Foundations | 2 | 2 |
| 2 Messages & LLM interface | 1 | 1 |
| 3 Tools | 3 | 3 |
| 4 Agent loop | 3 | 3 |
| 5 Real LLM & CLI | 3 | 3 |
| 6 Third tool & hardening | 4 | 4 |
| 7 Wrap-up | 2 | 2 |
| **Total** | **19** | **19** |
