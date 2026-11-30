# Current Feature: project-scaffold

## Status
In Progress

## Goals
Spec: `context/specs/project-scaffold.md` · Task 0.1 · Phase 0 · ~1.0h · Branch: `feature/project-scaffold` · Depends on: nothing

Create the Python environment, dependency files, tool configuration and empty package so every later task starts from a green baseline (`pytest`, `ruff`, `mypy` all run clean).

### Deliverables
1. `.venv/`: created with `python -m venv .venv` (the only command allowed on the global Python). Not committed.
2. `requirements.txt`: `python-dotenv`, `httpx`, `jsonschema`, pinned with `==` to the installed versions. No provider SDK yet (added in 5.1).
3. `requirements-dev.txt`: `pytest`, `ruff`, `mypy`, `types-jsonschema`, pinned with `==`.
4. `pyproject.toml`: tool settings only (dependencies stay in `requirements*.txt`). Content as in the spec:
   - setuptools build backend, `name = "assistant"`, `version = "0.1.0"`, `requires-python = ">=3.10"`, packages found under `src`
   - ruff: line-length 100, py310, lint select `E F I B UP S T20`; per-file ignores: `tests/**` -> `S101 S105 S106`, `src/assistant/cli.py` -> `T20`
   - mypy: python 3.10, `strict = true`
   - pytest: `testpaths = ["tests"]`, `pythonpath = ["src"]`, marker `live`, `addopts = "-m 'not live'"`
5. `.gitignore`: `.venv/`, `.env`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`.
6. `.env.example` (committed): placeholders for `LLM_API_KEY`, `MODEL_NAME`, commented optional `MAX_ITERATIONS=10`, `LLM_TIMEOUT_S=30`, `TOOL_TIMEOUT_S=10`.
7. `src/assistant/__init__.py`: `__version__ = "0.1.0"`.
8. `tests/__init__.py` (empty) and `tests/test_smoke.py`.
9. `README.md`: short **Setup** section listing the commands from `context/code-build.md` section 2.

### Key Signatures
```python
# src/assistant/__init__.py
__version__ = "0.1.0"
```

### Errors
None.

### Test Scenarios (Definition of Done)
- `tests/test_smoke.py::test_package_imports`: `import assistant` works and `assistant.__version__` is a non-empty string.
- `.\.venv\Scripts\python.exe -m pytest -q` passes (1 test).
- `ruff check .`, `ruff format --check .` and `mypy src` report nothing (all via `.\.venv\Scripts\python.exe -m ...`).
- `git status` shows `.env` and `.venv/` as ignored (create an empty `.env` to confirm).

### Out of Scope
Provider SDK, any application code, CI.

## Notes
- **Venv only**: install with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` and `-r requirements-dev.txt`, then editable install `.\.venv\Scripts\python.exe -m pip install -e .` so `python -m assistant` works later. Never use the global `pip` (hook denies it).
- **Pinning**: install first, then record exact versions with `==` in the requirements files.
- **Lint rules enforce standards**: `T20` (no `print`) and `S` (bandit: `eval`, `exec`, `shell=True`) apply `python-standards.md` automatically; only `cli.py` may print.
- **Git scope**: the repo may be rooted above this folder. `git add` explicit paths inside this project only, never `.` or `-A`. Never stage `.venv/`, `.env`, caches or `graphify-out/`.
- **graphify**: no graph exists and no `.venv` yet, so graph discovery was skipped on load. `graphify` is not in the spec's dependencies; the Stop hook asking for `graph.json` stays unresolved until it is added to `requirements-dev.txt` (decision for the user, per rule 3) and a graph is built.
- **Open decisions**: none needed for this task (D-1 to D-5 come later).
- **Deviations**: record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
