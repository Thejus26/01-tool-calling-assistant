# Current Feature

## Status
Not Started

## Goals
<!-- Populated by `/feature load <spec-name | description>`: deliverables with file paths, key signatures, tool schemas, test scenarios. -->

## Notes
<!-- Populated by `/feature load`: module boundaries, config values, timeouts, iteration limits, open questions. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
