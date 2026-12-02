# Code Audit Report

Audit date: 2026-12-02
Scope: `src/assistant/` and `tests/` against `.claude/rules/python-standards.md` and `context/project-structure.md`.
Method: the four quality gates, a `code-scanner` agent pass over `src/` and `tests/`, and manual checks. Findings AUD-001 and AUD-007 (constants) were re-checked in the code by hand; the rest are as the scanner reported them.

## Verification baseline (after the fixes)

All four gates pass through `.venv`:
- `.\.venv\Scripts\python.exe -m pytest -q`: **762 passed, 4 deselected** (live tests skipped by default; 728 before the fixes)
- `.\.venv\Scripts\python.exe -m ruff check .`: **All checks passed!**
- `.\.venv\Scripts\python.exe -m ruff format --check .`: **36 files already formatted**
- `.\.venv\Scripts\python.exe -m mypy src`: **Success: no issues found in 14 source files**

## Findings

No critical findings. One high, one medium, six low.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| AUD-001 | High | Malformed tool-call arguments (invalid JSON, non-object, NaN) raised a non-retryable `LLMError`, aborting the whole run instead of going back to the model like other bad arguments | **fixed** |
| AUD-002 | Medium | httpx timeouts apply per phase, not as a total deadline, so a slow-drip server can stall a call (`llm.py`, `weather.py`, `web_search.py`) | **deferred** (see below) |
| AUD-003 | Low | Response bodies are read fully into memory with no size cap | **deferred** (see below) |
| AUD-004 | Low | The Groq HTTP client was never closed | **fixed** |
| AUD-005 | Low | The weather tool passed server text to the model without the sanitising `web_search` applies | **fixed** |
| AUD-006 | Low | `graphifyy` is pinned in `requirements-dev.txt` although it is not test, lint or type tooling | **deferred** (see below) |
| AUD-007 | Low | Log helpers sit in `agent.py` (and `_clip` is duplicated); constants live outside `config.py`; constructor errors mix `ValueError` and `ConfigError` | **deferred** (see below) |
| AUD-008 | Low | The live smoke test's final assertion is weak (`tests/test_llm_live.py:86`) | **deferred** (see below) |

### Fixed

**AUD-001.** `ToolRequest` gained `arguments_error: str | None = None`. `llm._parse_arguments` now returns `(arguments, error)` instead of raising, and `_parse_response` keeps the request with empty arguments and the error set. `Agent._dispatch` raises `InvalidArgumentsError` for such a request, so it takes the same path as every other tool failure: an error result goes to the model and the loop continues. The echoed assistant message stays valid because the empty arguments are re-sent as `{}`. The error text is fixed wording and does not include the model's bad arguments; the tool name in it goes through `_safe_tool_name`. Tests: the two tests that pinned the old `LLMError` were changed, and new tests cover the parse results, the wire echo, and the agent continuing after a bad call (alone, among good calls, and with a hostile tool name).

**AUD-004.** `GroqClient.close()` closes the HTTP client it created and leaves a caller-supplied `http=` client open. `RetryingLLMClient.close()` passes the call to the wrapped client when it has one. `cli.main` now builds the LLM client itself and closes it in the same `finally` as the tool HTTP client, including when building the registry fails or an unexpected exception propagates. `_build_agent` takes the client as a parameter. The `LLMClient` protocol is unchanged.

**AUD-005.** The cleaning code moved from `web_search.py` to a new shared module `tools/_text.py` (`sanitize`, `clean_text`) with no change in behaviour. `weather._clip` now uses it, so place and country names lose control, bidi, zero-width and tag characters and have whitespace collapsed. A name that is empty after cleaning is treated as an unexpected response, and an empty country is omitted. Joiners that Malayalam and Persian text needs are kept. Tests: new cases in `tests/test_weather.py` and a new `tests/test_text.py`. `context/project-structure.md` was updated for the new module.

### Deferred (reasons)

- **AUD-002.** A real wall-clock deadline needs streamed reads with a clock check in three places. For a local, single-user learning tool the per-phase timeouts are an acceptable limit; the risk needs a hostile or stalled server. Revisit if the assistant is ever run unattended.
- **AUD-003.** Same reasoning: it needs a misbehaving endpoint. The APIs are fixed, well-known services over HTTPS. Revisit together with AUD-002 (both mean streaming the response).
- **AUD-006.** Tooling-only dependency with no effect on the runtime package. Moving it is a packaging decision, not a defect.
- **AUD-007.** Style and tidiness, and the spec rules out rewriting working code for style alone. The duplicated 4000 limit (`web_search.MAX_OUTPUT_CHARS` and `config.DEFAULT_MAX_TOOL_OUTPUT_CHARS`) is the one item worth picking up the next time either file changes.
- **AUD-008.** Affects only the manual live test, which is skipped by default and cannot run in the offline suite.

## Manual and category checks

| Category | Status | Notes |
|---|---|---|
| Loop correctness (`agent.py`) | Clean | Bounded by `max_iterations >= 1`, stops on a final answer, appends the assistant turn and tool message together after dispatch, rolls back history on failure. |
| Tool safety | Clean | No `eval`, `exec`, `os.system`, `os.popen`, `shell=True`, `pickle.loads` or `yaml.load` in `src/assistant/`. The calculator uses an `ast` whitelist. |
| Error handling | Clean after AUD-001 | Hierarchy rooted at `AssistantError`. No bare `except:`. Tool failures, including unparseable arguments, are returned to the model. |
| Secrets and `.env` | Clean | `.env` is git-ignored and `git log --all -- .env` is empty. Keys are excluded from `repr` and scrubbed from API error text. Not done: a `git log -S` search for the key value itself. |
| Logging and output | Clean | `logging.getLogger(__name__)` in library modules. `print()` only in `cli.py`. |
| Tests | Clean | All HTTP goes through `httpx.MockTransport` or `FakeLLM`. Live tests are marked `live` and deselected by default. |
| Dependencies and scope | Clean (see AUD-006) | `requirements.txt` pins `python-dotenv`, `httpx` and `jsonschema`. No agent frameworks. |
| Layering | Clean, one note | `cli -> agent, llm, config, errors, tools`; `agent -> config, errors, llm, models, tools.registry`; `models` has no internal imports. The tool modules import the `ToolFunction` type alias from `tools.registry`, which the layering table in `project-structure.md` listed as forbidden; the table now records this as the one exception. |

## Not yet done

- `/cleanup check` has not been run.
- The git-history search for the API key value (`git log -p -S"<first 6 chars>"`) has not been run.
