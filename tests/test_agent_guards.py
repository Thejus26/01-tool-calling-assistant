"""Tests for the Agent loop guards: tool errors, iteration cap, empty replies, rollback."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from assistant.agent import Agent
from assistant.config import DEFAULT_MAX_ITERATIONS
from assistant.errors import APIError, LLMError, MaxIterationsError, ToolExecutionError
from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import (
    FakeLLMFactory,
    assert_history_valid,
    text_response,
    tool_request,
    tool_response,
)

CALC_SCHEMA = ToolSchema(
    name="calculator",
    description="Evaluate an arithmetic expression.",
    parameters={
        "type": "object",
        "properties": {"expression": {"type": "string"}},
        "required": ["expression"],
        "additionalProperties": False,
    },
)


class Tools:
    """A registry with a calculator whose behavior is scripted per call, plus a call log."""

    def __init__(self, *, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self._fail_on = fail_on
        self.registry = ToolRegistry()
        self.registry.register(CALC_SCHEMA, self._calculate)

    def _calculate(self, expression: str) -> str:
        self.calls.append(expression)
        if expression == self._fail_on:
            raise ToolExecutionError(f"cannot evaluate {expression}")
        return f"result:{expression}"


def _calc(expression: Any, id: str = "call_1") -> LLMResponse:
    return tool_response(tool_request("calculator", {"expression": expression}, id=id))


# --- tool errors become results -------------------------------------------------------------


def test_tool_execution_error_becomes_error_result_and_loop_continues(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools(fail_on="1/0")
    fake = make_fake_llm([_calc("1/0"), text_response("It cannot be done.")])
    agent = Agent(fake, tools.registry)

    assert agent.run("divide") == "It cannot be done."

    result = agent.history[2].tool_results[0]
    assert result.is_error
    assert result.content.startswith("Error:")
    assert "cannot evaluate 1/0" in result.content
    assert_history_valid(agent.history)


def test_unknown_tool_result_names_available_tools(make_fake_llm: FakeLLMFactory) -> None:
    tools = Tools()
    fake = make_fake_llm(
        [tool_response(tool_request("teleport", {}, id="r1")), text_response("sorry")]
    )
    agent = Agent(fake, tools.registry)

    assert agent.run("go") == "sorry"

    result = agent.history[2].tool_results[0]
    assert result.is_error
    assert "teleport" in result.content
    assert "calculator" in result.content
    assert_history_valid(agent.history)


def test_invalid_arguments_return_error_and_never_call_the_tool(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc(5), text_response("bad args")])
    agent = Agent(fake, tools.registry)

    assert agent.run("calc") == "bad args"

    assert tools.calls == []
    assert agent.history[2].tool_results[0].is_error
    assert_history_valid(agent.history)


def test_unparseable_arguments_return_error_and_the_loop_continues(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    broken = ToolRequest("r1", "calculator", {}, arguments_error="the arguments are not valid JSON")
    fake = make_fake_llm([tool_response(broken), text_response("recovered")])
    agent = Agent(fake, tools.registry)

    assert agent.run("calc") == "recovered"

    assert tools.calls == []
    result = agent.history[2].tool_results[0]
    assert result.is_error
    assert "not valid JSON" in result.content
    assert_history_valid(agent.history)


def test_unparseable_arguments_do_not_stop_earlier_or_later_requests(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    broken = ToolRequest("r2", "calculator", {}, arguments_error="the arguments are not valid JSON")
    fake = make_fake_llm(
        [
            tool_response(
                tool_request("calculator", {"expression": "1+1"}, id="r1"),
                broken,
                tool_request("calculator", {"expression": "2+2"}, id="r3"),
            ),
            text_response("done"),
        ]
    )
    agent = Agent(fake, tools.registry)

    assert agent.run("calc") == "done"

    assert tools.calls == ["1+1", "2+2"]
    assert [r.is_error for r in agent.history[2].tool_results] == [False, True, False]
    assert_history_valid(agent.history)


def test_unparseable_arguments_with_a_hostile_tool_name_stay_single_line(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    broken = ToolRequest("r1", "bad\nname", {}, arguments_error="the arguments are not valid JSON")
    fake = make_fake_llm([tool_response(broken), text_response("ok")])
    agent = Agent(fake, tools.registry)

    assert agent.run("go") == "ok"

    content = agent.history[2].tool_results[0].content
    assert "\n" not in content


def test_failing_request_does_not_stop_the_others_in_the_same_turn(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools(fail_on="bad")
    fake = make_fake_llm(
        [
            tool_response(
                tool_request("calculator", {"expression": "bad"}, id="r1"),
                tool_request("calculator", {"expression": "good"}, id="r2"),
            ),
            text_response("done"),
        ]
    )
    agent = Agent(fake, tools.registry)

    assert agent.run("two") == "done"

    results = agent.history[2].tool_results
    assert [r.tool_request_id for r in results] == ["r1", "r2"]
    assert [r.is_error for r in results] == [True, False]
    assert results[1].content == "result:good"
    assert tools.calls == ["bad", "good"]
    assert_history_valid(agent.history)


# --- iteration cap --------------------------------------------------------------------------


def test_endless_tool_requests_raise_after_exactly_max_iterations(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc("1", id=f"c{i}") for i in range(10)])
    agent = Agent(fake, tools.registry, max_iterations=3)
    before = agent.history

    with pytest.raises(MaxIterationsError) as excinfo:
        agent.run("loop forever")

    assert excinfo.value.max_iterations == 3
    assert agent.max_iterations == 3
    assert len(fake.calls) == 3
    assert len(tools.calls) == 2
    assert agent.history == before


def test_max_iterations_one_allows_a_direct_answer(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("hi")]), Tools().registry, max_iterations=1)

    assert agent.run("hello") == "hi"
    assert_history_valid(agent.history)


def test_max_iterations_one_with_a_tool_request_raises(make_fake_llm: FakeLLMFactory) -> None:
    tools = Tools()
    agent = Agent(make_fake_llm([_calc("1")]), tools.registry, max_iterations=1)

    with pytest.raises(MaxIterationsError):
        agent.run("calc")

    assert tools.calls == []
    assert agent.history == ()


def test_answer_on_the_last_allowed_iteration_succeeds(make_fake_llm: FakeLLMFactory) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc("1", id="a"), _calc("2", id="b"), text_response("fin")])
    agent = Agent(fake, tools.registry, max_iterations=3)

    assert agent.run("go") == "fin"
    assert tools.calls == ["1", "2"]
    assert_history_valid(agent.history)


def test_iteration_budget_is_per_run_not_per_conversation(make_fake_llm: FakeLLMFactory) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc("1"), text_response("one"), _calc("2"), text_response("two")])
    agent = Agent(fake, tools.registry, max_iterations=2)

    assert agent.run("first") == "one"
    assert agent.run("second") == "two"
    assert_history_valid(agent.history)


@pytest.mark.parametrize("bad", [0, -1])
def test_non_positive_max_iterations_raises_value_error(
    make_fake_llm: FakeLLMFactory, bad: int
) -> None:
    with pytest.raises(ValueError, match="max_iterations"):
        Agent(make_fake_llm([]), Tools().registry, max_iterations=bad)


def test_default_max_iterations_comes_from_config(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([]), Tools().registry)

    assert agent.max_iterations == DEFAULT_MAX_ITERATIONS


# --- empty reply and rollback ---------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_empty_model_reply_raises_and_rolls_back(make_fake_llm: FakeLLMFactory, text: str) -> None:
    agent = Agent(make_fake_llm([LLMResponse(text=text)]), Tools().registry)

    with pytest.raises(LLMError, match="empty response"):
        agent.run("hello")

    assert agent.history == ()


def test_empty_reply_after_a_tool_turn_rolls_back_the_whole_run(
    make_fake_llm: FakeLLMFactory,
) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc("1"), LLMResponse(text="  ")])
    agent = Agent(fake, tools.registry)

    with pytest.raises(LLMError, match="empty response"):
        agent.run("go")

    assert tools.calls == ["1"]
    assert agent.history == ()


def test_llm_receives_a_snapshot_not_the_live_history(make_fake_llm: FakeLLMFactory) -> None:
    class KeepsReference:
        def __init__(self) -> None:
            self.received: Sequence[Message] = ()

        def send(
            self,
            messages: Sequence[Message],
            tools: Sequence[ToolSchema],
            *,
            system: str | None = None,
        ) -> LLMResponse:
            self.received = messages
            return text_response("ok")

    llm = KeepsReference()
    agent = Agent(llm, Tools().registry)

    agent.run("hello")

    # The assistant reply was appended after send(); a live list would now hold two messages.
    assert llm.received == (Message.user("hello"),)


def test_api_error_propagates_rolls_back_and_agent_stays_usable(
    make_fake_llm: FakeLLMFactory,
) -> None:
    fake = make_fake_llm([APIError("boom"), text_response("ok")])
    agent = Agent(fake, Tools().registry)

    with pytest.raises(APIError, match="boom"):
        agent.run("first")
    assert agent.history == ()

    assert agent.run("second") == "ok"
    assert agent.history == (Message.user("second"), Message.assistant("ok"))
    assert_history_valid(agent.history)


def test_failed_run_keeps_earlier_conversation(make_fake_llm: FakeLLMFactory) -> None:
    tools = Tools()
    fake = make_fake_llm([_calc("1"), text_response("one"), _calc("2", id="x"), APIError("down")])
    agent = Agent(fake, tools.registry)
    assert agent.run("first") == "one"
    before = agent.history
    assert len(before) == 4

    with pytest.raises(APIError):
        agent.run("second")

    assert agent.history == before
    assert_history_valid(agent.history)


def test_non_tool_error_from_dispatch_propagates_with_rollback(
    make_fake_llm: FakeLLMFactory,
) -> None:
    class BrokenRegistry(ToolRegistry):
        def execute(self, name: str, arguments: dict[str, Any]) -> str:
            raise RuntimeError("registry bug")

    registry = BrokenRegistry()
    registry.register(CALC_SCHEMA, lambda expression: expression)
    agent = Agent(make_fake_llm([_calc("1")]), registry)

    with pytest.raises(RuntimeError, match="registry bug"):
        agent.run("go")

    assert agent.history == ()
