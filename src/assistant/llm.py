"""The LLM client interface the agent loop depends on, plus the Groq implementation.

`GroqClient` is the only code that knows Groq's chat-completions wire format
(see `docs/tool-use-message-format.md`). Everything else stays provider-neutral.
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

import httpx

from assistant.config import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRY_BASE_DELAY_S,
    Settings,
)
from assistant.errors import APIError, ConfigError, LLMError, LLMTimeoutError
from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema

logger = logging.getLogger(__name__)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
UNEXPECTED_RESPONSE = "Unexpected response from the model API."
_MAX_ERROR_TEXT = 500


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


def _to_wire_tools(tools: Sequence[ToolSchema]) -> list[dict[str, Any]]:
    """Translate tool schemas into Groq's `tools` array."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


def _to_wire_messages(
    messages: Sequence[Message], system: str | None = None
) -> list[dict[str, Any]]:
    """Translate the history into Groq messages.

    One `tool` Message with N results becomes N wire messages, in order. Groq has no error
    flag, so an error result is sent as `{"error": ..., "is_error": true}` (the convention
    used in Groq's own tool-use examples).
    """
    wire: list[dict[str, Any]] = []
    if system:
        wire.append({"role": "system", "content": system})
    for message in messages:
        if message.role == "tool":
            for result in message.tool_results:
                content = (
                    json.dumps({"error": result.content, "is_error": True}, allow_nan=False)
                    if result.is_error
                    else result.content
                )
                wire.append(
                    {"role": "tool", "tool_call_id": result.tool_request_id, "content": content}
                )
        elif message.role == "assistant" and message.tool_requests:
            wire.append(
                {
                    "role": "assistant",
                    "content": message.content or None,
                    "tool_calls": [
                        {
                            "id": request.id,
                            "type": "function",
                            "function": {
                                "name": request.name,
                                "arguments": json.dumps(request.arguments, allow_nan=False),
                            },
                        }
                        for request in message.tool_requests
                    ],
                }
            )
        else:
            wire.append({"role": message.role, "content": message.content})
    return wire


def _reject_constant(name: str) -> Any:
    """Refuse NaN and Infinity in tool arguments: they are not valid JSON and cannot be re-sent."""
    raise ValueError(f"unsupported JSON constant {name}")


def _parse_arguments(raw: Any) -> tuple[dict[str, Any], str | None]:
    """Return `(arguments, error)`; the API sends the arguments as a JSON string.

    A bad value is not an API failure: `error` says what is wrong and `arguments` is empty, so
    the agent can hand the problem back to the model as a tool result.
    """
    if raw is None:
        return {}, None
    if isinstance(raw, dict):
        return raw, None
    if not isinstance(raw, str):
        return {}, "the arguments have an unexpected type; send a JSON object"
    if not raw.strip():
        return {}, None
    try:
        parsed = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, RecursionError):  # JSONDecodeError is a ValueError
        return {}, "the arguments are not valid JSON; send a JSON object"
    if parsed is None:
        return {}, None
    if not isinstance(parsed, dict):
        return {}, "the arguments must be a JSON object"
    return parsed, None


def _parse_response(payload: dict[str, Any]) -> LLMResponse:
    """Turn a chat-completions payload into an `LLMResponse`.

    Raises `APIError` when the payload lacks the expected fields. A tool call whose arguments
    are not a JSON object is kept, with `arguments_error` set, so the model can correct it.
    """
    try:
        message = payload["choices"][0]["message"]
        content = message.get("content")
        raw_calls = message.get("tool_calls") or []
        if content is not None and not isinstance(content, str):
            raise TypeError("content must be a string")
        requests: list[ToolRequest] = []
        for index, call in enumerate(raw_calls):
            function = call["function"]
            name = function["name"]
            if not isinstance(name, str):
                raise TypeError("tool name must be a string")
            call_id = call.get("id") or f"call_{index}"
            arguments, arguments_error = _parse_arguments(function.get("arguments"))
            requests.append(
                ToolRequest(
                    id=str(call_id),
                    name=name,
                    arguments=arguments,
                    arguments_error=arguments_error,
                )
            )
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise APIError(UNEXPECTED_RESPONSE, retryable=False) from exc
    return LLMResponse(text=content or "", tool_requests=tuple(requests))


def _json_or_none(response: httpx.Response) -> Any:
    """Decode a response body as JSON, or return None when it is not (or nests too deeply)."""
    try:
        return response.json()
    except (ValueError, RecursionError):
        return None


def _transport_failure(exc: httpx.HTTPError, timeout_s: float) -> LLMError:
    """Map an httpx failure to an `LLMError` that carries no reference to `exc`."""
    if isinstance(exc, httpx.TimeoutException):
        return LLMTimeoutError(f"The model API did not respond within {timeout_s:g}s.")
    if isinstance(exc, httpx.TransportError):
        return APIError("Could not connect to the model API.", retryable=True)
    if isinstance(exc, httpx.DecodingError):
        return APIError(UNEXPECTED_RESPONSE, retryable=False)
    return APIError("The model API request failed.", retryable=False)


class GroqClient:
    """`LLMClient` for Groq's OpenAI-compatible chat-completions API."""

    def __init__(self, settings: Settings, *, http: httpx.Client | None = None) -> None:
        """Create a client. Pass `http` (for example with a mock transport) to stay offline."""
        key = (settings.api_key or "").strip()
        if not key:
            raise ConfigError("An API key is required to call the model API.")
        if not (key.isascii() and key.isprintable()) or any(c.isspace() for c in key):
            raise ConfigError("The API key contains characters that are not allowed in a header.")
        self._model = settings.model_name
        self._api_key = key
        self._timeout_s = settings.llm_timeout_s
        self._owns_http = http is None
        try:
            self._http = http if http is not None else httpx.Client()
        except (OSError, ValueError, ImportError, httpx.InvalidURL):
            # httpx reads SSL_CERT_FILE and the proxy variables here; its error text can echo
            # a proxy URL that carries credentials, so report a fixed message only.
            raise ConfigError(
                "Could not create the HTTP client; check the proxy and SSL_CERT_FILE settings."
            ) from None

    def __repr__(self) -> str:
        """Show the model only; never the API key."""
        return f"GroqClient(model={self._model!r})"

    def close(self) -> None:
        """Close the HTTP client this object created; a client passed in as `http` is left open."""
        if self._owns_http:
            self._http.close()

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        *,
        system: str | None = None,
    ) -> LLMResponse:
        """Send the history to Groq and return the parsed reply."""
        try:
            body: dict[str, Any] = {
                "model": self._model,
                "messages": _to_wire_messages(messages, system),
            }
            if tools:
                body["tools"] = _to_wire_tools(tools)
            content = json.dumps(body, allow_nan=False).encode("ascii")
        except (TypeError, ValueError, RecursionError):
            # `from None`: the TypeError text can embed the offending argument's repr.
            raise LLMError("The request could not be encoded as JSON.") from None
        started = time.perf_counter()
        error_type = ""
        outcome: httpx.Response | LLMError
        try:
            outcome = self._http.post(
                GROQ_CHAT_URL,
                content=content,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            # Map here, raise below: raising inside this block would attach the httpx
            # exception (whose request carries the Authorization header) as __context__.
            outcome = _transport_failure(exc, self._timeout_s)
            error_type = type(exc).__name__
        latency_ms = (time.perf_counter() - started) * 1000
        if isinstance(outcome, LLMError):
            logger.warning(
                "llm call failed model=%s error=%s latency_ms=%.0f",
                self._model,
                error_type,
                latency_ms,
            )
            raise outcome
        response = outcome
        level = logging.INFO if response.status_code == 200 else logging.WARNING
        logger.log(
            level,
            "llm call model=%s status=%d latency_ms=%.0f",
            self._model,
            response.status_code,
            latency_ms,
        )
        if response.status_code != 200:
            raise self._status_error(response)
        payload = _json_or_none(response)
        if not isinstance(payload, dict):
            logger.warning("llm response is not a JSON object model=%s", self._model)
            raise APIError(UNEXPECTED_RESPONSE, retryable=False)
        try:
            return _parse_response(payload)
        except LLMError as exc:
            logger.warning(
                "llm response rejected model=%s error=%s", self._model, type(exc).__name__
            )
            raise

    def _status_error(self, response: httpx.Response) -> APIError:
        """Build the `APIError` for a non-200 response, with the API key scrubbed."""
        status = response.status_code
        detail = ""
        malformed_tool_call = False
        data = _json_or_none(response)
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            if isinstance(error.get("message"), str):
                detail = error["message"]
            malformed_tool_call = status == 400 and bool(error.get("failed_generation"))
        detail = detail.replace(self._api_key, "[redacted]")[:_MAX_ERROR_TEXT]
        text = f"Model API returned HTTP {status}" + (f": {detail}" if detail else ".")
        # Groq documents a 400 `failed_generation` (the model produced an invalid tool call)
        # as worth retrying, so it is marked retryable like a transient error.
        retryable = status == 429 or status >= 500 or malformed_tool_call
        return APIError(text, status_code=status, retryable=retryable)


MAX_RETRY_DELAY_S = 30.0
_MAX_BACKOFF_EXPONENT = 30  # 2**30 * any sane base is far above the cap; avoids huge ints


class RetryingLLMClient:
    """`LLMClient` wrapper that retries retryable `LLMError`s with exponential backoff.

    Deliberate simplifications: no jitter (single client, single user), no `Retry-After`
    handling, and no total deadline across attempts (each attempt has its own timeout).
    """

    def __init__(
        self,
        inner: LLMClient,
        *,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_s: float = DEFAULT_RETRY_BASE_DELAY_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Wrap `inner` with bounded exponential-backoff retries."""
        if max_retries < 0:
            raise ConfigError(f"max_retries must be at least 0, got {max_retries}.")
        if not (math.isfinite(base_delay_s) and base_delay_s > 0):
            raise ConfigError(f"base_delay_s must be a finite number above 0, got {base_delay_s}.")
        self._inner = inner
        self._max_retries = max_retries
        self._base_delay_s = base_delay_s
        self._sleep = sleep

    @property
    def inner(self) -> LLMClient:
        """The wrapped client."""
        return self._inner

    def close(self) -> None:
        """Close the wrapped client if it has a `close()` method."""
        close = getattr(self._inner, "close", None)
        if callable(close):
            close()

    @property
    def max_retries(self) -> int:
        """Retries after the first attempt (total attempts = 1 + this)."""
        return self._max_retries

    @property
    def base_delay_s(self) -> float:
        """Delay before the first retry; doubles each time up to `MAX_RETRY_DELAY_S`."""
        return self._base_delay_s

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        *,
        system: str | None = None,
    ) -> LLMResponse:
        """Send `messages` via `inner`, retrying retryable `LLMError`s up to `max_retries`."""
        for attempt in range(self._max_retries + 1):
            try:
                return self._inner.send(messages, tools, system=system)
            except LLMError as exc:
                if not exc.retryable or attempt >= self._max_retries:
                    raise
                # The exponent is clamped so a huge MAX_RETRIES cannot overflow the float math.
                delay = min(
                    self._base_delay_s * (2 ** min(attempt, _MAX_BACKOFF_EXPONENT)),
                    MAX_RETRY_DELAY_S,
                )
                logger.warning(
                    "llm_retry attempt=%d/%d delay_s=%.1f error_type=%s",
                    attempt + 1,
                    self._max_retries,
                    delay,
                    type(exc).__name__,
                )
                self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover


def build_llm_client(settings: Settings) -> LLMClient:
    """Build the LLM client for the configured provider (Groq)."""
    return RetryingLLMClient(
        GroqClient(settings),
        max_retries=settings.max_retries,
        base_delay_s=settings.retry_base_delay_s,
    )
