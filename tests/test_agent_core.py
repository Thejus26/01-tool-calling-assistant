"""Tests for the core Agent: history, system prompt and the direct-answer path."""

from __future__ import annotations

import pytest

from assistant.agent import DEFAULT_SYSTEM_PROMPT, Agent
from assistant.models import Message, ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLMFactory, text_response


def _registry_with_echo() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSchema(
            name="echo",
            description="Return the text unchanged.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        ),
        lambda text: text,
    )
    return registry


def test_direct_answer_returns_scripted_text(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("hello there")])
    agent = Agent(fake, ToolRegistry())

    assert agent.run("hi") == "hello there"
    assert len(fake.calls) == 1


def test_history_holds_user_then_assistant(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("hello there")]), ToolRegistry())

    agent.run("hi")

    assert agent.history == (Message.user("hi"), Message.assistant("hello there"))


def test_second_run_sends_full_earlier_history(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("one"), text_response("two")])
    agent = Agent(fake, ToolRegistry())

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

    Agent(fake, ToolRegistry()).run("hi")

    assert fake.calls[0].system == DEFAULT_SYSTEM_PROMPT


def test_custom_system_prompt_overrides_default(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])

    Agent(fake, ToolRegistry(), system_prompt="Be terse.").run("hi")

    assert fake.calls[0].system == "Be terse."


def test_registry_schemas_are_sent(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])
    registry = _registry_with_echo()

    Agent(fake, registry).run("hi")

    assert fake.calls[0].tools == tuple(registry.schemas())
    assert [schema.name for schema in fake.calls[0].tools] == ["echo"]


def test_empty_registry_sends_no_tools(make_fake_llm: FakeLLMFactory) -> None:
    fake = make_fake_llm([text_response("ok")])

    Agent(fake, ToolRegistry()).run("hi")

    assert fake.calls[0].tools == ()


def test_reset_empties_history(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("ok")]), ToolRegistry())
    agent.run("hi")

    agent.reset()

    assert agent.history == ()


def test_history_is_an_immutable_snapshot(make_fake_llm: FakeLLMFactory) -> None:
    agent = Agent(make_fake_llm([text_response("ok")]), ToolRegistry())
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
    agent = Agent(fake, ToolRegistry())

    with pytest.raises(ValueError):
        agent.run(bad_input)

    assert agent.history == ()
    assert fake.calls == []
