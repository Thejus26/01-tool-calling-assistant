# Spec 5.3: End-to-End Live Demo

- **Task**: 5.3 `end-to-end-live-demo` · Phase 5 Real LLM & CLI · ~1.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 5.2, 3.2, 3.3
- **Branch**: `feature/end-to-end-live-demo`

## Goal
Prove the whole system works against the real model, and capture what actually happens (including what goes wrong). This is the first time real API calls are made, so it is also where the wire-format assumptions from 5.1 get tested for real.

## Deliverables
1. `docs/live-demo-transcripts.md`: one section per question with the full transcript and an observations table (below).
2. Fixes for any bug found, each in its own small commit with a regression test (use `/error log` for anything non-trivial).
3. A short list of surprises copied into the README "Notes" section (finalised in 7.2).

## Procedure
Run with `-v` so tool calls are logged (stderr) alongside the answer:
```powershell
.\.venv\Scripts\python.exe -m assistant -v "<question>"
```
Questions:
1. **Calculator only**: `What is (1234 * 5678) / 12?` Expected: model calls `calculator`; `1234 * 5678 = 7,006,652` and `7,006,652 / 12 = 583,887.666...`, so the answer should be about `583,887.67`.
2. **Weather only**: `What is the weather in Kochi right now?` Expected: model calls `get_weather`; answer matches the tool output.
3. **Both tools**: `What is the temperature in Kochi in Fahrenheit, and what is that number divided by 3?` Expected: `get_weather` with `units="fahrenheit"`, then `calculator` with the temperature, then a combined answer. Chained, so at least 3 LLM calls.
4. **Failure path (bonus)**: `What is 10 divided by 0?` Expected: the calculator returns an error result and the model explains it instead of crashing.

## Observations table (fill in per question)
| Field | Value |
|---|---|
| Question | |
| Tools called (in order, with arguments) | |
| LLM calls (iterations) | |
| Total time | |
| Answer correct? (compare to ground truth) | |
| Problems / surprises | |

## Test Scenarios (Definition of Done)
1. Questions 1–3 each complete with a correct final answer and the expected tool calls.
2. Question 4 ends with a model-written explanation, exit code 0, and an `is_error` tool result visible in the `-v` log.
3. Every failure encountered is written in the transcript file with its cause and fix (or the reason it was left open).
4. `pytest -q` (offline) is still green and no secrets appear in the transcript file (search it for the API key before committing).

## Out of Scope
Automated live tests beyond the two in 5.1, benchmarking, cost tracking.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Question 4 ends with an `is_error` tool result "visible in the `-v` log" | The error result is visible only in the model's reply (`Error: Division by zero.`); the `is_error` flag, tool arguments and tool results are not logged | Structured logging is task 6.2 and was not built here. Recorded as surprise 5 |
| D2 | Question 4 is run as written | Run twice: as written (the model skipped the tool, 1 LLM call) and with a forcing prompt ("Use the calculator tool to compute 10 / 0 ...") | As written, the model answered without the tool, so the error path was not reached. Both runs are kept in the transcript |
| D3 | "Fixes for any bug found, each in its own small commit with a regression test" | No code changed. The wrong-city result (Kochi, Japan) is left open and written up | The cause is `count=1` geocoding with no country input; a fix changes the tool schema, which is a new feature. Added to the roadmap follow-ups |
| D4 | Questions 2 and 3 as first run | Re-run with the full request lines (geocoding and forecast URLs) so the arguments are evidenced; the new runs replace the first captures | The first log omitted the geocoding request and the `temperature_unit=fahrenheit` line |
| D5 | Not specified: environment | `.env` `MODEL_NAME` corrected from `Learning key` (the key's console name) to `openai/gpt-oss-120b` | The first attempt failed with HTTP 404 and exit 3 (surprise 1) |
| D6 | Surprises copied into the README "Notes" section | Kept in `docs/live-demo-transcripts.md` for now | Finalising the README is task 7.2 |
