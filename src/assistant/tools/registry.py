"""Tool registry: holds tool schemas and functions and runs them safely.

The registry is the single dispatch boundary for the agent loop. It validates the
model's arguments against the tool's JSON Schema and converts every failure into a
`ToolError`, so callers only ever deal with `ToolError` subclasses.
"""

import copy
import logging
import re
import time
from collections.abc import Callable
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

from assistant.errors import (
    InvalidArgumentsError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.models import ToolSchema

logger = logging.getLogger(__name__)

ToolFunction = Callable[..., str]
"""A tool implementation, called with the validated arguments as keyword arguments."""

_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_MAX_REPORTED_ERRORS = 3
_MAX_MESSAGE_CHARS = 200


def _clip(text: str) -> str:
    """Collapse whitespace to one line and cap the length (for untrusted text)."""
    text = " ".join(text.split())
    if len(text) > _MAX_MESSAGE_CHARS:
        return f"{text[:_MAX_MESSAGE_CHARS]}..."
    return text


def _describe_error(error: ValidationError) -> str:
    """Return a short single-line description of one schema validation error."""
    message = _clip(error.message)
    if error.absolute_path:
        location = _clip(".".join(str(part) for part in error.absolute_path))
        return f"argument '{location}': {message}"
    return message


class ToolRegistry:
    """Registry of tools: JSON schemas for the model plus the functions that run them."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSchema, Draft202012Validator, ToolFunction]] = {}

    def register(self, schema: ToolSchema, func: ToolFunction) -> None:
        """Add a tool; raise `ValueError` for a bad name, duplicate or invalid schema."""
        if not _NAME_PATTERN.fullmatch(schema.name):
            raise ValueError(
                f"Invalid tool name {schema.name!r}: use 1-64 letters, digits, '_' or '-'."
            )
        if schema.name in self._tools:
            raise ValueError(f"Tool {schema.name!r} is already registered.")
        if schema.parameters.get("type") != "object":
            raise ValueError(f"Tool {schema.name!r}: parameters must be a JSON Schema object.")
        try:
            Draft202012Validator.check_schema(schema.parameters)
        except SchemaError as exc:
            raise ValueError(f"Tool {schema.name!r}: invalid JSON Schema: {exc.message}") from exc
        # Keep a private copy so later edits to the caller's dict cannot change what we validate.
        parameters = copy.deepcopy(schema.parameters)
        stored = ToolSchema(name=schema.name, description=schema.description, parameters=parameters)
        self._tools[schema.name] = (stored, Draft202012Validator(parameters), func)

    def schemas(self) -> list[ToolSchema]:
        """Return copies of all tool schemas in registration order."""
        return [
            ToolSchema(s.name, s.description, copy.deepcopy(s.parameters))
            for s, _, _ in self._tools.values()
        ]

    def names(self) -> list[str]:
        """Return all tool names in registration order."""
        return list(self._tools)

    def __contains__(self, name: object) -> bool:
        """Return whether a tool with this name is registered."""
        return name in self._tools

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        """Validate `arguments` and run the named tool; raise only `ToolError` subclasses."""
        # The name comes from the model, so it may be a non-string, huge or multi-line.
        entry = self._tools.get(name) if isinstance(name, str) else None
        if entry is None:
            shown = _clip(name if isinstance(name, str) else repr(name))
            available = ", ".join(self._tools) or "none"
            raise UnknownToolError(
                f"Unknown tool '{shown}'. Available tools: {available}.", tool_name=shown
            )
        _, validator, func = entry

        if not isinstance(arguments, dict):
            raise InvalidArgumentsError(
                f"Invalid arguments for '{name}': expected a JSON object.", tool_name=name
            )
        try:
            errors = sorted(validator.iter_errors(arguments), key=lambda e: list(e.absolute_path))
        except Exception as exc:
            # A schema bug (e.g. an unresolvable $ref) is not the model's fault.
            raise ToolExecutionError(
                f"Tool '{name}' has an unusable schema: {type(exc).__name__}.", tool_name=name
            ) from exc
        if errors:
            details = "; ".join(_describe_error(e) for e in errors[:_MAX_REPORTED_ERRORS])
            raise InvalidArgumentsError(
                f"Invalid arguments for '{name}': {details}.", tool_name=name
            )

        start = time.perf_counter()
        try:
            result = func(**arguments)
        except ToolError as exc:
            if exc.tool_name is None:
                exc.tool_name = name
            raise
        except Exception as exc:
            raise ToolExecutionError(
                f"Tool '{name}' failed: {type(exc).__name__}: {_clip(str(exc))}", tool_name=name
            ) from exc
        finally:
            logger.info("tool=%s latency_ms=%.1f", name, (time.perf_counter() - start) * 1000)

        if not isinstance(result, str):
            raise ToolExecutionError(f"Tool '{name}' returned a non-text result.", tool_name=name)
        return result
