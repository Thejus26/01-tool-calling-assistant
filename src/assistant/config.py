"""Load assistant settings from the environment (and `.env`) into one immutable object."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from dotenv import load_dotenv

from assistant.errors import ConfigError

DEFAULT_MAX_ITERATIONS = 10
DEFAULT_LLM_TIMEOUT_S = 30.0
DEFAULT_TOOL_TIMEOUT_S = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY_S = 1.0
DEFAULT_MAX_TOOL_OUTPUT_CHARS = 4000


@dataclass(frozen=True)
class Settings:
    """Immutable assistant settings. The API keys are never shown in `repr`."""

    model_name: str
    api_key: str | None = field(default=None, repr=False)
    max_iterations: int = DEFAULT_MAX_ITERATIONS
    llm_timeout_s: float = DEFAULT_LLM_TIMEOUT_S
    tool_timeout_s: float = DEFAULT_TOOL_TIMEOUT_S
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_base_delay_s: float = DEFAULT_RETRY_BASE_DELAY_S
    max_tool_output_chars: int = DEFAULT_MAX_TOOL_OUTPUT_CHARS
    search_api_key: str | None = field(default=None, repr=False)  # optional: enables web_search


def _required(env: Mapping[str, str], name: str) -> str:
    """Return the stripped value of a required variable, or raise `ConfigError`."""
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set. Add it to .env (see .env.example).")
    return value


def _parse_int(env: Mapping[str, str], name: str, default: int, *, minimum: int) -> int:
    """Parse an optional integer variable; unset or blank returns the default."""
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer, got {raw!r}.") from None
    if value < minimum:
        raise ConfigError(f"{name} must be at least {minimum}.")
    return value


def _parse_positive_float(env: Mapping[str, str], name: str, default: float) -> float:
    """Parse an optional finite float greater than 0; unset or blank returns the default."""
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from None
    if not math.isfinite(value):
        raise ConfigError(f"{name} must be a finite number, got {raw!r}.")
    if value <= 0:
        raise ConfigError(f"{name} must be greater than 0.")
    return value


def load_settings(
    env: Mapping[str, str] | None = None,
    *,
    require_api_key: bool = True,
) -> Settings:
    """Build `Settings` from `env`, or from `.env` plus the real environment when `env` is None.

    Raises `ConfigError` for a missing required value or an invalid number. Messages never
    contain the API key.
    """
    if env is None:
        load_dotenv(override=False)  # real environment variables win over .env
        env = os.environ

    model_name = _required(env, "MODEL_NAME")
    if require_api_key:
        api_key: str | None = _required(env, "LLM_API_KEY")
    else:
        api_key = env.get("LLM_API_KEY", "").strip() or None

    search_api_key = env.get("SEARCH_API_KEY", "").strip() or None

    return Settings(
        model_name=model_name,
        api_key=api_key,
        search_api_key=search_api_key,
        max_iterations=_parse_int(env, "MAX_ITERATIONS", DEFAULT_MAX_ITERATIONS, minimum=1),
        llm_timeout_s=_parse_positive_float(env, "LLM_TIMEOUT_S", DEFAULT_LLM_TIMEOUT_S),
        tool_timeout_s=_parse_positive_float(env, "TOOL_TIMEOUT_S", DEFAULT_TOOL_TIMEOUT_S),
        max_retries=_parse_int(env, "MAX_RETRIES", DEFAULT_MAX_RETRIES, minimum=0),
        retry_base_delay_s=_parse_positive_float(
            env, "RETRY_BASE_DELAY_S", DEFAULT_RETRY_BASE_DELAY_S
        ),
        max_tool_output_chars=_parse_int(
            env, "MAX_TOOL_OUTPUT_CHARS", DEFAULT_MAX_TOOL_OUTPUT_CHARS, minimum=100
        ),
    )
