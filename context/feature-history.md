# Feature Execution History Archive

Chronological archive (oldest to newest) of completed features for project 01, tool-calling assistant. `/feature complete` moves older entries here from `context/current-feature.md`. The five most recent features stay in `current-feature.md` until they are pushed out. Entries summarise the commit; see `git show <hash>` for detail.

## History
- **project-scaffold** (task 0.1, 2026-11-30): venv config, tooling, specs and project layout. Merged as `f27b37a`.
- **errors-hierarchy** (task 1.1, 2026-11-30): exception hierarchy rooted at `AssistantError`. Merged as `673ba70`.
- **config-loading** (task 1.2, 2026-11-30): `.env` loading with environment overrides and validation in `src/assistant/config.py`. Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): provider-neutral message types, the `LLMClient` protocol, and the scripted `FakeLLM` for tests. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `ToolRegistry` with JSON-schema argument validation and error wrapping into `ToolError`. Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): safe `ast`-based arithmetic tool, no `eval`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): Open-Meteo geocoding and forecast lookup. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): the core synchronous agent loop. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): registry dispatch wired into the loop. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): iteration guard, history rollback and LLM error isolation. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): Groq client with tool calling and error mapping. Merged as `be336be`, whose commit title wrongly says "GoogleGenAIClient"; the code in that commit is the Groq client.
- **cli-entrypoint** (task 5.2, 2026-12-02): CLI entry point, default tool registry and tests. Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): four live demo questions run against Groq `openai/gpt-oss-120b`, documented in `docs/live-demo-transcripts.md`. Merged as `fe8f323`.
