"""Tool package with default registry builder."""

from __future__ import annotations

import httpx

from assistant.config import Settings
from assistant.tools import calculator, weather, web_search
from assistant.tools.registry import ToolRegistry


def build_default_registry(settings: Settings, http: httpx.Client) -> ToolRegistry:
    """Build a ToolRegistry with calculator, weather, and optional web_search tools."""
    registry = ToolRegistry()
    registry.register(calculator.SCHEMA, calculator.calculate)
    registry.register(
        weather.SCHEMA,
        weather.make_get_weather(http, timeout_s=settings.tool_timeout_s),
    )
    if settings.search_api_key:
        registry.register(
            web_search.SCHEMA,
            web_search.make_web_search(
                http,
                api_key=settings.search_api_key,
                timeout_s=settings.tool_timeout_s,
            ),
        )
    return registry


__all__ = ["build_default_registry"]
