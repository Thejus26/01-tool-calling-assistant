"""Tests for `assistant.config`. All tests pass `env=` so no real `.env` or key is read."""

from dataclasses import FrozenInstanceError, fields
from typing import Any

import pytest

from assistant import config
from assistant.config import (
    DEFAULT_LLM_TIMEOUT_S,
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_MAX_TOOL_OUTPUT_CHARS,
    DEFAULT_RETRY_BASE_DELAY_S,
    DEFAULT_TOOL_TIMEOUT_S,
    Settings,
    load_settings,
)
from assistant.errors import ConfigError

FAKE_KEY = "sk-test-123"


def _env(**overrides: str) -> dict[str, str]:
    """A minimal valid environment with optional overrides."""
    base = {"MODEL_NAME": "test-model", "LLM_API_KEY": FAKE_KEY}
    base.update(overrides)
    return base


def test_minimal_env_returns_defaults() -> None:
    """Only the two required variables set: everything else falls back to defaults."""
    settings = load_settings(_env())
    assert settings == Settings(model_name="test-model", api_key=FAKE_KEY)
    assert settings.max_iterations == DEFAULT_MAX_ITERATIONS == 10
    assert settings.llm_timeout_s == DEFAULT_LLM_TIMEOUT_S == 30.0
    assert settings.tool_timeout_s == DEFAULT_TOOL_TIMEOUT_S == 10.0
    assert settings.max_retries == DEFAULT_MAX_RETRIES == 3
    assert settings.retry_base_delay_s == DEFAULT_RETRY_BASE_DELAY_S == 1.0
    assert settings.max_tool_output_chars == DEFAULT_MAX_TOOL_OUTPUT_CHARS == 4000


def test_all_variables_set_returns_overrides_with_right_types() -> None:
    """Every variable overridden: values are parsed to int and float."""
    settings = load_settings(
        _env(
            MAX_ITERATIONS="5",
            LLM_TIMEOUT_S="12.5",
            TOOL_TIMEOUT_S="3",
            MAX_RETRIES="2",
            RETRY_BASE_DELAY_S="0.5",
            MAX_TOOL_OUTPUT_CHARS="250",
        )
    )
    assert settings.max_tool_output_chars == 250
    assert isinstance(settings.max_tool_output_chars, int)
    assert settings.max_retries == 2
    assert isinstance(settings.max_retries, int)
    assert settings.retry_base_delay_s == 0.5
    assert isinstance(settings.retry_base_delay_s, float)
    assert settings.model_name == "test-model"
    assert settings.api_key == FAKE_KEY
    assert settings.max_iterations == 5
    assert isinstance(settings.max_iterations, int)
    assert settings.llm_timeout_s == 12.5
    assert isinstance(settings.llm_timeout_s, float)
    assert settings.tool_timeout_s == 3.0
    assert isinstance(settings.tool_timeout_s, float)


@pytest.mark.parametrize(
    "env", [{"LLM_API_KEY": FAKE_KEY}, _env(MODEL_NAME=""), _env(MODEL_NAME="  ")]
)
def test_missing_or_empty_model_name_raises(env: dict[str, str]) -> None:
    """MODEL_NAME is required: missing, empty and whitespace-only all fail."""
    with pytest.raises(ConfigError, match=r"MODEL_NAME is not set\. Add it to \.env"):
        load_settings(env)


@pytest.mark.parametrize(
    "env",
    [
        {"MODEL_NAME": "m"},
        {"MODEL_NAME": "m", "LLM_API_KEY": ""},
        {"MODEL_NAME": "m", "LLM_API_KEY": "  "},
    ],
)
def test_missing_key_raises_when_required(env: dict[str, str]) -> None:
    """LLM_API_KEY is required by default."""
    with pytest.raises(ConfigError, match=r"LLM_API_KEY is not set\. Add it to \.env"):
        load_settings(env)


def test_missing_key_allowed_when_not_required() -> None:
    """A local model needs no key: require_api_key=False returns api_key=None."""
    missing = load_settings({"MODEL_NAME": "m"}, require_api_key=False)
    blank = load_settings({"MODEL_NAME": "m", "LLM_API_KEY": " "}, require_api_key=False)
    assert missing.api_key is None
    assert blank.api_key is None


def test_key_is_used_when_not_required_but_present() -> None:
    """require_api_key=False still keeps a key that is provided."""
    assert load_settings(_env(), require_api_key=False).api_key == FAKE_KEY


def test_values_are_stripped() -> None:
    """Surrounding whitespace is ignored on strings and numbers."""
    settings = load_settings(
        {"MODEL_NAME": "  m  ", "LLM_API_KEY": f" {FAKE_KEY} ", "MAX_ITERATIONS": " 7 "}
    )
    assert settings.model_name == "m"
    assert settings.api_key == FAKE_KEY
    assert settings.max_iterations == 7


def test_blank_optional_numbers_use_defaults() -> None:
    """`MAX_ITERATIONS=` (blank, as in a half-edited .env) falls back to the default."""
    settings = load_settings(
        _env(
            MAX_ITERATIONS="",
            LLM_TIMEOUT_S=" ",
            TOOL_TIMEOUT_S="",
            MAX_RETRIES=" ",
            RETRY_BASE_DELAY_S="",
            MAX_TOOL_OUTPUT_CHARS=" ",
        )
    )
    assert settings.max_tool_output_chars == DEFAULT_MAX_TOOL_OUTPUT_CHARS
    assert settings.max_iterations == DEFAULT_MAX_ITERATIONS
    assert settings.llm_timeout_s == DEFAULT_LLM_TIMEOUT_S
    assert settings.tool_timeout_s == DEFAULT_TOOL_TIMEOUT_S
    assert settings.max_retries == DEFAULT_MAX_RETRIES
    assert settings.retry_base_delay_s == DEFAULT_RETRY_BASE_DELAY_S


def test_max_tool_output_chars_minimum_100_is_accepted() -> None:
    """`MAX_TOOL_OUTPUT_CHARS=100` is the smallest valid value."""
    assert load_settings(_env(MAX_TOOL_OUTPUT_CHARS="100")).max_tool_output_chars == 100


def test_zero_retries_is_allowed() -> None:
    """`MAX_RETRIES=0` turns retries off and is valid (the minimum is 0)."""
    assert load_settings(_env(MAX_RETRIES="0")).max_retries == 0


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("MAX_ITERATIONS", "abc", "MAX_ITERATIONS must be an integer, got 'abc'."),
        ("MAX_ITERATIONS", "1.5", "MAX_ITERATIONS must be an integer, got '1.5'."),
        ("MAX_ITERATIONS", "0", "MAX_ITERATIONS must be at least 1."),
        ("MAX_ITERATIONS", "-3", "MAX_ITERATIONS must be at least 1."),
        ("LLM_TIMEOUT_S", "abc", "LLM_TIMEOUT_S must be a number, got 'abc'."),
        ("LLM_TIMEOUT_S", "-1", "LLM_TIMEOUT_S must be greater than 0."),
        ("LLM_TIMEOUT_S", "0", "LLM_TIMEOUT_S must be greater than 0."),
        ("TOOL_TIMEOUT_S", "0", "TOOL_TIMEOUT_S must be greater than 0."),
        ("TOOL_TIMEOUT_S", "nan", "TOOL_TIMEOUT_S must be a finite number, got 'nan'."),
        ("LLM_TIMEOUT_S", "inf", "LLM_TIMEOUT_S must be a finite number, got 'inf'."),
        ("MAX_RETRIES", "-1", "MAX_RETRIES must be at least 0."),
        ("MAX_RETRIES", "abc", "MAX_RETRIES must be an integer, got 'abc'."),
        ("MAX_RETRIES", "1.5", "MAX_RETRIES must be an integer, got '1.5'."),
        ("RETRY_BASE_DELAY_S", "0", "RETRY_BASE_DELAY_S must be greater than 0."),
        ("RETRY_BASE_DELAY_S", "-1", "RETRY_BASE_DELAY_S must be greater than 0."),
        ("RETRY_BASE_DELAY_S", "abc", "RETRY_BASE_DELAY_S must be a number, got 'abc'."),
        ("RETRY_BASE_DELAY_S", "nan", "RETRY_BASE_DELAY_S must be a finite number, got 'nan'."),
        ("RETRY_BASE_DELAY_S", "inf", "RETRY_BASE_DELAY_S must be a finite number, got 'inf'."),
        ("MAX_TOOL_OUTPUT_CHARS", "99", "MAX_TOOL_OUTPUT_CHARS must be at least 100."),
        ("MAX_TOOL_OUTPUT_CHARS", "50", "MAX_TOOL_OUTPUT_CHARS must be at least 100."),
        ("MAX_TOOL_OUTPUT_CHARS", "-1", "MAX_TOOL_OUTPUT_CHARS must be at least 100."),
        ("MAX_TOOL_OUTPUT_CHARS", "abc", "MAX_TOOL_OUTPUT_CHARS must be an integer, got 'abc'."),
    ],
)
def test_bad_numbers_raise_with_variable_name(name: str, value: str, message: str) -> None:
    """Non-numeric and out-of-range numbers raise ConfigError naming the variable."""
    with pytest.raises(ConfigError) as exc_info:
        load_settings(_env(**{name: value}))
    assert str(exc_info.value) == message


def test_key_never_appears_in_repr() -> None:
    """The API key is hidden from repr (and str) of Settings."""
    settings = load_settings(_env())
    assert FAKE_KEY not in repr(settings)
    assert FAKE_KEY not in str(settings)
    assert "api_key" not in repr(settings)


SEARCH_KEY = "tvly-test-456"


def test_search_api_key_is_optional_and_defaults_to_none() -> None:
    """Without SEARCH_API_KEY the setting is None, and nothing else changes."""
    settings = load_settings(_env())
    assert settings.search_api_key is None


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_blank_search_api_key_is_treated_as_unset(value: str) -> None:
    """A blank SEARCH_API_KEY (an empty line in .env) must not enable the tool."""
    assert load_settings(_env(SEARCH_API_KEY=value)).search_api_key is None


def test_search_api_key_is_read_and_stripped() -> None:
    """SEARCH_API_KEY is stripped and independent of LLM_API_KEY."""
    settings = load_settings(_env(SEARCH_API_KEY=f"  {SEARCH_KEY} "))
    assert settings.search_api_key == SEARCH_KEY
    assert settings.api_key == FAKE_KEY


def test_search_api_key_works_when_the_llm_key_is_not_required() -> None:
    """A local model (no LLM key) can still use the search key."""
    settings = load_settings(
        {"MODEL_NAME": "m", "SEARCH_API_KEY": SEARCH_KEY}, require_api_key=False
    )
    assert settings.api_key is None
    assert settings.search_api_key == SEARCH_KEY


def test_search_api_key_never_appears_in_repr() -> None:
    """Both keys are hidden from repr and str of Settings."""
    settings = load_settings(_env(SEARCH_API_KEY=SEARCH_KEY))
    for text in (repr(settings), str(settings)):
        assert SEARCH_KEY not in text
        assert FAKE_KEY not in text
        assert "search_api_key" not in text


def test_search_api_key_is_the_last_field_so_positional_use_is_not_shifted() -> None:
    """New optional settings go last: `Settings(name, key, 5)` must still mean max_iterations."""
    assert [f.name for f in fields(Settings)][-1] == "search_api_key"
    assert Settings("m", "k", 5).max_iterations == 5


@pytest.mark.parametrize(
    "env",
    [
        _env(MODEL_NAME=""),
        _env(MAX_ITERATIONS="abc"),
        _env(MAX_ITERATIONS="0"),
        _env(LLM_TIMEOUT_S="-1"),
        _env(TOOL_TIMEOUT_S="nan"),
        _env(MAX_RETRIES="-1"),
        _env(RETRY_BASE_DELAY_S="0"),
    ],
)
def test_key_never_appears_in_error_messages(env: dict[str, str]) -> None:
    """No ConfigError message contains the API key, whatever else is wrong."""
    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)
    assert FAKE_KEY not in str(exc_info.value)
    assert FAKE_KEY not in repr(exc_info.value)


def test_settings_is_frozen() -> None:
    """Assigning to a Settings attribute raises FrozenInstanceError."""
    settings = load_settings(_env())
    with pytest.raises(FrozenInstanceError):
        settings.model_name = "other"  # type: ignore[misc]


def test_explicit_env_ignores_real_environment_and_dotenv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """env={} must not read os.environ and must not load .env."""

    def fail_if_called(*args: Any, **kwargs: Any) -> bool:
        raise AssertionError("load_dotenv must not be called when env is given")

    monkeypatch.setattr(config, "load_dotenv", fail_if_called)
    monkeypatch.setenv("MODEL_NAME", "real-model")
    monkeypatch.setenv("LLM_API_KEY", "real-key")
    with pytest.raises(ConfigError, match="MODEL_NAME is not set"):
        load_settings({})


def test_none_env_reads_os_environ_and_loads_dotenv_without_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """env=None loads .env with override=False, then reads the real environment."""
    calls: list[dict[str, Any]] = []

    def fake_load_dotenv(*args: Any, **kwargs: Any) -> bool:
        calls.append(kwargs)
        return True

    monkeypatch.setattr(config, "load_dotenv", fake_load_dotenv)
    monkeypatch.setenv("MODEL_NAME", "env-model")
    monkeypatch.setenv("LLM_API_KEY", FAKE_KEY)
    monkeypatch.setenv("MAX_ITERATIONS", "4")
    # Keep the test hermetic: a shell that already exports these must not change the result.
    monkeypatch.delenv("LLM_TIMEOUT_S", raising=False)
    monkeypatch.delenv("TOOL_TIMEOUT_S", raising=False)
    monkeypatch.delenv("SEARCH_API_KEY", raising=False)

    settings = load_settings()

    assert calls == [{"override": False}]
    assert settings.model_name == "env-model"
    assert settings.api_key == FAKE_KEY
    assert settings.max_iterations == 4
    assert settings.llm_timeout_s == DEFAULT_LLM_TIMEOUT_S
    assert settings.tool_timeout_s == DEFAULT_TOOL_TIMEOUT_S
