"""Tests for the core Agent: history, system prompt and the direct-answer path."""

from __future__ import annotations

import pytest

from assistant.agent import DEFAULT_SYSTEM_PROMPT, Agent
from assistant.models import Message
from tests.fakes import FakeLLMFactory, text_response, tool_request, tool_response


def test_direct_answer_returns_scripted_text(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("hello there")])
    agent = Agent(fake)

    assert agent.run("hi") == "hello there"
    assert len(fake.calls) == 1


def test_history_holds_user_then_assistant(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("hello there")]))

    agent.run("hi")

    assert agent.history == (Message.user("hi"), Message.assistant("hello there"))


def test_second_run_sends_full_earlier_history(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("one"), text_response("two")])
    agent = Agent(fake)

    agent.run("first")
    agent.run("second")

    assert fake.calls[1].messages == (
        Message.user("first"),
        Message.assistant("one"),
        Message.user("second"),
    )
    assert agent.history[-1] == Message.assistant("two")


def test_default_system_prompt_is_sent(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])

    Agent(fake).run("hi")

    assert fake.calls[0].system == DEFAULT_SYSTEM_PROMPT


def test_custom_system_prompt_overrides_default(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])

    Agent(fake, system_prompt="Be terse.").run("hi")

    assert fake.calls[0].system == "Be terse."


def test_no_tools_are_sent_yet(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])

    Agent(fake).run("hi")

    assert fake.calls[0].tools == ()


def test_reset_empties_history(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("ok")]))
    agent.run("hi")

    agent.reset()

    assert agent.history == ()


def test_history_is_an_immutable_snapshot(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("ok")]))
    agent.run("hi")

    snapshot = agent.history
    assert isinstance(snapshot, tuple)
    mutable_copy = list(snapshot)
    mutable_copy.clear()

    assert len(agent.history) == 2


@pytest.mark.parametrize("bad_input", ["", "   ", "\n\t "])
def test_empty_input_raises_and_leaves_history_unchanged(
    make_fake_llm: FakeLLMFactory, bad_input: str
) -> None:
    fake = make_fake_llm([text_response("never used")])
    agent = Agent(fake)

    with pytest.raises(ValueError):
        agent.run(bad_input)

    assert agent.history == ()
    assert fake.calls == []


def test_tool_request_raises_not_implemented(make_fake_llm: FakeLLMFactory) -> None:
    # Placeholder test: deleted in task 4.2 when tool dispatch lands.
    fake = make_fake_llm([tool_response(tool_request("calculator", {"expression": "1+1"}))])
    agent = Agent(fake)

    with pytest.raises(NotImplementedError):
        agent.run("what is 1+1?")
