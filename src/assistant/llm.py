"""The LLM client interface the agent loop depends on (real client arrives in task 5.1)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from assistant.models import LLMResponse, Message, ToolSchema


class LLMClient(Protocol):
    """Anything that can turn a message history plus tool schemas into a response."""

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        *,
        system: str | None = None,
    ) -> LLMResponse:
        """Send the history to the model and return its reply."""
        ...
