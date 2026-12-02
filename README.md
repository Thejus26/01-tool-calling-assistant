# 01. Tool-calling assistant from scratch

**Level:** Beginner

## Goal
Write a plain Python loop without any framework: send a prompt to an LLM API, let it request a tool (calculator, weather API, web search), execute the tool, feed the result back, and repeat until it answers.

## You'll learn
What every agent framework is actually doing under the hood.

## Setup
All Python runs through the project's own `.venv` (PowerShell, from the project root):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env   # then put your real API key in .env
```

| Action | Command |
|---|---|
| Run tests | `.\.venv\Scripts\python.exe -m pytest -q` |
| Lint | `.\.venv\Scripts\python.exe -m ruff check .` |
| Format check | `.\.venv\Scripts\python.exe -m ruff format --check .` |
| Type check | `.\.venv\Scripts\python.exe -m mypy src` |
| Run the assistant | `.\.venv\Scripts\python.exe -m assistant` |
| Live smoke test (opt-in) | `.\.venv\Scripts\python.exe -m pytest -q -m live` |

See `context/code-build.md` for the full environment and quality-gate plan.

## Notes: what failed / what I learned

### What I built & how the loop works
I built a synchronous tool-calling assistant in plain Python (`src/assistant/`), with no agent framework. It sends your question to a Groq-hosted model (`openai/gpt-oss-120b`, called with `httpx`), lets the model ask for one of three tools (`calculator`, `get_weather`, and `web_search` when `SEARCH_API_KEY` is set), runs the tool, and feeds the result back until the model answers. Run it with `.\.venv\Scripts\python.exe -m assistant "your question"` after the setup above.

How the loop works, in plain words:
1. You ask a question. The program adds it to a list of messages (the history).
2. It sends the whole history to the model, together with a description of each tool.
3. The model replies with either a final answer or a request to use one or more tools.
4. If it is an answer, the program prints it and stops.
5. If it is a tool request, the program checks the arguments against the tool's schema and runs the tool. A failure (unknown tool, bad arguments, tool error) does not crash anything: the error text becomes the tool's result, so the model can read it and try again.
6. The request and its results are added to the history, and the program goes back to step 2.
7. If this goes round `MAX_ITERATIONS` times (default 10) without an answer, it stops with an error instead of looping forever. If a run fails, the history is rolled back to how it was before the question.

Modules: `agent`, `cli`, `config`, `errors`, `llm`, `models`, `__main__`, and `tools/` (`registry`, `calculator`, `weather`, `web_search`, `_text`). `llm.py` wraps the Groq client in `RetryingLLMClient`, which retries transient API errors with capped backoff.

### What failed (real problems, causes, and fixes)
1. **A wrong `MODEL_NAME` gave HTTP 404 in the live demo.** I had typed the key's name from the Groq console (`Learning key`) into `MODEL_NAME`. Groq answered 404 and the CLI exited with code 3 and a one-line error, with no traceback, which is the behaviour I wanted. *Fix:* correct `.env` (`MODEL_NAME=openai/gpt-oss-120b`). *Test:* `tests/test_cli.py` checks that an `LLMError` prints an error and exits 3 (the 404 run itself was not captured). Separately, the 5.1 research found Groq's docs contradicting each other about whether the proposed default `llama-3.3-70b-versatile` was still served (a shutdown date of 2026-08-16, yet still listed as available), so I chose `openai/gpt-oss-120b`, which the live demo confirmed works with tool calling. I never confirmed what happens when calling the llama model.
2. **Malformed tool arguments aborted the whole run (found in the code audit, AUD-001).** If the model sent arguments that were not valid JSON (for example truncated), the client raised a non-retryable `LLMError`, the CLI exited 3, and the turn was rolled back, including earlier successful tool results. *Cause:* argument parsing treated bad arguments as an API failure, while unknown tools and schema-invalid arguments were already returned to the model. *Fix:* the request is kept with `ToolRequest.arguments_error` set, and `Agent._dispatch` returns an `InvalidArgumentsError` result so the model can correct itself. *Tests:* `tests/test_llm_client.py` (`test_parse_response_bad_arguments_are_kept_with_an_error` and others) and `tests/test_agent_guards.py` (`test_unparseable_arguments_*`).
3. **The LLM client's HTTP connections were never closed (AUD-004).** The CLI closed only the tool client, so the Groq client's connection pool stayed open until the process exited. *Fix:* `GroqClient.close()` and `RetryingLLMClient.close()`, and `cli.main` closes the LLM client in the same `finally` as the tool client, also when building the registry fails. *Tests:* `tests/test_cli.py` (`test_llm_client_closed_*`) and `tests/test_llm_client.py` (`test_*close*`).
4. **Place names from the weather API were passed to the model unsanitised (AUD-005).** `web_search` already stripped control and invisible characters from outside text, `get_weather` only truncated. A name with a newline or hidden characters would reach the model verbatim. *Fix:* the cleaning moved to `tools/_text.py` and `get_weather` uses it. *Tests:* `tests/test_weather.py` and `tests/test_text.py`.

**Still open (found in the live demo, not fixed):**
- **Ambiguous city names.** `"Kochi"` resolved to Kochi, Japan, not Kochi, India, because the geocoder is called with `count=1` and the model never sees the candidates. A fix changes the tool's schema (an optional `country`, or returning the top few matches), so it was recorded as a follow-up in `context/specs/spec-roadmap.md`. No test prevents this yet.
- **Non-ASCII output on Windows.** With stdout redirected, Python uses cp1252 and characters it cannot encode print as `?`. The cause (probably narrow no-break spaces) was not verified. The `errors="replace"` stream setting stops it crashing. Forcing UTF-8 (or `PYTHONUTF8=1`) is not done.

### What surprised me about how models use tools
These come from the four live runs in `docs/live-demo-transcripts.md`, which is a small sample.
- **It skips the tool when it thinks it knows.** For `"What is 10 divided by 0?"` the model answered directly in one call. I had to force the calculator ("Use the calculator tool...") to exercise the error path, where it explained `Division by zero.` correctly.
- **Chaining worked without help.** For `"What is the temperature in Kochi in Fahrenheit, and what is that number divided by 3?"` the model called `get_weather`, then `calculator`, then answered: 3 model calls of about 0.4 to 0.6 s each, 4.3 s in total.
- **It is not deterministic, and the world moves.** The same question gave `67.5 °F` and `22.5` in one run and `67.6 °F` and `22.53` in the next, because the temperature changed. In the second run the model also labelled the quotient `°F`. I judged correctness against each run's own tool output.
- **Answers are written for a web page.** The model used LaTeX and markdown bold in a terminal. A "plain text only" system prompt could address it (not tried).
- **What I did not see:** hallucinated tool names, malformed arguments or retries during the live runs. Those paths are covered only by scripted offline tests, so I cannot say how often a real model produces them.

### What a framework would give me (and what to check before trusting one)
A framework (LangGraph, CrewAI, etc.) gives pre-built state persistence, streaming, human-in-the-loop approval gates, and provider adapters. Before trusting one, I would check: (1) whether it bounds iterations and rolls back partial history on failure, (2) whether tool errors, including unparseable arguments, are returned to the model rather than crashing the loop (problem 2 above), (3) whether secrets and full prompts are kept out of logs, (4) whether every network call has an explicit timeout, and (5) whether it closes the connections it opens (problem 3).

### Open questions & next steps (Project 02)
- **Reasoning traces:** this loop shows what the model did (log lines for each call and tool) but not why. Should project 02 ask the model to write its reasoning down, and where is it stored?
- **Stopping conditions:** here the loop stops on "no tool request" or after `MAX_ITERATIONS`. A research agent needs a better rule for "I have enough": a confidence check, a step budget, or a time budget.
- **Multi-step lookups:** `web_search` returns snippets only. Reading pages needs a new tool and a larger limit on tool output, which interacts with the truncation described below.

### Honest limits
- **Timeouts are per phase, not a total deadline (AUD-002, deferred).** A server that sends one byte every few seconds can keep a call alive far longer than `llm_timeout_s`, and the retry wrapper multiplies that by up to 4 attempts.
- **No cap on response size (AUD-003, deferred).** Response bodies are read fully into memory before parsing.
- **`web_search` was not used in the live demo.** It is tested offline against a mock transport only. The key for the live tests expires on 2027-01-29.
- **The prompt-injection experiment was not run live** (see below).
- **The two open problems above** (ambiguous city names, cp1252 output).
- No streaming, and no human approval gates (all three tools are read-only).
- Every test is offline except the opt-in `@pytest.mark.live` tests, so behaviour of the real model beyond the four demo runs is untested.

### Prompt injection: what this does and does not do

- **What it does**: `Agent` tells the model in `DEFAULT_SYSTEM_PROMPT` that tool output is untrusted data (not instructions), caps every tool result (and tool error) at `max_tool_output_chars` (default `4000`) before it enters the conversation history, never concatenates tool output into the system prompt or user messages, and never parses tool output for tool calls—only structured `tool_requests` from the model trigger execution.
- **What it does not do**: None of this stops a model from *choosing* to obey injected text. It only ensures the code never acts on it by itself and bounds the damage by capping size and keeping tools low-privilege (`calculator`, `get_weather`, and `web_search` do not change anything on the machine).
- **Limits worth knowing**:
  - The system-prompt sentence is a request to the model, not enforcement.
  - Truncation keeps the *start* of the output, so an injection placed at the start survives it. The cap only bounds size.
  - The cap counts characters, not tokens, and a truncated result is the limit plus about 30 characters for the marker.
  - "Read-only" is not "harmless": `web_search` and `get_weather` make outbound requests with arguments the model chooses. A model that obeys injected text could put conversation content into a search query and leak it.
  - `web_search` already caps its own output at 4000 characters (marker `[truncated]`). Raising `MAX_TOOL_OUTPUT_CHARS` above 4000 does not raise that cap, and lowering it below 4000 can cut a search result in the middle of an entry.
  - A write or shell tool would not be harmless. Project 12 adds approval gates; they do not exist here.
- **Not tested live**: the optional experiment (a crafted snippet returned to a real model, to see whether it obeys) was not run. Everything above rests on the offline tests in `tests/test_tool_output_handling.py`, which check that the code does not act on tool output by itself in scripted cases, not how a real model behaves. `MAX_TOOL_OUTPUT_CHARS` must be at least 100.
