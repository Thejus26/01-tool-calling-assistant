"""The agent: keeps the conversation history and asks the LLM for the next reply."""

from __future__ import annotations

from assistant.llm import LLMClient
from assistant.models import Message

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)


class Agent:
    """A conversation with an LLM. Tool dispatch is added in task 4.2."""

    def __init__(self, llm: LLMClient, *, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None:
        """Create an agent that talks to `llm` using `system_prompt`."""
        self._llm = llm
        self._system_prompt = system_prompt
        self._messages: list[Message] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """A read-only snapshot of the conversation so far."""
        return tuple(self._messages)

    def run(self, user_input: str) -> str:
        """Send `user_input` to the model and return its text reply."""
        if not user_input.strip():
            raise ValueError("user_input must not be empty or whitespace-only")
        self._messages.append(Message.user(user_input))
        response = self._llm.send(self._messages, tools=[], system=self._system_prompt)
        if response.has_tool_requests:
            raise NotImplementedError("Tool dispatch is added in 4.2")
        self._messages.append(Message.assistant(response.text))
        return response.text

    def reset(self) -> None:
        """Clear the conversation history."""
        self._messages.clear()
