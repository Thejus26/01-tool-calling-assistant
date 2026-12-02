"""Tests for RetryingLLMClient, retry config, and timeout audit."""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path

import pytest

from assistant.config import Settings, load_settings
from assistant.errors import APIError, ConfigError, LLMError, LLMTimeoutError
from assistant.llm import (
    MAX_RETRY_DELAY_S,
    GroqClient,
    LLMClient,
    RetryingLLMClient,
    build_llm_client,
)
from assistant.models import Message
from tests.fakes import FakeLLM, text_response


def test_first_try_success_no_sleep() -> None:
    recorded: list[float] = []
    inner = FakeLLM([text_response("ok")])
    client: LLMClient = RetryingLLMClient(inner, sleep=recorded.append)

    resp = client.send([Message.user("hi")], [], system="sys")

    assert resp.text == "ok"
    assert len(inner.calls) == 1
    assert inner.calls[0].system == "sys"
    assert recorded == []


def test_retries_twice_then_succeeds() -> None:
    recorded: list[float] = []
    inner = FakeLLM(
        [
            APIError("rate limit", status_code=429, retryable=True),
            APIError("server error", status_code=503, retryable=True),
            text_response("ok"),
        ]
    )
    client = RetryingLLMClient(inner, max_retries=3, base_delay_s=1.0, sleep=recorded.append)

    resp = client.send([Message.user("hi")], [])

    assert resp.text == "ok"
    assert len(inner.calls) == 3
    assert recorded == [1.0, 2.0]


def test_retryable_error_exhausted_raises_last_error() -> None:
    recorded: list[float] = []
    err1 = APIError("e1", status_code=500, retryable=True)
    err2 = APIError("e2", status_code=500, retryable=True)
    err3 = APIError("e3", status_code=500, retryable=True)
    err4 = APIError("e4", status_code=500, retryable=True)
    inner = FakeLLM([err1, err2, err3, err4])
    client = RetryingLLMClient(inner, max_retries=3, base_delay_s=1.0, sleep=recorded.append)

    with pytest.raises(APIError) as exc_info:
        client.send([Message.user("hi")], [])

    assert exc_info.value is err4
    assert len(inner.calls) == 4
    assert recorded == [1.0, 2.0, 4.0]  # one sleep per retry, none after the last failure


def test_non_retryable_api_error_propagates_immediately() -> None:
    recorded: list[float] = []
    inner = FakeLLM([APIError("bad key", status_code=401, retryable=False)])
    client = RetryingLLMClient(inner, sleep=recorded.append)

    with pytest.raises(APIError):
        client.send([Message.user("hi")], [])

    assert len(inner.calls) == 1
    assert recorded == []


def test_timeout_is_retried() -> None:
    recorded: list[float] = []
    inner = FakeLLM([LLMTimeoutError("timeout"), text_response("ok")])
    client = RetryingLLMClient(inner, sleep=recorded.append)

    assert client.send([Message.user("hi")], []).text == "ok"
    assert len(inner.calls) == 2
    assert recorded == [1.0]


def test_non_retryable_llm_error_is_not_retried() -> None:
    recorded: list[float] = []
    inner = FakeLLM([LLMError("empty")])
    client = RetryingLLMClient(inner, sleep=recorded.append)

    with pytest.raises(LLMError):
        client.send([Message.user("hi")], [])

    assert len(inner.calls) == 1
    assert recorded == []


def test_every_retry_receives_the_same_arguments() -> None:
    inner = FakeLLM([LLMTimeoutError("t1"), LLMTimeoutError("t2"), text_response("ok")])
    client = RetryingLLMClient(inner, sleep=lambda _s: None)
    history = [Message.user("hi")]

    client.send(history, [], system="sys")

    assert len(inner.calls) == 3
    assert all(call.system == "sys" for call in inner.calls)
    assert all(list(call.messages) == history for call in inner.calls)


def test_delay_doubles_until_it_hits_the_cap() -> None:
    recorded: list[float] = []
    inner = FakeLLM([LLMTimeoutError(f"t{i}") for i in range(5)])
    client = RetryingLLMClient(inner, max_retries=4, base_delay_s=10.0, sleep=recorded.append)

    with pytest.raises(LLMTimeoutError):
        client.send([Message.user("hi")], [])

    assert recorded == [10.0, 20.0, MAX_RETRY_DELAY_S, MAX_RETRY_DELAY_S]


def test_delay_capped_at_max_retry_delay() -> None:
    recorded: list[float] = []
    inner = FakeLLM(
        [
            APIError("e1", status_code=429, retryable=True),
            APIError("e2", status_code=429, retryable=True),
            text_response("ok"),
        ]
    )
    client = RetryingLLMClient(inner, max_retries=3, base_delay_s=100.0, sleep=recorded.append)

    assert client.send([Message.user("hi")], []).text == "ok"
    assert recorded == [MAX_RETRY_DELAY_S, MAX_RETRY_DELAY_S]


def test_max_retries_zero_makes_one_attempt() -> None:
    recorded: list[float] = []
    inner = FakeLLM([LLMTimeoutError("timeout")])
    client = RetryingLLMClient(inner, max_retries=0, sleep=recorded.append)

    with pytest.raises(LLMTimeoutError):
        client.send([Message.user("hi")], [])

    assert len(inner.calls) == 1
    assert recorded == []


@pytest.mark.parametrize("exc", [ValueError("bad"), ConfigError("cfg")])
def test_non_llm_exceptions_propagate_immediately(exc: Exception) -> None:
    recorded: list[float] = []
    inner = FakeLLM([exc])
    client = RetryingLLMClient(inner, sleep=recorded.append)

    with pytest.raises(type(exc)):
        client.send([Message.user("hi")], [])

    assert len(inner.calls) == 1
    assert recorded == []


def test_retry_logs_warning_without_secret_or_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recorded: list[float] = []
    api_key = "sk-test-123"
    inner = FakeLLM(
        [
            APIError(f"secret {api_key} details", status_code=503, retryable=True),
            text_response("ok"),
        ]
    )
    client = RetryingLLMClient(inner, max_retries=3, base_delay_s=1.0, sleep=recorded.append)

    with caplog.at_level(logging.WARNING, logger="assistant.llm"):
        client.send([Message.user("hi")], [])

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].getMessage() == "llm_retry attempt=1/3 delay_s=1.0 error_type=APIError"
    assert warnings[0].exc_info is None  # no traceback that could carry the message
    assert api_key not in caplog.text
    assert "details" not in caplog.text


def test_build_llm_client_wraps_groq_with_settings() -> None:
    settings = Settings(
        model_name="m",
        api_key="sk-test-123",
        max_retries=5,
        retry_base_delay_s=2.5,
    )
    client = build_llm_client(settings)
    assert isinstance(client, RetryingLLMClient)
    assert isinstance(client.inner, GroqClient)
    assert client.max_retries == 5
    assert client.base_delay_s == 2.5


def test_build_llm_client_from_loaded_settings() -> None:
    settings = load_settings(
        {"MODEL_NAME": "m", "LLM_API_KEY": "k", "MAX_RETRIES": "1", "RETRY_BASE_DELAY_S": "0.25"}
    )
    client = build_llm_client(settings)
    assert isinstance(client, RetryingLLMClient)
    assert (client.max_retries, client.base_delay_s) == (1, 0.25)


@pytest.mark.parametrize(
    ("max_retries", "base_delay_s"),
    [(-1, 1.0), (3, 0.0), (3, -1.0), (3, math.nan), (3, math.inf)],
)
def test_constructor_rejects_bad_values_with_config_error(
    max_retries: int, base_delay_s: float
) -> None:
    with pytest.raises(ConfigError):
        RetryingLLMClient(FakeLLM([]), max_retries=max_retries, base_delay_s=base_delay_s)


@pytest.mark.parametrize("name", ["inner", "max_retries", "base_delay_s"])
def test_public_attributes_are_read_only(name: str) -> None:
    client = RetryingLLMClient(FakeLLM([]))
    with pytest.raises(AttributeError):
        setattr(client, name, 1)


def test_huge_max_retries_does_not_overflow_the_backoff() -> None:
    recorded: list[float] = []
    attempts = 1200  # 2**1100 would overflow a float multiplication without the clamp
    inner = FakeLLM([LLMTimeoutError("t") for _ in range(attempts + 1)])
    client = RetryingLLMClient(
        inner, max_retries=attempts, base_delay_s=0.001, sleep=recorded.append
    )

    with pytest.raises(LLMTimeoutError):
        client.send([Message.user("hi")], [])

    assert len(recorded) == attempts
    assert max(recorded) == MAX_RETRY_DELAY_S


_TIMEOUT_NONE = re.compile(r"timeout\s*=\s*None")


def test_no_timeout_none_in_src() -> None:
    src_root = Path(__file__).resolve().parents[1] / "src"
    files = list(src_root.rglob("*.py"))
    assert files, "source scan found no files"
    for path in files:
        assert not _TIMEOUT_NONE.search(path.read_text(encoding="utf-8")), (
            f"Found timeout=None in {path}"
        )
