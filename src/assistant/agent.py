"""The agent: keeps the conversation history and runs the send -> tool -> feed back loop."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.config import DEFAULT_MAX_ITERATIONS
from assistant.errors import LLMError, MaxIterationsError, ToolError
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
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
    ) -> None:
        """Create an agent that talks to `llm`, runs tools from `registry`, and uses the prompt.

        `max_iterations` caps the model calls made by one `run`; it must be at least 1.
        """
        if max_iterations < 1:
            raise ValueError(f"max_iterations must be at least 1, got {max_iterations}")
        self._llm = llm
        self._registry = registry
        self._system_prompt = system_prompt
        self.max_iterations = max_iterations
        self._messages: list[Message] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """A read-only snapshot of the conversation so far."""
        return tuple(self._messages)

    def run(self, user_input: str) -> str:
        """Answer `user_input`, running any tools the model requests, and return the final text.

        If anything raises, the history is rolled back to what it was before this call.
        """
        if not user_input.strip():
            raise ValueError("user_input must not be empty or whitespace-only")
        start = len(self._messages)
        self._messages.append(Message.user(user_input))
        try:
            return self._loop()
        except BaseException:
            del self._messages[start:]
            raise

    def reset(self) -> None:
        """Clear the conversation history."""
        self._messages.clear()

    def _loop(self) -> str:
        """Call the model until it answers without tool requests, within the iteration cap."""
        for iteration in range(1, self.max_iterations + 1):
            # Send a snapshot, so a client that keeps the sequence never sees later appends
            # or a rollback.
            response = self._llm.send(
                self.history, self._registry.schemas(), system=self._system_prompt
            )
            if not response.has_tool_requests:
                if not response.text.strip():
                    raise LLMError("The model returned an empty response.")
                self._messages.append(Message.assistant(response.text))
                return response.text
            if iteration == self.max_iterations:
                break
            # Dispatch first, then append the pair together, so the history never holds an
            # assistant turn with tool requests and no results.
            tool_message = self._dispatch(response.tool_requests)
            self._messages.append(Message.assistant(response.text, response.tool_requests))
            self._messages.append(tool_message)
        raise MaxIterationsError(self.max_iterations)

    def _dispatch(self, requests: Sequence[ToolRequest]) -> Message:
        """Run each request in order and return one tool message with one result per request.

        A `ToolError` becomes an error result the model can read; other exceptions propagate.
        """
        results: list[ToolResult] = []
        for request in requests:
            try:
                content = self._registry.execute(request.name, request.arguments)
            except ToolError as exc:
                results.append(ToolResult(request.id, f"Error: {exc}", is_error=True))
            else:
                results.append(ToolResult(request.id, content))
        return Message.tool(results)
