# Tavily Web Search API Reference

Researched on **2026-12-02** from the official Tavily documentation. Each fact below names its source. Two caveats:

- The pages were read through a summarising fetch tool, so quotes may be lightly paraphrased. Re-check the exact wording on the page before treating a quote as literal.
- Tavily's own pages disagree in two places (query length, default `max_results`). Those are flagged below, and the code does not depend on either default.

Sources:

| ID | Page |
|---|---|
| S1 | Search endpoint reference: https://docs.tavily.com/documentation/api-reference/endpoint/search |
| S2 | API reference introduction: https://docs.tavily.com/documentation/api-reference/introduction |
| S3 | Rate limits: https://docs.tavily.com/documentation/rate-limits |
| S4 | API credits: https://docs.tavily.com/documentation/api-credits |
| S5 | Search best practices: https://docs.tavily.com/documentation/best-practices/best-practices-search |
| S6 | Changelog: https://docs.tavily.com/changelog |

## What Tavily documents

### Endpoint and authentication (S1, S2)

- `POST https://api.tavily.com/search`.
- The key is sent as `Authorization: Bearer <token>`; the docs' example token starts with `tvly-`. The `/search` schema declares bearer authentication and its request body has **no** `api_key` field. No other method is documented.

### Request body (S1 unless noted; only `query` is required)

| Parameter | Documented type, default and range |
|---|---|
| `query` | string. S1 gives no length limit. S5 says to keep it under 1500 characters; a Tavily help article (seen only as a search snippet, not fetched) says under 400 characters. **The two limits conflict**, and which one the API enforces was not found. |
| `max_results` | integer, minimum 0, maximum 20, **default 10** in S1. S5 says the default is 5. S1 is the API reference, but the two pages conflict. |
| `search_depth` | `basic` (default), `fast`, `ultra-fast` (1 credit each) and `advanced` (2 credits) (S1; S4 confirms basic = 1 and advanced = 2). |
| `include_answer` | default `false`; also accepts `true`, `"basic"`, `"advanced"`. |
| `include_raw_content` | default `false`; also accepts `true`, `"markdown"`, `"text"`. Can make responses large. |
| `include_images` | boolean, default `false`; adds an `images` list. |
| `chunks_per_source` | integer 1 to 3, default 3. Snippets are about 500 characters each (basic, fast), joined with `[...]` in `content`. |
| `auto_parameters` | default `false`. When `true` it may pick `advanced` depth (2 credits), and `include_answer`, `include_raw_content` and `max_results` must then be set manually (S1, S6). |
| others (not used) | `include_image_descriptions`, `include_favicon`, `include_usage`, `include_published_date`, `topic`, `time_range`, `start_date`, `end_date`, `max_age_hours`, `include_domains`, `exclude_domains`, `country`, `language`, `exact_match`, `safe_search`, and a few more. |

### Response, `200 OK` (S1)

- Top level: `query`, `answer`, `images`, `results`, `auto_parameters` (only when enabled), `response_time` (seconds), `usage`, `request_id`. The schema marks `query`, `results`, `images`, `response_time` and `answer` as required, even though `answer` only appears when `include_answer` is set, so parse defensively.
- Each item in `results`: `title`, `url`, `content` (the snippet; chunks joined with `[...]`), `score`, plus `raw_content` (string or null), `published_date` (string or null), `favicon`, `images` and `id` when requested.
- Whether `title`, `url` or `content` can be null or missing was **not found**. `max_results` may be 0, so an empty `results` list is possible. A documented statement that a normal query can return none was not found.

### HTTP status codes (S1, S2)

Error bodies look like `{"detail": {"error": "..."}}`, except `422`, where `detail` is an array.

| Code | Documented meaning |
|---|---|
| 200 | Search results returned successfully. |
| 400 | Bad request; the request is invalid. |
| 401 | Unauthorized: the API key is wrong or missing. |
| 422 | Request validation failed; `detail` lists the invalid fields. |
| 429 | Too many requests. A `Retry-After` header (seconds) may be present. |
| 432 | Key limit or plan limit exceeded. |
| 433 | Pay-as-you-go limit exceeded. |
| 434 | Flex tier capacity exceeded (can happen on non-paying plans with live fetching; retry). |
| 500 | Internal server error. |

`403`, `502`, `503` and `504` are **not documented**.

### Limits and credits (S3, S4)

- Free tier: **1,000 API credits per month, no credit card required** (S4). A `basic` search costs 1 credit, `advanced` 2.
- Rate limit on the free (Researcher) plan: **100 requests per minute**; paid plans 1,000 to 1,500 RPM (S3). Limits are per organisation (or per user for personal accounts), and all keys in the account share them. Exceeding a limit returns `429`.
- What happens when credits run out on a non-pay-as-you-go plan is not described on S4; the status table gives `432` for "key limit or plan limit exceeded".

### Untrusted content

Not found: the pages checked say nothing about prompt injection or handling untrusted web text. This project treats `content` (and any other provider text) as untrusted on its own initiative.

## What this project sends and enforces (our choices, not Tavily's)

| Item | Our value | Why |
|---|---|---|
| Request | `POST` with JSON body and the `Authorization: Bearer` header only | Matches S1. The key is never put in the URL or body, because `httpx` logs request URLs at INFO. |
| Body fields | `query`, `max_results`, `search_depth: "basic"`, `include_answer: false`, `include_raw_content: false`, `include_images: false` | Smallest, cheapest response (1 credit); no generated answer or page text to inject into the prompt. `max_results` is always sent, because the docs disagree on its default. |
| `max_results` | 1 to 10, default 5 | **Our own limit** (Tavily allows 0 to 20) to keep the model's context small. |
| `query` | 1 to 300 characters, stripped, must be UTF-8 encodable; a query of only invisible characters counts as blank | **Our own limit.** 300 is under both of Tavily's conflicting limits (400 and 1500). |
| Fields read | `results[].title`, `results[].url`, `results[].content` | Other fields are ignored. Items without a usable title, or whose URL is not a single `http(s)` URL with a host and no credentials (spaces, no host, user info, bad port, over 500 characters, or a character not valid in a URL such as a backslash, `<`, `>`, `"`, `{`, `}`, `|`, `^` or a backtick), are skipped without using up the `max_results` quota; at most 50 provider items are scanned. |
| Output caps | title 200, URL 500 (longer: item skipped, never cut), snippet 300, total 4000 characters | Bounds what untrusted text reaches the model. When the total is exceeded, whole trailing results are dropped and `[truncated]` is appended, so a result or URL is never cut in the middle. The response body itself is read in full by `httpx` (not capped); only the output is bounded. |
| Text cleaning | control characters become spaces; zero-width, bidi, tag, private-use, unassigned and format characters, lone surrogates, variation selectors, the combining grapheme joiner, Khmer inherent vowels, Hangul fillers and the Braille blank are removed; ZWJ/ZWNJ are kept only directly after a kept non-ASCII letter or mark; whitespace collapsed | Hidden characters are a way to smuggle instructions to the model. Accepted losses: emoji ZWJ sequences and presentation selectors are split, and characters newer than the interpreter's Unicode database are dropped. Not covered: homoglyphs. |
| Results | an empty `results` list returns `No results found for '<query>'.`; a non-empty list in which no item is usable, a non-object body, a missing `results` list, invalid JSON (including deeply nested) all raise `Search service returned an unexpected response.` | A changed response shape must not look like "no hits". |
| Status mapping | 401, 403 → key rejected; 429, 434 → rate limit; 432, 433 → usage limit; other non-2xx → `HTTP N`; timeout / connection → fixed messages | Tavily documents 401 for a bad key; 403 is not documented but is mapped defensively. 432 and 433 mean the plan is exhausted, which is more useful to the model than "HTTP 432". |
| Key check | ASCII, printable, no spaces, else `ConfigError` (without echoing the key) | A key that cannot be an HTTP header would otherwise fail inside `httpx` with an error text that quotes one of its characters. |
| Timeout | `Settings.tool_timeout_s` (10 s default) per request phase | No call without a timeout. |

## Illustrative response shape (not a real response; values are made up)

```json
{
  "query": "example query",
  "results": [
    {"title": "Example page", "url": "https://example.com/", "content": "A short snippet.", "score": 0.5}
  ],
  "response_time": 0.5
}
```
