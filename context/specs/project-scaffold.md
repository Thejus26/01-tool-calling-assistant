# Spec 0.1: Project Scaffold

- **Task**: 0.1 `project-scaffold` · Phase 0 Setup · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: nothing
- **Branch**: `feature/project-scaffold`

## Goal
Create the Python environment, dependency files, tool configuration and empty package so every later task starts from a green baseline (`pytest`, `ruff`, `mypy` all run clean).

## Deliverables
1. `.venv/` created with `python -m venv .venv` (not committed).
2. `requirements.txt`: `python-dotenv`, `httpx`, `jsonschema`. Pin exact versions (`==`) from what you install. The provider SDK, if any, is added in 5.1.
3. `requirements-dev.txt`: `pytest`, `ruff`, `mypy`, `types-jsonschema` (stubs so `mypy --strict` accepts `jsonschema`). Pin exact versions.
4. `pyproject.toml` with the content below (tool settings only; dependencies stay in `requirements*.txt`).
5. `.gitignore`: `.venv/`, `.env`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`.
6. `.env.example` (committed):
   ```
   # Copy to .env and fill in. Never commit .env.
   LLM_API_KEY=your-key-here
   MODEL_NAME=your-model-name
   # Optional overrides (defaults shown in context/specs/config-loading.md)
   # MAX_ITERATIONS=10
   # LLM_TIMEOUT_S=30
   # TOOL_TIMEOUT_S=10
   ```
7. `src/assistant/__init__.py` containing `__version__ = "0.1.0"`.
8. `tests/__init__.py` (empty) and `tests/test_smoke.py`.
9. A short **Setup** section in the project `README.md` listing the commands from [`../code-build.md`](../code-build.md) section 2.

### `pyproject.toml`
```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "assistant"
version = "0.1.0"
requires-python = ">=3.10"

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 100
target-version = "py310"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "S", "T20"]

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

## Key Signatures
```python
# src/assistant/__init__.py
__version__ = "0.1.0"
```

## Behavior / Design Notes
- Install the package in editable mode so `python -m assistant` works later: `.\.venv\Scripts\python.exe -m pip install -e .`
- `T20` (no `print`) and `S` (bandit: `eval`, `exec`, `shell=True`) enforce [`../coding-standards.md`](../coding-standards.md) section 3 automatically.
- Do not install anything with the global `pip`. The hook denies it.

## Errors
None.

## Test Scenarios (Definition of Done)
- `tests/test_smoke.py::test_package_imports`: `import assistant` works and `assistant.__version__` is a non-empty string.
- `pytest -q` passes (1 test), `ruff check .`, `ruff format --check .` and `mypy src` report nothing.
- `git status` shows `.env` and `.venv/` as ignored (create an empty `.env` to confirm).

## Out of Scope
Provider SDK, any application code, CI.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | `[tool.ruff]` had only `line-length` and `target-version` | Added `extend-exclude = [".claude", ".agents", "context", "*.md"]` | Without it, `ruff check .` and `ruff format --check .` flagged 11 lint errors in the stdlib-only hook scripts and reformatted Python code blocks inside the spec markdown (ruff 0.17 formats markdown). Neither is project code, and the spec requires both gates to report nothing. |
| D-02 | `__version__ = "0.1.0"` only | `src/assistant/__init__.py` also has a one-line module docstring | Python standards require docstrings on public modules. |
