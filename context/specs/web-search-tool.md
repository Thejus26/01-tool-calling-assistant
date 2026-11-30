# Spec 6.1: Web Search Tool

- **Task**: 6.1 `web-search-tool` · Phase 6 Third tool & hardening · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 3.1, 5.2, **decision D-3 (search API, or the alternative third tool)**
- **Branch**: `feature/web-search-tool`

## Goal
Give the project its third working tool (the overview asks for 2–3). Default plan: a `web_search` tool backed by a search API. If D-3 chooses no search API, build the **alternative: `convert_units`** described at the end. Either way the project ends with 3 tools.

## Prerequisite (search path)
Pick a search API with a free tier and an API key (for example Tavily or Brave Search). Read its current docs with `/research` and record the endpoint, auth header, request parameters and response fields in `docs/web-search-api.md` before coding. **Nothing below about the provider's response shape is verified.**

## Deliverables
1. `src/assistant/tools/web_search.py`
2. `src/assistant/config.py` (modified): add `search_api_key: str | None` from `SEARCH_API_KEY` (optional, `repr=False`).
3. `src/assistant/tools/__init__.py` (modified): register `web_search` **only when** `settings.search_api_key` is set.
4. `.env.example`: add `# SEARCH_API_KEY=your-key-here`.
5. `tests/test_web_search.py`; extend `tests/test_config.py` and the registry test in `tests/test_cli.py`.

## Key Signatures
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
            "query": {"type": "string", "minLength": 1, "maxLength": 300,
                      "description": "The search query."},
            "max_results": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS_LIMIT,
                            "description": "Number of results to return. Defaults to 5."},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)

def make_web_search(client: httpx.Client, *, api_key: str, timeout_s: float) -> ToolFunction:
    """Return web_search(query: str, max_results: int = 5) -> str bound to an HTTP client."""
```

## Behavior / Design Notes
- Output is a numbered plain-text list, one block per result:
  ```
  1. <title>
     <url>
     <snippet, at most 300 chars>
  ```
  The whole string is cut to `MAX_OUTPUT_CHARS` with a trailing `[truncated]` marker. Strip control characters and collapse whitespace in titles and snippets.
- Web content is **untrusted text** the model will read. The tool never follows links, never executes anything, and never returns raw HTML.
- API key goes in the request header/parameter the provider requires, never in the URL query when a header is supported, and never in logs or error messages.
- Timeouts use `timeout_s` (`Settings.tool_timeout_s`).
- `max_results` defaults to 5.

## Errors
| Situation | Raised | Message gist |
|---|---|---|
| No results | none: return `No results found for '<query>'.` | (a normal result, not an error) |
| HTTP 401/403 | `ToolExecutionError` | `Search service rejected the request (check SEARCH_API_KEY).` |
| HTTP 429 | `ToolExecutionError` | `Search service rate limit reached. Try again later.` |
| Other HTTP 4xx/5xx | `ToolExecutionError` | `Search service returned HTTP N.` |
| Timeout / connection | `ToolExecutionError` | `Search service timed out.` / `Could not reach the search service.` |
| Bad JSON / unexpected shape | `ToolExecutionError` | `Search service returned an unexpected response.` |

## Test Scenarios (Definition of Done)
Mock transport only, no network.
1. Success: the request carries the query and result count; the output is the numbered list with title, URL and snippet.
2. `max_results` defaults to 5 and honours an explicit value; `0` and `11` are rejected by the schema (handler never called).
3. Long snippets are cut to 300 chars; total output never exceeds `MAX_OUTPUT_CHARS` and ends with the marker when cut.
4. Empty result list returns the "No results" sentence.
5. 401, 429, 500, a timeout, a connection error and malformed JSON each raise `ToolExecutionError` with the documented message.
6. The fake API key (`sk-test-123`) never appears in any error message or return value.
7. Titles containing newlines or control characters are cleaned.
8. Registration: with `SEARCH_API_KEY` unset the default registry has 2 tools; with it set, 3 (`calculator`, `get_weather`, `web_search`).

## Alternative if D-3 = "no search API": `convert_units`
- File `src/assistant/tools/unit_converter.py`; schema `convert_units(value: number, from_unit: string, to_unit: string)` with an enum of supported units: length (`mm`, `cm`, `m`, `km`, `in`, `ft`, `mi`), mass (`g`, `kg`, `lb`, `oz`), temperature (`c`, `f`, `k`).
- Pure function using a conversion table (temperature handled separately). Units from different categories raise `InvalidArgumentsError("Cannot convert length to mass.")`. Result formatted with `format(x, ".6g")` and both units.
- Tests: each category round trip, cross-category rejection, unknown unit rejected by schema, negative and zero values, absolute-zero guard for temperature (below 0 K raises `ToolExecutionError`).
- No `SEARCH_API_KEY`; always registered in the default registry (3 tools).

## Out of Scope
Fetching page contents, pagination, caching, multiple search backends.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
