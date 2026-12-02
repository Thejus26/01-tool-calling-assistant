"""Tool package with default registry builder."""

from __future__ import annotations

import httpx

from assistant.config import Settings
from assistant.tools import calculator, weather
from assistant.tools.registry import ToolRegistry


def build_default_registry(settings: Settings, http: httpx.Client) -> ToolRegistry:
    """Build a ToolRegistry with the default calculator and weather tools."""
    registry = ToolRegistry()
    registry.register(calculator.SCHEMA, calculator.calculate)
    registry.register(
        weather.SCHEMA,
        weather.make_get_weather(http, timeout_s=settings.tool_timeout_s),
    )
    return registry


__all__ = ["build_default_registry"]
