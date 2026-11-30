# Python Environment & Verification Plan (`.venv`)

- **Document**: `context/code-build.md`
- **Component**: Environment, Dependencies, Testing Harness & Quality Gates
- **Target Stack**: Python 3.10+, `.venv` virtual environment, pytest, ruff, mypy
- **Status**: Authoritative Build Specification
- **Enforced by**: `.claude/rules/build.md` and the `guard-python-env.py` hook (mirrored in `.agents/`)

---

## 1. Overview & Philosophy

This project has no compile step. "Building" means creating a clean, reproducible Python environment and running the quality gates against it.

1. **Project-local environment**: every Python command runs through `.venv`. Nothing is installed globally, so this project cannot break (or be broken by) other Python projects on the machine.
2. **Pinned dependencies**: `requirements.txt` (runtime) and `requirements-dev.txt` (test and lint tools) pin exact versions, so a fresh clone behaves the same.
3. **Offline, deterministic tests**: the suite uses a fake LLM client. It costs nothing, needs no API key, and gives the same result every run.
4. **Secrets stay out of the repo**: keys live in `.env`; only `.env.example` is committed.

```mermaid
flowchart TD
    Sys["System Python 3.10+<br/>(used once)"] -->|python -m venv .venv| Venv[".venv/"]
    Req["requirements.txt<br/>requirements-dev.txt"] -->|pip install -r| Venv
    Venv --> Tests["pytest -q<br/>(fake LLM, offline)"]
    Venv --> Lint["ruff check . / ruff format --check ."]
    Venv --> Types["mypy src"]
    Venv --> Run["python -m assistant<br/>(real LLM, needs .env)"]
    Env[".env<br/>(API key, git-ignored)"] --> Run
```

---

## 2. One-Time Setup (PowerShell, from the project root)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .     # makes `python -m assistant` work from src/
Copy-Item .env.example .env   # then put your real API key in .env
```

Suggested starting contents:

| File | Contents |
|---|---|
| `requirements.txt` | `python-dotenv`, `httpx`, `jsonschema` (or `pydantic`), plus the chosen provider SDK if you use one (added in task 5.1). Pin versions. |
| `requirements-dev.txt` | `pytest`, `ruff`, `mypy`, `types-jsonschema` (and `graphify` if you use the knowledge graph). Pin versions. |
| `.env.example` | `LLM_API_KEY=your-key-here`, `MODEL_NAME=your-model-name`, plus optional overrides. Names are provider-neutral; see `specs/config-loading.md`. |
| `.gitignore` | `.venv/`, `.env`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/` |

---

## 3. Daily Commands

| Action | Command |
|---|---|
| **Run tests** | `.\.venv\Scripts\python.exe -m pytest -q` |
| **Run one test** | `.\.venv\Scripts\python.exe -m pytest -q tests\test_agent.py -k max_iterations` |
| **Lint** | `.\.venv\Scripts\python.exe -m ruff check .` |
| **Auto-fix lint** | `.\.venv\Scripts\python.exe -m ruff check . --fix` |
| **Format** | `.\.venv\Scripts\python.exe -m ruff format .` |
| **Format check** | `.\.venv\Scripts\python.exe -m ruff format --check .` |
| **Type check** | `.\.venv\Scripts\python.exe -m mypy src` |
| **Run the assistant** | `.\.venv\Scripts\python.exe -m assistant` |
| **Live smoke test** (real API, opt-in) | `.\.venv\Scripts\python.exe -m pytest -q -m live` |
| **Add a dependency** | install it with `.\.venv\Scripts\python.exe -m pip install <pkg>`, then pin it in the right requirements file |

Never call the global `python`, `pip`, `pytest`, `ruff`, or `mypy`. The hook denies it.

---

## 4. Quality Gates

A feature is ready to commit only when all four pass:

1. **Tests**: `pytest -q` is green. New logic has tests for the happy path and the failure paths listed in [`coding-standards.md`](coding-standards.md) section 8.
2. **Lint**: `ruff check .` reports nothing.
3. **Format**: `ruff format --check .` reports nothing.
4. **Types**: `mypy src` reports nothing.

Suggested `pyproject.toml` tool settings (create when the code exists):

```toml
[tool.ruff]
line-length = 100
target-version = "py310"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "S", "T20"]   # T20 flags print(); S flags eval/exec/shell=True

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]       # assert, and fake keys in tests
"src/assistant/cli.py" = ["T20"]            # only cli.py may print

[tool.mypy]
python_version = "3.10"
strict = true

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
markers = ["live: calls a real LLM API (skipped by default)"]
addopts = "-m 'not live'"
```

---

## 5. Continuous Integration (optional, later)

CI is not needed for a solo learning project. If you add it, use GitHub Actions with a manual `workflow_dispatch` trigger first, then run the same four gates:

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.10" }
- run: pip install -r requirements.txt -r requirements-dev.txt
- run: pytest -q && ruff check . && ruff format --check . && mypy src
```

Never put the real API key in CI for the default test run; the suite is offline.

---

## 6. Docker

Not used in this project. Project 06 (coding agent) introduces Docker for sandboxing generated code.
