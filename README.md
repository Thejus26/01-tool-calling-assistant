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
- (fill in as you build)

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
