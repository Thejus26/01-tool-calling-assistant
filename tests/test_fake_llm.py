"""Tests for the scripted FakeLLM in tests.fakes."""

from __future__ import annotations

import pytest

from assistant.errors import APIError, LLMTimeoutError
from assistant.llm import LLMClient
from assistant.models import Message, ToolSchema
from tests.fakes import FakeLLM, FakeLLMFactory, text_response, tool_request, tool_response

SCHEMA = ToolSchema("calculator", "math", {"type": "object", "properties": {}})


def test_returns_scripted_responses_in_order(make_fake_llm: FakeLLMFactory) -> None:
    first = tool_response(tool_request("calculator", {"expression": "1+1"}))
    second = text_response("2")
    fake = make_fake_llm([first, second])
    history = [Message.user("1+1?")]

    assert fake.send(history, [SCHEMA]) is first
    assert fake.send(history, [SCHEMA]) is second
    assert fake.remaining == 0


def test_records_one_call_per_send(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("a"), text_response("b")])
    fake.send([Message.user("q1")], [SCHEMA], system="be brief")
    fake.send([Message.user("q2")], [])

    assert len(fake.calls) == 2
    assert fake.calls[0].messages == (Message.user("q1"),)
    assert fake.calls[0].tools == (SCHEMA,)
    assert fake.calls[0].system == "be brief"
    assert fake.calls[1].tools == ()
    assert fake.calls[1].system is None


def test_remaining_counts_down(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("a"), text_response("b")])
    assert fake.remaining == 2
    fake.send([Message.user("q")], [])
    assert fake.remaining == 1


def test_raises_scripted_exception(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([APIError("boom"), LLMTimeoutError("slow"), text_response("ok")])
    history = [Message.user("q")]

    with pytest.raises(APIError):
        fake.send(history, [])
    with pytest.raises(LLMTimeoutError):
        fake.send(history, [])
    assert fake.send(history, []).text == "ok"


def test_failed_call_is_still_recorded(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([APIError("boom")])
    with pytest.raises(APIError):
        fake.send([Message.user("q")], [])
    assert len(fake.calls) == 1


def test_raises_assertion_error_when_exhausted(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("only")])
    fake.send([Message.user("q")], [])
    with pytest.raises(AssertionError, match="script exhausted"):
        fake.send([Message.user("q")], [])


def test_empty_script_fails_immediately(make_fake_llm: FakeLLMFactory) -> None:
    with pytest.raises(AssertionError, match="script exhausted"):
        make_fake_llm([]).send([Message.user("q")], [])


def test_calls_hold_a_snapshot_not_a_live_reference(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("a")])
    history = [Message.user("q")]
    fake.send(history, [SCHEMA])

    history.append(Message.assistant("a"))

    assert isinstance(fake.calls[0].messages, tuple)
    assert len(fake.calls[0].messages) == 1
    assert fake.calls[0].messages == (Message.user("q"),)


def test_script_list_is_copied(make_fake_llm: FakeLLMFactory) -> None:
    script = [text_response("a")]
    fake = make_fake_llm(script)
    script.clear()
    assert fake.remaining == 1


def test_builders() -> None:
    req = tool_request("weather", {"city": "Paris"})
    assert (req.id, req.name, req.arguments) == ("call_1", "weather", {"city": "Paris"})
    assert tool_request("weather", {}, id="x").id == "x"

    resp = tool_response(req, tool_request("calculator", {}, id="call_2"), text="thinking")
    assert resp.text == "thinking"
    assert [r.id for r in resp.tool_requests] == ["call_1", "call_2"]
    assert resp.has_tool_requests

    final = text_response("done")
    assert final.text == "done"
    assert not final.has_tool_requests


def test_fake_llm_satisfies_llm_client_protocol() -> None:
    client: LLMClient = FakeLLM([text_response("hi")])
    assert client.send([Message.user("q")], []).text == "hi"
