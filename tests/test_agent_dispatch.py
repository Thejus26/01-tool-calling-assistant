"""Tests for tool dispatch in the Agent loop (ToolError handling itself arrives in 4.3)."""

from __future__ import annotations

from typing import Any

import pytest

from assistant.agent import Agent
from assistant.errors import ToolError
from assistant.models import Message, ToolResult, ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import (
    FakeLLMFactory,
    assert_history_valid,
    text_response,
    tool_request,
    tool_response,
)

ADD_SCHEMA = ToolSchema(
    name="add",
    description="Add two integers.",
    parameters={
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
        "additionalProperties": False,
    },
)
ECHO_SCHEMA = ToolSchema(
    name="echo",
    description="Return the text unchanged.",
    parameters={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
        "additionalProperties": False,
    },
)


class Recorder:
    """A registry plus a log of every tool invocation (name and keyword arguments)."""

    def __init__(self) -> None:
        self.invocations: list[tuple[str, dict[str, Any]]] = []
        self.registry = ToolRegistry()
        self.registry.register(ADD_SCHEMA, self._add)
        self.registry.register(ECHO_SCHEMA, self._echo)

    def _add(self, a: int, b: int) -> str:
        self.invocations.append(("add", {"a": a, "b": b}))
        return str(a + b)

    def _echo(self, text: str) -> str:
        self.invocations.append(("echo", {"text": text}))
        return text


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


def test_one_tool_call_then_answer(make_fake_llm: FakeLLMFactory, recorder: Recorder) -> None:
    r1 = tool_request("add", {"a": 2, "b": 3}, id="r1")
    fake = make_fake_llm([tool_response(r1), text_response("The sum is 5.")])
    agent = Agent(fake, recorder.registry)

    answer = agent.run("what is 2+3?")

    assert answer == "The sum is 5."
    assert agent.history == (
        Message.user("what is 2+3?"),
        Message.assistant("", [r1]),
        Message.tool([ToolResult("r1", "5")]),
        Message.assistant("The sum is 5."),
    )
    assert recorder.invocations == [("add", {"a": 2, "b": 3})]
    assert_history_valid(agent.history)


def test_second_llm_call_receives_the_tool_result(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    r1 = tool_request("add", {"a": 2, "b": 3}, id="r1")
    fake = make_fake_llm([tool_response(r1), text_response("done")])

    Agent(fake, recorder.registry).run("go")

    assert len(fake.calls) == 2
    assert fake.calls[1].messages[-1] == Message.tool([ToolResult("r1", "5")])
    assert fake.calls[1].messages[-2] == Message.assistant("", [r1])


def test_two_requests_in_one_turn_run_in_order(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    r1 = tool_request("add", {"a": 1, "b": 1}, id="r1")
    r2 = tool_request("echo", {"text": "hi"}, id="r2")
    fake = make_fake_llm([tool_response(r1, r2), text_response("done")])
    agent = Agent(fake, recorder.registry)

    agent.run("go")

    assert recorder.invocations == [("add", {"a": 1, "b": 1}), ("echo", {"text": "hi"})]
    assert agent.history[2] == Message.tool([ToolResult("r1", "2"), ToolResult("r2", "hi")])
    assert len(fake.calls) == 2
    assert_history_valid(agent.history)


def test_chained_turns_grow_history_each_time(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    r1 = tool_request("add", {"a": 1, "b": 2}, id="r1")
    r2 = tool_request("add", {"a": 3, "b": 4}, id="r2")
    fake = make_fake_llm([tool_response(r1), tool_response(r2), text_response("3 and 7")])
    agent = Agent(fake, recorder.registry)

    assert agent.run("go") == "3 and 7"

    assert [len(call.messages) for call in fake.calls] == [1, 3, 5]
    assert agent.history == (
        Message.user("go"),
        Message.assistant("", [r1]),
        Message.tool([ToolResult("r1", "3")]),
        Message.assistant("", [r2]),
        Message.tool([ToolResult("r2", "7")]),
        Message.assistant("3 and 7"),
    )
    assert_history_valid(agent.history)


def test_assistant_turn_with_tool_requests_keeps_its_text(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    r1 = tool_request("echo", {"text": "x"}, id="r1")
    fake = make_fake_llm([tool_response(r1, text="Let me check."), text_response("ok")])
    agent = Agent(fake, recorder.registry)

    agent.run("go")

    assert agent.history[1] == Message.assistant("Let me check.", [r1])


def test_every_send_gets_the_registry_schemas(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")
    r2 = tool_request("echo", {"text": "b"}, id="r2")
    fake = make_fake_llm([tool_response(r1), tool_response(r2), text_response("done")])

    Agent(fake, recorder.registry).run("go")

    expected = tuple(recorder.registry.schemas())
    assert len(expected) == 2
    assert [call.tools for call in fake.calls] == [expected, expected, expected]


def test_arguments_reach_the_tool_exactly_as_sent(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    sent = {"text": "  spaced  \n and 'quoted' é"}
    fake = make_fake_llm(
        [tool_response(tool_request("echo", sent, id="r1")), text_response("done")]
    )

    Agent(fake, recorder.registry).run("go")

    assert recorder.invocations == [("echo", sent)]


def test_history_is_valid_after_several_runs(
    make_fake_llm: FakeLLMFactory, recorder: Recorder
) -> None:
    fake = make_fake_llm(
        [
            tool_response(tool_request("add", {"a": 1, "b": 1}, id="r1")),
            text_response("two"),
            tool_response(tool_request("add", {"a": 2, "b": 2}, id="r2")),
            text_response("four"),
        ]
    )
    agent = Agent(fake, recorder.registry)

    agent.run("first")
    agent.run("second")

    assert len(agent.history) == 8
    assert_history_valid(agent.history)


def test_failing_tool_leaves_history_valid_and_agent_reusable(
    make_fake_llm: FakeLLMFactory,
) -> None:
    def boom(text: str) -> str:
        raise RuntimeError(f"cannot echo {text}")

    registry = ToolRegistry()
    registry.register(ECHO_SCHEMA, boom)
    fake = make_fake_llm(
        [
            tool_response(tool_request("echo", {"text": "a"}, id="r1")),
            text_response("recovered"),
        ]
    )
    agent = Agent(fake, registry)

    # ToolError handling is task 4.3, so the error still propagates here.
    with pytest.raises(ToolError):
        agent.run("first")

    # Nothing from the failed turn but the user message: no dangling tool request.
    assert agent.history == (Message.user("first"),)
    assert_history_valid(agent.history)

    # A dangling assistant turn would break the next call; the agent keeps working.
    assert agent.run("second") == "recovered"
    assert_history_valid(agent.history)


# --- the history-validity helper itself -----------------------------------------------------


def test_helper_accepts_a_plain_conversation() -> None:
    assert_history_valid([Message.user("hi"), Message.assistant("hello")])


def test_helper_rejects_missing_tool_message() -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")

    with pytest.raises(AssertionError, match="no results"):
        assert_history_valid([Message.user("hi"), Message.assistant("", [r1])])


def test_helper_rejects_non_tool_message_after_requests() -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")
    history = [Message.user("hi"), Message.assistant("", [r1]), Message.user("again")]

    with pytest.raises(AssertionError, match="expected a tool message"):
        assert_history_valid(history)


def test_helper_rejects_wrong_result_id() -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")
    history = [
        Message.user("hi"),
        Message.assistant("", [r1]),
        Message.tool([ToolResult("other", "a")]),
    ]

    with pytest.raises(AssertionError, match=r"\['other'\] != \['r1'\]"):
        assert_history_valid(history)


def test_helper_rejects_swapped_result_order() -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")
    r2 = tool_request("echo", {"text": "b"}, id="r2")
    history = [
        Message.user("hi"),
        Message.assistant("", [r1, r2]),
        Message.tool([ToolResult("r2", "b"), ToolResult("r1", "a")]),
    ]

    with pytest.raises(AssertionError, match=r"\['r2', 'r1'\] != \['r1', 'r2'\]"):
        assert_history_valid(history)


def test_helper_rejects_result_count_mismatch() -> None:
    r1 = tool_request("echo", {"text": "a"}, id="r1")
    r2 = tool_request("echo", {"text": "b"}, id="r2")
    history = [
        Message.user("hi"),
        Message.assistant("", [r1, r2]),
        Message.tool([ToolResult("r1", "a")]),
    ]

    with pytest.raises(AssertionError, match=r"\['r1'\] != \['r1', 'r2'\]"):
        assert_history_valid(history)


def test_helper_rejects_orphan_tool_message() -> None:
    with pytest.raises(AssertionError, match="without a preceding"):
        assert_history_valid([Message.user("hi"), Message.tool([ToolResult("r1", "a")])])
