"""Live smoke tests against the real Groq API. Skipped by default; run with `pytest -m live`.

Needs `LLM_API_KEY` and `MODEL_NAME` in `.env`. The tests skip (not fail) when they are missing,
when the free tier answers HTTP 429, when the call times out, or when the model answers without
using the tool (that last case says nothing about the client).
"""

from collections.abc import Callable
from typing import TypeVar

import pytest

from assistant.config import load_settings
from assistant.errors import APIError, ConfigError, LLMTimeoutError
from assistant.llm import GroqClient
from assistant.models import LLMResponse, Message, ToolResult
from assistant.tools.calculator import SCHEMA as CALCULATOR_SCHEMA

pytestmark = pytest.mark.live

T = TypeVar("T")
PROMPT = "Use the calculator tool to compute 1234 * 5678."


def _client() -> GroqClient:
    try:
        return GroqClient(load_settings())
    except ConfigError as exc:
        pytest.skip(f"live test needs LLM_API_KEY and MODEL_NAME: {exc}")


def _call(fn: Callable[[], T]) -> T:
    """Run a live call, turning rate limits and timeouts into skips."""
    try:
        return fn()
    except LLMTimeoutError:
        pytest.skip("the live call timed out")
    except APIError as exc:
        if exc.status_code == 429:
            pytest.skip("rate limited (HTTP 429) on the free tier")
        raise


def _ask_for_calculation(client: GroqClient) -> LLMResponse:
    """Send the calculator prompt; skip if the model chose to answer without the tool."""
    response = _call(lambda: client.send([Message.user(PROMPT)], [CALCULATOR_SCHEMA]))
    if not response.has_tool_requests:
        pytest.skip("the model answered without calling the calculator")
    return response


def test_live_plain_reply() -> None:
    client = _client()
    response = _call(lambda: client.send([Message.user("Reply with the single word: pong")], []))
    assert response.text.strip()


def test_live_calculator_tool_request() -> None:
    response = _ask_for_calculation(_client())
    request = response.tool_requests[0]
    assert request.name == "calculator"
    assert "expression" in request.arguments


@pytest.mark.parametrize("is_error", [False, True])
def test_live_tool_result_round_trip(is_error: bool) -> None:
    """Second request: assistant `tool_calls` plus a `tool` message, normal and error results.

    This is the request that settles the open questions in docs/tool-use-message-format.md
    section 7 (no `name` field, `content: null` echo, the `{"error", "is_error"}` content).
    """
    client = _client()
    first = _ask_for_calculation(client)
    results = [
        ToolResult(r.id, "Division by zero.", is_error=True)
        if is_error
        else ToolResult(r.id, "7006652")
        for r in first.tool_requests  # answer every request that the echoed message carries
    ]
    history = [
        Message.user(PROMPT),
        Message.assistant(first.text, first.tool_requests),
        Message.tool(results),
    ]
    final = _call(lambda: client.send(history, [CALCULATOR_SCHEMA]))
    assert final.text.strip() or final.has_tool_requests  # the API accepted the history
