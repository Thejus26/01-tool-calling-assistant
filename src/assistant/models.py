"""Provider-neutral data types shared by the agent loop, tools and LLM clients."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolSchema:
    """A tool as advertised to the model: name, description and JSON Schema parameters."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolRequest:
    """A tool call requested by the model.

    `arguments_error` is set when the model's arguments could not be parsed into a JSON object.
    `arguments` is then empty, and the agent returns the error to the model instead of running
    the tool.
    """

    id: str
    name: str
    arguments: dict[str, Any]
    arguments_error: str | None = None


@dataclass(frozen=True)
class ToolResult:
    """The outcome of running one ToolRequest, matched by `tool_request_id`."""

    tool_request_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Message:
    """One entry in the conversation history.

    One assistant turn with N tool requests is followed by a single `tool` message
    carrying N results in the same order.
    """

    role: Role
    content: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()

    def __post_init__(self) -> None:
        """Coerce sequences to tuples, then reject field combinations invalid for the role."""
        object.__setattr__(self, "tool_requests", tuple(self.tool_requests))
        object.__setattr__(self, "tool_results", tuple(self.tool_results))
        if self.role == "user":
            if not self.content:
                raise ValueError("user message requires non-empty content")
            if self.tool_requests or self.tool_results:
                raise ValueError("user message cannot carry tool requests or results")
        elif self.role == "assistant":
            # An empty assistant message (no text, no tool requests) is allowed on purpose:
            # the loop (task 4.3) decides how to handle an empty model response.
            if self.tool_results:
                raise ValueError("assistant message cannot carry tool results")
        elif self.role == "tool":
            if not self.tool_results:
                raise ValueError("tool message requires at least one tool result")
            if self.content or self.tool_requests:
                raise ValueError("tool message cannot carry content or tool requests")
        else:
            raise ValueError(f"unknown role: {self.role!r}")

    @classmethod
    def user(cls, text: str) -> Message:
        """Build a user message."""
        return cls(role="user", content=text)

    @classmethod
    def assistant(cls, text: str = "", tool_requests: Sequence[ToolRequest] = ()) -> Message:
        """Build an assistant message, optionally with tool requests."""
        return cls(role="assistant", content=text, tool_requests=tuple(tool_requests))

    @classmethod
    def tool(cls, results: Sequence[ToolResult]) -> Message:
        """Build a tool message carrying one result per preceding tool request."""
        return cls(role="tool", tool_results=tuple(results))


@dataclass(frozen=True)
class LLMResponse:
    """What an LLM client returns: text and/or tool requests."""

    text: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()

    def __post_init__(self) -> None:
        """Coerce `tool_requests` to a tuple so the frozen object holds no mutable list."""
        object.__setattr__(self, "tool_requests", tuple(self.tool_requests))

    @property
    def has_tool_requests(self) -> bool:
        """True when the model asked for at least one tool call."""
        return bool(self.tool_requests)
