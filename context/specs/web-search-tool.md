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
| D1 | HTTP 401/403 map to the key-rejected message; other 4xx/5xx to `HTTP N` | Also: 432 and 433 map to `Search service usage limit reached (check the SEARCH_API_KEY plan).`; 434 maps to the rate-limit message | Tavily documents 432 (plan or key limit), 433 (pay-as-you-go limit) and 434 (capacity); "HTTP 432" tells the model nothing. 401 is the only documented bad-key code; 403 is kept defensively (`docs/web-search-api.md`) |
| D2 | Not specified: validation inside the tool | `query` (non-blank, at most 300 chars, UTF-8 encodable) and `max_results` (whole number 1..10, not a bool; `5.0` accepted and sent as `5`) are validated in the tool as well as by the schema. A query made only of invisible characters counts as blank and is rejected (emptiness is judged on the cleaned text; the original stripped query is what is sent) | A lone-surrogate query, a whitespace-only query, an invisible-only query, or `5.0` passed the schema and then failed inside `httpx` or reached the provider |
| D3 | Not specified: unusable API key | `make_web_search` raises `ConfigError("SEARCH_API_KEY is not a valid API key (unsupported characters).")` for an empty, non-ASCII, non-printable or space-containing key; `cli.main` turns it into `Error: ...`, exit 2 | A non-ASCII key made `httpx` fail with a message quoting one of the key's characters, which the registry then showed to the model |
| D4 | Empty results return the "No results found" sentence | Only for an empty `results` list. A non-empty list in which **no** item is usable raises `ToolExecutionError("Search service returned an unexpected response.")` | A renamed provider field would otherwise look like "no hits" |
| D5 | Strip control characters and collapse whitespace | Also removes Unicode format (`Cf`), surrogate, private-use and unassigned (`Cn`) characters, and invisible characters the categories miss: variation selectors (U+FE00-FE0F, U+E0100-E01EF), combining grapheme joiner U+034F, Khmer inherent vowels U+17B4-17B5, Mongolian free variation selectors U+180B-180F, Hangul fillers (U+115F, U+1160, U+3164, U+FFA0) and Braille blank U+2800. C1 controls become spaces. Titles are capped at 200 characters. **Accepted losses:** emoji presentation selectors and emoji ZWJ sequences are split; characters unassigned in the running Python's Unicode database (Python 3.10 has Unicode 13, so some newer emoji and scripts) are dropped. The `Cn` rule depends on the interpreter's Unicode version in both directions: older versions drop newer characters, and a future invisible character that is not `Cf` would pass on newer Pythons. Not covered: homoglyphs, stacked combining marks and Unicode normalisation (fullwidth letters) | Zero-width, bidi, tag and variation-selector characters can hide instructions from a reader while the model still sees them. Security was preferred over fidelity for emoji and brand-new characters |
| D6 | `Content-Type` header implied | Only `Authorization` is set explicitly; `httpx` adds the JSON content type for `json=` | The explicit header was redundant |
| D7 | Not specified: `RecursionError` | Deeply nested JSON maps to the "unexpected response" message (as in `weather.py` and `llm.py`) | It previously escaped as a generic `Tool 'web_search' failed: RecursionError` |
| D8 | `Settings.search_api_key` position | Added as the **last** field of `Settings` | Inserting it earlier would silently shift positional arguments |
| D9 | Blank `SEARCH_API_KEY` | `load_settings` treats unset or blank as `None` (tool not registered). For a `Settings` built directly: `None` or `""` means not configured (tool not registered), while a whitespace-only key makes `build_default_registry` raise `ConfigError` | Failing loudly on a malformed key beats silently dropping the tool when the settings object is built by hand; an empty string is the ordinary "not set" value |
| D10 | Tavily request limits | `query` at most 300 and `max_results` 1..10 are **our** limits, not Tavily's (Tavily: `max_results` 0..20; its own pages say 400 and 1500 for query length) | See `docs/web-search-api.md` |
| D11 | Not specified: URL field and truncation | A URL is shown only if, after cleaning, it is one token (no spaces) of at most 500 characters with an `http`/`https` scheme and a host, with no credentials (`https://a.com@evil.com/` reads as a.com but goes to evil.com) and a valid port, and none of the characters RFC 3986 disallows in a URL (backslash, `<`, `>`, `"`, `{`, `}`, `|`, `^`, backtick). A backslash is read as a slash by browsers but not by `urllib`, so a URL made of `https://evil.com`, a backslash and `.trusted.com/` would look like trusted.com but go to evil.com Anything else, including a raw value over 2,000 characters, skips the item; a URL is never cut. When the 4,000-character budget is exceeded, whole trailing results are dropped and `[truncated]` is appended, so no result is ever cut in the middle | A URL field with spaces is free text (a second instruction channel next to the snippet); a cut URL points somewhere else; `http://@` has no host; a mid-result cut could leave a half URL |
| D12 | Not specified: ZWJ/ZWNJ | U+200C and U+200D are kept only **directly** after a *kept* non-ASCII letter or mark (so Malayalam chillu letters and Persian half-spaces survive). A second joiner in a row, one after ASCII, between emoji, at the start, or after any removed character (including hidden marks such as U+FE0F or U+034F) is removed. Cost: a hostile page can still place at most one joiner after each non-ASCII letter or mark, a low-bandwidth hidden channel | Dropping all format characters broke Indic scripts and Persian; a "between two letters" rule would break chillu letters, which end a word; remembering removed characters let a joiner run survive after hidden marks |
| D13 | `max_results` results are returned | Unusable items are skipped without using up the quota: the tool scans up to 50 provider items and stops at `max_results` usable ones | With the first items malformed the tool raised "unexpected response" although later items were fine |
