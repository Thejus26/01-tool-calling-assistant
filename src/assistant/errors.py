"""Exception hierarchy for the assistant, rooted at `AssistantError`."""


class AssistantError(Exception):
    """Base class for all assistant errors."""


class ToolError(AssistantError):
    """A tool request failed; the message is written for the model to read."""

    def __init__(self, message: str, *, tool_name: str | None = None) -> None:
        """Create the error; `tool_name` is the tool involved, when known."""
        super().__init__(message)
        self.tool_name = tool_name


class UnknownToolError(ToolError):
    """The model asked for a tool that is not registered."""


class InvalidArgumentsError(ToolError):
    """The tool arguments did not match the tool's JSON schema."""


class ToolExecutionError(ToolError):
    """The tool ran but raised or otherwise failed."""


class LLMError(AssistantError):
    """The LLM call failed; `retryable` marks transient failures."""

    retryable: bool = False


class APIError(LLMError):
    """The LLM provider returned an error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        """Create the error with the HTTP status (when there was one) and a retry flag."""
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class LLMTimeoutError(LLMError):
    """The LLM call timed out (always retryable)."""

    retryable = True


class MaxIterationsError(AssistantError):
    """The agent loop hit its iteration limit without a final answer."""

    def __init__(self, max_iterations: int) -> None:
        """Create the error for a loop that was capped at `max_iterations` model calls."""
        super().__init__(f"Stopped after {max_iterations} model calls without a final answer.")
        self.max_iterations = max_iterations


class ConfigError(AssistantError):
    """Configuration is missing or invalid."""
