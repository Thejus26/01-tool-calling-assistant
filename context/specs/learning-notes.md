# Spec 7.2: Learning Notes

- **Task**: 7.2 `learning-notes` · Phase 7 Wrap-up · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 7.1
- **Branch**: `feature/learning-notes`

## Goal
Capture what this project taught, in the form that is most useful later (and most convincing to others): what failed, why, and what changed as a result. Then close the project out in every tracker.

## Deliverables
1. `README.md` (project): fill the **Notes: what failed / what I learned** section with the content below.
2. `context/project-overview.md`: set `Status` to `Complete`, resolve the **Open questions** (provider chosen, tools implemented).
3. Root `README.md` (`../../README.md` relative to `context/`): change project 01 in the progress table from `⬜ Not started` to `✅ Done`.
4. `context/specs/spec-roadmap.md`: every task ticked `[x]` with its completion date, and the progress table updated.
5. `context/current-feature.md`: back to the empty template; completed features archived in `context/feature-history.md`.

## Required README content
- **What I built** (3–4 sentences) and how to run it (the commands from [`../code-build.md`](../code-build.md)).
- **How the loop works** (one short diagram or numbered list: prompt, model, tool request, tool, result, repeat, answer) in plain words, as if explaining to a friend.
- **What failed** (at least three real problems). For each: what happened, the cause, the fix, and how a test now prevents it. Pull these from `docs/live-demo-transcripts.md`, `context/errors/`, `docs/code-audit.md` and your Deviations tables.
- **What surprised me** about how models use tools (argument quality, retries, hallucinated tool names, chaining behavior, latency).
- **What a framework would give me** and what I would now check before trusting one (the project's learning goal).
- **Prompt injection: what this does and does not do** (from 6.4).
- **Open questions / next steps** leading into project 02 (ReAct research agent): reasoning traces, stopping conditions.
- Honest limits: untested areas, known weaknesses.

## Test Scenarios (Definition of Done)
1. The README Notes section names at least three real problems with cause and fix.
2. A fresh clone can follow the README setup and run the offline tests green (try it in a scratch folder if possible).
3. All five trackers listed under Deliverables are updated and consistent (roadmap, overview, root README, current-feature, feature-history).
4. `/list-components` output matches the module list in the README and in `project-structure.md`.
5. No secrets in any documentation file.

## Out of Scope
Blog post or presentation material, README badges, CI.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Root `README.md` (`../../README.md` from `context/`): change project 01 to `✅ Done`. | Edited `Agentic AI Systems\README.md` as asked, but it is outside this git repository, whose root is the project folder. It cannot be staged or committed here. | The repository was created inside the project folder. Commit that file from wherever the parent folder is tracked, if anywhere. |
| D2 | "Pull these from `docs/live-demo-transcripts.md`, `context/errors/`, `docs/code-audit.md` and your Deviations tables." | `context/errors/` does not exist, so the failures came from the first, third and fourth sources plus `git log`. | No error log was ever created for this project. |
| D3 | "What failed": at least three real problems, each with a test that now prevents it. | Four fixed problems with tests, plus two open ones (ambiguous city names, cp1252 output) marked "still open" and with no test. | Those two were found in the live demo and deliberately left unfixed (a tool schema change, an unverified cause). |
| D4 | "What surprised me": argument quality, retries, hallucinated tool names, chaining behaviour, latency. | Only what the four live runs showed (skipping the tool, chaining, non-determinism, formatting, latency). Argument quality, retries and hallucinated names are listed as not observed. | The live runs never produced them, and they are covered only by scripted offline tests. |
| D5 | DoD 2: a fresh clone follows the README and runs the offline tests green. | Done in a scratch folder with `git clone`, a new `.venv`, the three install commands from the README Setup section and no `.env`: 762 passed, `ruff check` and `mypy src` clean. The clone held only committed files, so it tested the code and setup commands, not the uncommitted README text. | Checks that setup works on a fresh machine without a key. |
