"""Tests for assistant.models."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

import assistant.models as models_module
from assistant.models import LLMResponse, Message, ToolRequest, ToolResult, ToolSchema


def _req(id: str = "call_1") -> ToolRequest:
    return ToolRequest(id=id, name="calculator", arguments={"expression": "1+1"})


def test_user_message() -> None:
    msg = Message.user("hi")
    assert msg.role == "user"
    assert msg.content == "hi"
    assert msg.tool_requests == ()
    assert msg.tool_results == ()


def test_assistant_text_message() -> None:
    msg = Message.assistant("x")
    assert msg.role == "assistant"
    assert msg.content == "x"
    assert msg.tool_requests == ()


def test_assistant_with_tool_requests_converts_to_tuple() -> None:
    req = _req()
    msg = Message.assistant("", [req])
    assert msg.content == ""
    assert msg.tool_requests == (req,)
    assert isinstance(msg.tool_requests, tuple)


def test_assistant_with_text_and_tool_requests() -> None:
    req = _req()
    msg = Message.assistant("let me check", [req])
    assert msg.content == "let me check"
    assert msg.tool_requests == (req,)


def test_empty_assistant_message_is_allowed() -> None:
    """Pinned on purpose: the loop (task 4.3) handles an empty model response."""
    msg = Message.assistant()
    assert msg.content == ""
    assert msg.tool_requests == ()
    assert Message(role="assistant").tool_requests == ()


def test_direct_construction_coerces_lists_to_tuples() -> None:
    req = _req()
    result = ToolResult("call_1", "2")
    assert Message(role="assistant", tool_requests=[req]).tool_requests == (req,)  # type: ignore[arg-type]
    assert Message(role="tool", tool_results=[result]).tool_results == (result,)  # type: ignore[arg-type]
    coerced = LLMResponse(tool_requests=[req])  # type: ignore[arg-type]
    assert coerced.tool_requests == (req,)
    assert isinstance(coerced.tool_requests, tuple)


def test_tool_message_converts_to_tuple() -> None:
    result = ToolResult(tool_request_id="call_1", content="2")
    msg = Message.tool([result])
    assert msg.role == "tool"
    assert msg.content == ""
    assert msg.tool_results == (result,)
    assert isinstance(msg.tool_results, tuple)


def test_tool_message_keeps_result_order() -> None:
    results = [ToolResult("a", "1"), ToolResult("b", "2", is_error=True)]
    assert Message.tool(results).tool_results == tuple(results)


def test_user_requires_non_empty_content() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        Message.user("")


def test_user_rejects_tool_fields() -> None:
    with pytest.raises(ValueError, match="user message cannot carry"):
        Message(role="user", content="hi", tool_requests=(_req(),))
    with pytest.raises(ValueError, match="user message cannot carry"):
        Message(role="user", content="hi", tool_results=(ToolResult("a", "b"),))


def test_assistant_rejects_tool_results() -> None:
    with pytest.raises(ValueError, match="tool results"):
        Message(role="assistant", content="x", tool_results=(ToolResult("a", "b"),))


def test_tool_message_requires_results() -> None:
    with pytest.raises(ValueError, match="at least one"):
        Message.tool([])


def test_tool_message_rejects_content_and_requests() -> None:
    result = ToolResult("a", "b")
    with pytest.raises(ValueError, match="tool message cannot carry"):
        Message(role="tool", content="x", tool_results=(result,))
    with pytest.raises(ValueError, match="tool message cannot carry"):
        Message(role="tool", tool_requests=(_req(),), tool_results=(result,))


def test_unknown_role_rejected() -> None:
    with pytest.raises(ValueError, match="unknown role"):
        Message(role="system", content="x")  # type: ignore[arg-type]


def test_messages_are_frozen() -> None:
    msg = Message.user("hi")
    with pytest.raises(FrozenInstanceError):
        msg.content = "changed"  # type: ignore[misc]


def test_tool_result_defaults_to_not_error() -> None:
    assert ToolResult("a", "b").is_error is False


def test_tool_schema_fields() -> None:
    schema = ToolSchema("calc", "does math", {"type": "object"})
    assert (schema.name, schema.description, schema.parameters) == (
        "calc",
        "does math",
        {"type": "object"},
    )


def test_has_tool_requests_false_for_text_only() -> None:
    assert LLMResponse(text="done").has_tool_requests is False
    assert LLMResponse().has_tool_requests is False


def test_has_tool_requests_true_with_requests() -> None:
    assert LLMResponse(tool_requests=(_req(),)).has_tool_requests is True


def test_empty_llm_response_is_allowed() -> None:
    """Pinned on purpose: the loop (task 4.3) handles an empty model response."""
    resp = LLMResponse()
    assert (resp.text, resp.tool_requests) == ("", ())


def test_llm_response_is_frozen() -> None:
    resp = LLMResponse(text="done")
    with pytest.raises(FrozenInstanceError):
        resp.text = "changed"  # type: ignore[misc]


def test_models_imports_nothing_from_assistant_package() -> None:
    source = Path(models_module.__file__).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            assert not any(a.name.split(".")[0] == "assistant" for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert (node.module or "").split(".")[0] != "assistant"
