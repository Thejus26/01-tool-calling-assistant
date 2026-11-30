"""Scripted fake LLM client and builders for offline, deterministic tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema


@dataclass(frozen=True)
class FakeCall:
    """A snapshot of one `FakeLLM.send` invocation."""

    messages: tuple[Message, ...]
    tools: tuple[ToolSchema, ...]
    system: str | None


class FakeLLM:
    """Replays scripted responses (or raises scripted exceptions) in order."""

    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None:
        self._script: list[LLMResponse | Exception] = list(script)
        self.calls: list[FakeCall] = []

    @property
    def remaining(self) -> int:
        """Number of scripted items not yet consumed."""
        return len(self._script)

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        *,
        system: str | None = None,
    ) -> LLMResponse:
        """Record the call, then return or raise the next scripted item."""
        self.calls.append(FakeCall(tuple(messages), tuple(tools), system))
        if not self._script:
            raise AssertionError("FakeLLM script exhausted")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


FakeLLMFactory = Callable[[Sequence[LLMResponse | Exception]], FakeLLM]


def text_response(text: str) -> LLMResponse:
    """A final-answer response with no tool requests."""
    return LLMResponse(text=text)


def tool_response(*requests: ToolRequest, text: str = "") -> LLMResponse:
    """A response asking for one or more tool calls."""
    return LLMResponse(text=text, tool_requests=tuple(requests))


def tool_request(name: str, arguments: dict[str, Any], id: str = "call_1") -> ToolRequest:
    """Build a ToolRequest with a default ID."""
    return ToolRequest(id=id, name=name, arguments=arguments)
