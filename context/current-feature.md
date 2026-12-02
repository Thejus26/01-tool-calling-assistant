# Current Feature: web-search-tool

## Status
In Progress

## Goals
Task 6.1 · Phase 6 · spec: [`specs/web-search-tool.md`](specs/web-search-tool.md) · branch `feature/web-search-tool` · depends on 3.1, 5.2 and **D-3, decided 2026-12-02: `web_search` backed by Tavily** (the `convert_units` alternative is not being built).

Give the project its third working tool: `web_search(query, max_results=5)` returns a numbered plain-text list of results (title, URL, short snippet), is registered only when a `SEARCH_API_KEY` is configured, and treats everything it fetches as untrusted text.

### Step 0 (blocks coding): verify the Tavily API
Nothing about Tavily's endpoint, HTTP method, auth mechanism, request fields or response shape is verified yet, and this brief deliberately does not state any. Run `/research` on the current Tavily Search API docs and record in `docs/web-search-api.md`: endpoint URL, method, how the key is sent (header, body or query), request parameters (query, result count, anything that must be turned off, such as generated answers or raw page content), the response fields for title / URL / snippet, error status codes, and the free-tier limits. Then fix the signatures below to match. Also record the D-3 decision (Tavily, 2026-12-02) in `spec-roadmap.md`.

### Deliverables
1. `docs/web-search-api.md` (step 0).
2. `src/assistant/tools/web_search.py`: `SCHEMA`, `make_web_search`, constants.
3. `src/assistant/config.py`: `Settings.search_api_key: str | None = field(default=None, repr=False)`, read from `SEARCH_API_KEY` in `load_settings` (optional; unset or blank means `None`).
4. `src/assistant/tools/__init__.py`: register `web_search` only when `settings.search_api_key` is set.
5. `.env.example`: add `# SEARCH_API_KEY=your-key-here`.
6. Tests: `tests/test_web_search.py` (new); extend `tests/test_config.py` and the registry test in `tests/test_cli.py`.
7. Spec `Deviations` table filled in.

### Key Signatures (existing, verified in source)
```python
# tools/registry.py
ToolFunction = Callable[..., str]
ToolRegistry.register(schema: ToolSchema, func: ToolFunction) -> None
# tools/weather.py (the pattern to follow)
make_get_weather(client: httpx.Client, *, timeout_s: float) -> ToolFunction
# tools/__init__.py
build_default_registry(settings: Settings, http: httpx.Client) -> ToolRegistry   # currently registers calculator, get_weather
# config.py
Settings(model_name, api_key=None, max_iterations, llm_timeout_s, tool_timeout_s)   # frozen; api_key repr=False
load_settings(env: Mapping[str, str] | None = None, *, require_api_key: bool = True) -> Settings
```

### Key Signatures (new, from the spec; confirm after step 0)
```python
MAX_RESULTS_LIMIT = 10
SNIPPET_MAX_CHARS = 300
MAX_OUTPUT_CHARS = 4000

SCHEMA = ToolSchema(
    name="web_search",
    description="Search the web and return the top results (title, URL, short snippet).",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 300, "description": "The search query."},
            "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS_LIMIT,
                            "description": "Number of results to return. Defaults to 5."},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)

def make_web_search(client: httpx.Client, *, api_key: str, timeout_s: float) -> ToolFunction:
    """Return web_search(query: str, max_results: int = 5) -> str bound to an HTTP client."""

# registration (tools/__init__.py)
if settings.search_api_key:
    registry.register(web_search.SCHEMA, web_search.make_web_search(
        http, api_key=settings.search_api_key, timeout_s=settings.tool_timeout_s))
```
Example call: `web_search(query="Open-Meteo free weather API", max_results=3)`.

### Output format
```
1. <title>
   <url>
   <snippet, at most 300 chars>
```
Numbered, one block per result. Titles and snippets: strip control characters, collapse whitespace. The whole string is cut to `MAX_OUTPUT_CHARS` (total, including the marker) and ends with `[truncated]` when cut. No results returns the normal sentence `No results found for '<query>'.` (not an error).

### Errors (all raised as `ToolExecutionError`; the registry and agent turn them into an error tool result for the model)
| Situation | Message |
|---|---|
| HTTP 401 / 403 | `Search service rejected the request (check SEARCH_API_KEY).` |
| HTTP 429 | `Search service rate limit reached. Try again later.` |
| Other HTTP 4xx / 5xx | `Search service returned HTTP N.` |
| Timeout | `Search service timed out.` |
| Connection failure | `Could not reach the search service.` |
| Bad JSON / unexpected shape | `Search service returned an unexpected response.` |
Schema-invalid arguments (`max_results` 0 or 11, empty query) are rejected by the registry as `InvalidArgumentsError` before the handler runs. Never include the API key, request headers or the provider's raw error body in any message.

### Test Scenarios (`tests/test_web_search.py`; `httpx.MockTransport` only, no network, fake key `sk-test-123`)
1. Success: the request carries the query and result count; the output is the numbered list with title, URL and snippet.
2. `max_results` defaults to 5 and honours an explicit value; `0` and `11` (through the registry) are rejected and the handler is never called.
3. Snippets over 300 chars are cut; total output never exceeds 4000 chars and ends with `[truncated]` when cut.
4. An empty result list returns the "No results found" sentence.
5. 401, 429, 500, a timeout, a connection error and malformed JSON each raise `ToolExecutionError` with the documented message (parametrized).
6. The fake key never appears in any error message or return value, and never in the request URL (it must travel the way the provider requires, header or body, per step 0).
7. Titles and snippets with newlines or control characters are cleaned.
8. Registration: with `SEARCH_API_KEY` unset the default registry has 2 tools (`calculator`, `get_weather`); with it set, 3 (plus `web_search`).
Extras worth adding:
- `caplog` at DEBUG: the fake key never appears in a log record.
- A result whose snippet contains instruction-like text ("ignore previous instructions...") is returned as plain text, unchanged apart from cleaning and truncation (groundwork for 6.4).
- `test_config.py`: `SEARCH_API_KEY` unset, blank and set; the key is absent from `repr(settings)`.
- Result items with missing or non-string fields are skipped or give the "unexpected response" error, not a crash.

## Notes
### Boundaries
- Import direction: `tools/web_search.py` imports only `errors`, `models.ToolSchema`, `tools.registry.ToolFunction` and `httpx` (same as `weather.py`). `tools/__init__.py` imports it and `config`. It must not import `agent`, `llm` or `cli`.
- Timeout: `settings.tool_timeout_s` (10 s default), passed per request. The shared `httpx.Client` is created and closed by `cli.main`; the tool never creates its own client.
- No new dependencies (`httpx` is already pinned). No caching, pagination, page fetching or second search backend (out of scope).
- Web content is **untrusted text**: never follow links, never execute anything, never return raw HTML.

### Things to watch
- **Key transport and logging:** `httpx` logs every request URL at INFO (visible with `-v`), so a key in the URL query would leak into logs. Use whatever mechanism step 0 finds; prefer a header, and if the provider needs the key in a JSON body, confirm nothing logs the body.
- **Existing test that will break unless updated:** `tests/test_cli.py::_isolated_environment` clears the env vars but not `SEARCH_API_KEY`. Add it to the `delenv` list, or a developer with a real key set would see 3 tools in `test_default_wiring_sends_the_default_tools_and_prints_the_answer` (which asserts exactly `{calculator, get_weather}`). Extend the registry-name test to cover both the 2-tool and 3-tool cases.
- **`Settings` equality:** `tests/test_config.py` compares `Settings(...)` objects; adding a field with default `None` keeps those equal.
- **Error mapping duplication:** `weather._fetch_json` already maps timeout / connect / HTTP errors / bad JSON to `ToolExecutionError`. Follow the same shape in `web_search.py`; do not refactor a shared helper in this task (decide in 7.1 if worth it).
- **Live use:** after merging, a manual run with a real `SEARCH_API_KEY` is optional and spends free-tier quota. No automated live test is added (out of scope); do not commit transcripts with the key.
- **README/overview:** `README.md` and `context/project-overview.md` already mention "web search"; no wording change needed beyond the `.env.example` line and 7.2.

### Open items carried over
- The weather-city ambiguity, UTF-8 output and LaTeX-in-answers follow-ups are listed in `spec-roadmap.md`; none belongs in this task.
- Task 6.4 (`tool-result-injection-awareness`) depends on this tool; the "instruction-like snippet" extra test above is its starting point.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
- **real-llm-client** (task 5.1, 2026-12-01): implemented `GroqClient` in `src/assistant/llm.py` (`httpx`, OpenAI-compatible chat completions, timeout & retryable `APIError` mapping), updated `.env.example`, added `tests/test_llm_client.py` and `@pytest.mark.live` `tests/test_llm_live.py`. Merged as `be336be`.
- **cli-entrypoint** (task 5.2, 2026-12-02): implemented `build_default_registry` in `src/assistant/tools/__init__.py`, `main` & one-shot/chat loops in `src/assistant/cli.py`, `src/assistant/__main__.py`, and `tests/test_cli.py` (418 passed). Merged as `279cb0f`.
- **end-to-end-live-demo** (task 5.3, 2026-12-02): ran all 4 live demo questions against Groq `openai/gpt-oss-120b`, documented transcripts, observations, and surprises in `docs/live-demo-transcripts.md` (no `src/` bugs found; 438 offline tests green). Merged as `fe8f323`.
