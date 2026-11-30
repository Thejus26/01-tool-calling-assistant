# Spec 7.1: Code Audit

- **Task**: 7.1 `code-audit` · Phase 7 Wrap-up · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: all code tasks (0.1 to 6.4)
- **Branch**: `feature/code-audit`

## Goal
A full, independent review of the finished project against [`../coding-standards.md`](../coding-standards.md), with every critical finding fixed and every other finding either fixed or consciously deferred.

## Deliverables
1. Audit results recorded in `docs/code-audit.md`: findings by severity, each marked `fixed`, `deferred (reason)`, or `not an issue (reason)`.
2. Fixes as small commits (one concern each) with regression tests where behavior changes.
3. Any non-trivial bug logged with `/error log` and fixed with `/error fix`.

## Procedure
1. **Baseline**: all four gates pass before starting (`pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src`).
2. **`/cleanup check`**: leftover `print`/`breakpoint`, unused code, stale TODOs, orphaned modules, bare `except`, unsafe constructs, secrets, missing hints and docstrings, dependency drift.
3. **`code-scanner` agent** over `src/` and `tests/` (loop correctness, tool safety, error handling, secrets, logging, tests, scope).
4. **Manual checks** the tools cannot do:
   - Search the whole tree and git history for the API key value (`git log -p -S"<first 6 chars>"` limited to this project's paths); confirm `.env` was never committed.
   - Read `tests/` for any test that would call the network if the mock were removed.
   - Walk the layering table in [`../project-structure.md`](../project-structure.md): no module imports something it must not.
   - Confirm `requirements*.txt` are pinned and contain nothing unused.
   - Confirm the agent frameworks listed as out of scope are absent.
5. Triage findings, fix, re-run the gates.

## Test Scenarios (Definition of Done)
1. `docs/code-audit.md` exists and every finding has a disposition.
2. No critical finding remains open.
3. `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` are clean.
4. `/cleanup check` reports no leftover debug output, bare `except`, or unmarked unsafe constructs.
5. A secret search of the working tree and project git history finds no API key.
6. `context/project-structure.md` matches the actual module layout (update it if modules moved).

## Out of Scope
New features, performance tuning, rewriting working code for style alone.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
