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

