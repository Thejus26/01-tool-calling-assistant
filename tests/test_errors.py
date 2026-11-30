"""Tests for the exception hierarchy in `assistant.errors`."""

import pytest

from assistant.errors import (
    APIError,
    AssistantError,
    ConfigError,
    InvalidArgumentsError,
    LLMError,
    LLMTimeoutError,
    MaxIterationsError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)

# One instance of every class, built with the minimum arguments.
ALL_ERRORS: list[AssistantError] = [
    AssistantError("x"),
    ToolError("x"),
    UnknownToolError("x"),
    InvalidArgumentsError("x"),
    ToolExecutionError("x"),
    LLMError("x"),
    APIError("x"),
    LLMTimeoutError("x"),
    MaxIterationsError(5),
    ConfigError("x"),
]


def test_every_class_subclasses_assistant_error() -> None:
    """Every error in the tree is an AssistantError."""
    for error in ALL_ERRORS:
        assert isinstance(error, AssistantError)


@pytest.mark.parametrize("cls", [UnknownToolError, InvalidArgumentsError, ToolExecutionError])
def test_tool_error_subclasses(cls: type[ToolError]) -> None:
    """The three tool failures are ToolErrors."""
    assert issubclass(cls, ToolError)


@pytest.mark.parametrize("cls", [APIError, LLMTimeoutError])
def test_llm_error_subclasses(cls: type[LLMError]) -> None:
    """API and timeout failures are LLMErrors."""
    assert issubclass(cls, LLMError)


@pytest.mark.parametrize(
    "cls",
    [
        AssistantError,
        ToolError,
        UnknownToolError,
        InvalidArgumentsError,
        ToolExecutionError,
        LLMError,
        APIError,
        LLMTimeoutError,
        ConfigError,
    ],
)
def test_str_returns_message(cls: type[AssistantError]) -> None:
    """str(error) is the message it was built with."""
    assert str(cls("something went wrong")) == "something went wrong"


def test_tool_error_tool_name_defaults_to_none() -> None:
    """tool_name is optional and defaults to None."""
    assert ToolError("x").tool_name is None


def test_tool_error_stores_tool_name() -> None:
    """tool_name is stored when given, including on subclasses."""
    assert ToolError("x", tool_name="calculator").tool_name == "calculator"
    assert UnknownToolError("x", tool_name="nope").tool_name == "nope"


def test_api_error_exposes_status_and_retryable() -> None:
    """APIError keeps the status code and retryable flag it was given."""
    error = APIError("x", status_code=429, retryable=True)
    assert error.status_code == 429
    assert error.retryable is True


def test_api_error_defaults() -> None:
    """APIError defaults to no status code and not retryable."""
    error = APIError("x")
    assert error.status_code is None
    assert error.retryable is False


def test_timeout_is_retryable_and_base_llm_error_is_not() -> None:
    """Only transient failures are retryable by default."""
    assert LLMTimeoutError("x").retryable is True
    assert LLMError("x").retryable is False


def test_max_iterations_error() -> None:
    """MaxIterationsError stores the limit and mentions it in the message."""
    error = MaxIterationsError(5)
    assert error.max_iterations == 5
    assert "5" in str(error)
    assert str(error) == "Stopped after 5 model calls without a final answer."


def test_except_assistant_error_catches_every_class() -> None:
    """A single `except AssistantError` catches the whole tree."""
    for error in ALL_ERRORS:
        with pytest.raises(AssistantError):
            raise error


def test_except_tool_error_does_not_catch_llm_error() -> None:
    """ToolError and LLMError are separate branches."""
    with pytest.raises(LLMError):
        try:
            raise LLMError("x")
        except ToolError:  # pragma: no cover - must not be reached
            pytest.fail("ToolError must not catch LLMError")


def test_raise_from_keeps_cause() -> None:
    """Chaining with `from` preserves the original exception."""
    original = ValueError("boom")
    with pytest.raises(ToolExecutionError) as exc_info:
        raise ToolExecutionError("x") from original
    assert exc_info.value.__cause__ is original
