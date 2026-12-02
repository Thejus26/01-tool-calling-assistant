"""Tavily-backed web search tool.

Everything this tool returns is untrusted web text for the model to read. It is cleaned and
bounded, but never executed, followed or interpreted.
"""

from __future__ import annotations

import logging
import unicodedata
from typing import Any
from urllib.parse import urlsplit

import httpx

from assistant.errors import ConfigError, InvalidArgumentsError, ToolExecutionError
from assistant.models import ToolSchema
from assistant.tools.registry import ToolFunction

logger = logging.getLogger(__name__)

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
DEFAULT_MAX_RESULTS = 5
MAX_RESULTS_LIMIT = 10
QUERY_MAX_CHARS = 300
TITLE_MAX_CHARS = 200
URL_MAX_CHARS = 500
URL_MAX_RAW_CHARS = 4 * URL_MAX_CHARS  # longer raw URLs are skipped, never cut
SNIPPET_MAX_CHARS = 300
MAX_OUTPUT_CHARS = 4000
_MAX_ITEMS_SCANNED = 50  # the provider returns at most 20; this bounds work on a hostile reply
_TRUNCATION_MARKER = "\n[truncated]"
_UNEXPECTED = "Search service returned an unexpected response."

# Unicode categories removed from web text: format characters (zero-width space, bidi controls,
# tag characters), surrogates, private use and unassigned code points. Control characters become
# spaces. ZWJ/ZWNJ are format characters too; see `_joins_letter` for when they are kept.
_DROPPED_CATEGORIES = frozenset({"Cf", "Cs", "Co", "Cn"})
_JOINERS = frozenset({0x200C, 0x200D})
# Invisible characters that are NOT format characters, so the category check misses them:
# combining grapheme joiner, Hangul fillers, Khmer inherent vowels, Mongolian and general
# variation selectors, Braille blank. They can carry hidden text, so they are removed as well.
_HIDDEN_RANGES = (
    (0x034F, 0x034F),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x2800, 0x2800),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFFA0, 0xFFA0),
    (0xE0100, 0xE01EF),
)
_HIDDEN_CODE_POINTS = frozenset(
    code for low, high in _HIDDEN_RANGES for code in range(low, high + 1)
)
_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
# Characters that RFC 3986 does not allow in a URL. A backslash is the dangerous one: browsers
# treat it as a slash, `urllib` does not, so the two disagree about the host.
_INVALID_URL_CHARS = frozenset('\\<>"{}|^`')

SCHEMA = ToolSchema(
    name="web_search",
    description="Search the web and return the top results (title, URL, short snippet).",
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "minLength": 1,
                "maxLength": QUERY_MAX_CHARS,
                "description": "The search query.",
            },
            "max_results": {
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_RESULTS_LIMIT,
                "description": f"Number of results to return. Defaults to {DEFAULT_MAX_RESULTS}.",
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)


def _joins_letter(previous: str) -> bool:
    """Return True when a joiner after `previous` is meaningful text, not a hidden channel.

    ZWJ and ZWNJ are needed in Indic scripts (for example Malayalam chillu letters) and Persian,
    where they directly follow a non-ASCII letter or mark. Anywhere else (after ASCII, after
    another joiner, between emoji, at the start, or after any character that was removed) they
    are dropped, which also splits emoji ZWJ sequences.
    """
    return bool(previous) and not previous.isascii() and unicodedata.category(previous)[0] in "LM"


def _keep(char: str, previous: str) -> str:
    """Return what to emit for `char`: itself, a space, or "" when it is removed.

    `previous` is what was emitted for the previous character ("" when that one was removed).
    """
    category = unicodedata.category(char)
    if category == "Cc":
        return " "
    code = ord(char)
    if code in _JOINERS:
        return char if _joins_letter(previous) else ""
    if category in _DROPPED_CATEGORIES or code in _HIDDEN_CODE_POINTS:
        return ""
    return char


def _sanitize(text: str, scan_limit: int) -> str:
    """Drop control and invisible characters from the first `scan_limit` chars; collapse spaces."""
    kept: list[str] = []
    previous = ""
    for char in text[:scan_limit]:
        previous = _keep(char, previous)
        kept.append(previous)
    return " ".join("".join(kept).split())


def _clean_text(text: str, limit: int) -> str:
    """Sanitize `text` and cap it at `limit` characters."""
    # Scan a bounded prefix so a huge provider field cannot make this slow.
    return _sanitize(text, limit * 8)[:limit].rstrip()


def _clean_url(url: str) -> str | None:
    """Return a cleaned http(s) URL, or None when the value is not a usable single URL.

    A value with spaces is free text, not a URL, and an over-long one would have to be cut, so
    both are rejected instead of shown. So are URLs with credentials (`https://a.com@evil.com/`
    reads as a.com but goes to evil.com), a bad port, no host, and characters that are not valid
    in a URL (a backslash makes `https://evil.com\\.trusted.com/` read differently in a browser
    than in `urllib`).
    """
    if len(url) > URL_MAX_RAW_CHARS:
        return None
    clean = _sanitize(url, URL_MAX_RAW_CHARS)
    if not clean or len(clean) > URL_MAX_CHARS or " " in clean:
        return None
    if any(char in _INVALID_URL_CHARS for char in clean):
        return None
    try:
        parts = urlsplit(clean)
        _ = parts.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError:
        return None
    if parts.scheme not in _ALLOWED_URL_SCHEMES or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return clean


def _validate_query(query: object) -> str:
    """Return the stripped query or raise InvalidArgumentsError.

    Emptiness is judged on the cleaned text (so a query of only invisible characters is rejected),
    but the original stripped query is what is sent: the model chose it, and it is not shown back.
    """
    if not isinstance(query, str) or not _clean_text(query, QUERY_MAX_CHARS):
        raise InvalidArgumentsError("query must be a non-empty string.")
    clean = query.strip()
    if len(clean) > QUERY_MAX_CHARS:
        raise InvalidArgumentsError(f"query must be at most {QUERY_MAX_CHARS} characters.")
    try:
        clean.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise InvalidArgumentsError("query contains invalid characters.") from exc
    return clean


def _validate_max_results(value: object) -> int:
    """Return `value` as an int in 1..MAX_RESULTS_LIMIT or raise InvalidArgumentsError."""
    message = f"max_results must be a whole number from 1 to {MAX_RESULTS_LIMIT}."
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidArgumentsError(message)
    if isinstance(value, float) and not value.is_integer():
        raise InvalidArgumentsError(message)
    count = int(value)
    if not 1 <= count <= MAX_RESULTS_LIMIT:
        raise InvalidArgumentsError(message)
    return count


def _validate_api_key(api_key: str) -> None:
    """Reject a key that cannot be sent as an HTTP header, without echoing any of it."""
    if not api_key or not api_key.isascii() or not api_key.isprintable() or " " in api_key:
        raise ConfigError("SEARCH_API_KEY is not a valid API key (unsupported characters).")


def _format_result(item: object, index: int) -> str | None:
    """Format one provider result, or return None when it is unusable."""
    if not isinstance(item, dict):
        return None
    title = item.get("title")
    url = item.get("url")
    content = item.get("content")
    if not isinstance(title, str) or not isinstance(url, str):
        return None
    clean_title = _clean_text(title, TITLE_MAX_CHARS)
    clean_url = _clean_url(url)
    if not clean_title or clean_url is None:
        return None
    lines = [f"{index}. {clean_title}", f"   {clean_url}"]
    snippet = _clean_text(content, SNIPPET_MAX_CHARS) if isinstance(content, str) else ""
    if snippet:
        lines.append(f"   {snippet}")
    return "\n".join(lines)


def _fit_to_budget(blocks: list[str]) -> str:
    """Join result blocks, dropping whole trailing blocks (never cutting one) to fit the budget.

    A single block is at most about 1,000 characters, far below the budget, so the first block
    always fits.
    """
    output = "\n".join(blocks)
    if len(output) <= MAX_OUTPUT_CHARS:
        return output
    budget = MAX_OUTPUT_CHARS - len(_TRUNCATION_MARKER)
    fitted: list[str] = []
    used = 0
    for block in blocks:
        needed = len(block) + (1 if fitted else 0)  # one newline joins it to the previous block
        if used + needed > budget:
            break
        fitted.append(block)
        used += needed
    return "\n".join(fitted) + _TRUNCATION_MARKER


def _format_results(results: list[Any], query: str, max_results: int) -> str:
    """Format provider results into a numbered plain-text list within the output budget."""
    if not results:
        return f"No results found for '{_clean_text(query, QUERY_MAX_CHARS)}'."

    blocks: list[str] = []
    for item in results[:_MAX_ITEMS_SCANNED]:
        block = _format_result(item, len(blocks) + 1)
        if block is not None:
            blocks.append(block)
            if len(blocks) == max_results:
                break
    if not blocks:
        # The provider returned items, but none was usable: a changed response shape, not "no hits".
        raise ToolExecutionError(_UNEXPECTED)
    return _fit_to_budget(blocks)


def make_web_search(
    client: httpx.Client,
    *,
    api_key: str,
    timeout_s: float,
) -> ToolFunction:
    """Return `web_search(query: str, max_results: int = 5) -> str` bound to an HTTP client.

    Raises `ConfigError` (without echoing the key) when `api_key` cannot be sent as a header.
    """
    _validate_api_key(api_key)

    def web_search(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> str:
        """Return a numbered list of search results for `query`."""
        clean_query = _validate_query(query)
        count = _validate_max_results(max_results)
        payload = {
            "query": clean_query,
            "max_results": count,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        try:
            # A float timeout applies to each phase (connect/read/write/pool), not as a deadline.
            response = client.post(
                TAVILY_SEARCH_URL,
                json=payload,
                headers=headers,
                timeout=timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise ToolExecutionError("Search service timed out.") from exc
        except (httpx.RequestError, httpx.InvalidURL) as exc:
            raise ToolExecutionError("Could not reach the search service.") from exc

        logger.debug("web_search upstream=api.tavily.com status=%s", response.status_code)

        if response.status_code in (401, 403):
            raise ToolExecutionError("Search service rejected the request (check SEARCH_API_KEY).")
        if response.status_code in (429, 434):
            raise ToolExecutionError("Search service rate limit reached. Try again later.")
        if response.status_code in (432, 433):
            raise ToolExecutionError(
                "Search service usage limit reached (check the SEARCH_API_KEY plan)."
            )
        if not response.is_success:
            raise ToolExecutionError(f"Search service returned HTTP {response.status_code}.")

        try:
            data = response.json()
        except (ValueError, RecursionError) as exc:
            raise ToolExecutionError(_UNEXPECTED) from exc

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ToolExecutionError(_UNEXPECTED)

        return _format_results(data["results"], clean_query, count)

    return web_search
