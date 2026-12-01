"""The agent: keeps the conversation history and runs the send -> tool -> feed back loop."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.llm import LLMClient
from assistant.models import Message, ToolRequest, ToolResult
from assistant.tools.registry import ToolRegistry

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)


class Agent:
    """A conversation with an LLM that can call tools from a registry."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        """Create an agent that talks to `llm`, runs tools from `registry`, and uses the prompt."""
        self._llm = llm
        self._registry = registry
        self._system_prompt = system_prompt
        self._messages: list[Message] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """A read-only snapshot of the conversation so far."""
        return tuple(self._messages)

    def run(self, user_input: str) -> str:
        """Answer `user_input`, running any tools the model requests, and return the final text."""
        if not user_input.strip():
            raise ValueError("user_input must not be empty or whitespace-only")
        self._messages.append(Message.user(user_input))
        # No iteration cap yet: task 4.3 adds MAX_ITERATIONS.
        while True:
            response = self._llm.send(
                self._messages, self._registry.schemas(), system=self._system_prompt
            )
            if not response.has_tool_requests:
                self._messages.append(Message.assistant(response.text))
                return response.text
            # Dispatch first, then append the pair together: if a tool raises, the history never
            # holds an assistant turn with tool requests and no results. Order is unchanged.
            tool_message = self._dispatch(response.tool_requests)
            self._messages.append(Message.assistant(response.text, response.tool_requests))
            self._messages.append(tool_message)

    def reset(self) -> None:
        """Clear the conversation history."""
        self._messages.clear()

    def _dispatch(self, requests: Sequence[ToolRequest]) -> Message:
        """Run each request in order and return one tool message with one result per request."""
        results = [
            ToolResult(request.id, self._registry.execute(request.name, request.arguments))
            for request in requests
        ]
        return Message.tool(results)
