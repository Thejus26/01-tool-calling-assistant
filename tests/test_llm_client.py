"""Offline tests for `GroqClient` and its translation helpers (no network)."""

import json
from typing import Any

import httpx
import pytest

from assistant.config import Settings
from assistant.errors import APIError, ConfigError, LLMError, LLMTimeoutError
from assistant.llm import (
    GROQ_CHAT_URL,
    GroqClient,
    LLMClient,
    RetryingLLMClient,
    _parse_response,
    _to_wire_messages,
    _to_wire_tools,
    build_llm_client,
)
from assistant.models import Message, ToolRequest, ToolResult, ToolSchema

FAKE_KEY = "gsk_fake_key_for_tests_123"
SETTINGS = Settings(model_name="test-model", api_key=FAKE_KEY, llm_timeout_s=7.0)
CALC = ToolSchema(
    name="calculator",
    description="Evaluate arithmetic.",
    parameters={
        "type": "object",
        "properties": {"expression": {"type": "string"}},
        "required": ["expression"],
    },
)


def _completion(message: dict[str, Any]) -> dict[str, Any]:
    return {"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}


def _client(handler: Any, settings: Settings = SETTINGS) -> GroqClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GroqClient(settings, http=http)


def _json_handler(status: int, body: Any) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handler


def test_to_wire_tools_uses_function_format() -> None:
    assert _to_wire_tools([CALC]) == [
        {
            "type": "function",
            "function": {
                "name": "calculator",
                "description": "Evaluate arithmetic.",
                "parameters": CALC.parameters,
            },
        }
    ]


def test_to_wire_messages_full_history_matches_wire_format() -> None:
    history = [
        Message.user("hi"),
        Message.assistant(
            "checking",
            [
                ToolRequest("c1", "calculator", {"expression": "1+1"}),
                ToolRequest("c2", "calculator", {"expression": "2+2"}),
            ],
        ),
        Message.tool([ToolResult("c1", "2"), ToolResult("c2", "4")]),
        Message.assistant("done"),
    ]
    wire = _to_wire_messages(history, system="be brief")
    assert wire == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "checking",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "calculator", "arguments": '{"expression": "1+1"}'},
                },
                {
                    "id": "c2",
                    "type": "function",
                    "function": {"name": "calculator", "arguments": '{"expression": "2+2"}'},
                },
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "2"},
        {"role": "tool", "tool_call_id": "c2", "content": "4"},
        {"role": "assistant", "content": "done"},
    ]


def test_to_wire_messages_error_result_and_empty_text_with_tool_calls() -> None:
    history = [
        Message.user("hi"),
        Message.assistant("", [ToolRequest("c1", "calculator", {})]),
        Message.tool([ToolResult("c1", "boom", is_error=True)]),
    ]
    wire = _to_wire_messages(history)
    assert wire[1]["content"] is None
    assert json.loads(wire[2]["content"]) == {"error": "boom", "is_error": True}
    assert "name" not in wire[2]


def test_parse_response_text_only() -> None:
    response = _parse_response(_completion({"role": "assistant", "content": "hello"}))
    assert response.text == "hello"
    assert not response.has_tool_requests


def test_parse_response_tool_requests_only_with_null_content() -> None:
    payload = _completion(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "calculator", "arguments": '{"expression": "2+2"}'},
                }
            ],
        }
    )
    response = _parse_response(payload)
    assert response.text == ""
    assert response.tool_requests == (ToolRequest("c1", "calculator", {"expression": "2+2"}),)


def test_parse_response_text_and_multiple_tool_requests() -> None:
    calls = [
        {"id": f"c{i}", "type": "function", "function": {"name": "t", "arguments": "{}"}}
        for i in range(2)
    ]
    response = _parse_response(_completion({"content": "working", "tool_calls": calls}))
    assert response.text == "working"
    assert [r.id for r in response.tool_requests] == ["c0", "c1"]


def test_parse_response_generates_missing_ids_and_accepts_blank_arguments() -> None:
    call = {"type": "function", "function": {"name": "t", "arguments": ""}}
    response = _parse_response(_completion({"content": None, "tool_calls": [call]}))
    assert response.tool_requests == (ToolRequest("call_0", "t", {}),)


@pytest.mark.parametrize(
    "arguments",
    [
        "{not json",
        "[1, 2]",
        "42",
        7,
        '{"a": ' + "1" * 5000 + "}",  # int too large to parse: plain ValueError from json
        "[" * 100000,  # nesting too deep: RecursionError from json
        '{"x": NaN}',  # NaN and Infinity are not valid JSON and cannot be re-sent
        '{"x": Infinity}',
    ],
)
def test_parse_response_bad_arguments_are_kept_with_an_error(arguments: Any) -> None:
    call = {"id": "c1", "function": {"name": "t", "arguments": arguments}}
    response = _parse_response(_completion({"content": None, "tool_calls": [call]}))
    (request,) = response.tool_requests
    assert (request.id, request.name, request.arguments) == ("c1", "t", {})
    assert request.arguments_error


def test_parse_response_good_arguments_have_no_error() -> None:
    call = {"id": "c1", "function": {"name": "t", "arguments": '{"a": 1}'}}
    response = _parse_response(_completion({"content": None, "tool_calls": [call]}))
    assert response.tool_requests == (ToolRequest("c1", "t", {"a": 1}),)
    assert response.tool_requests[0].arguments_error is None


def test_bad_arguments_alongside_a_good_call_keep_both_requests() -> None:
    calls = [
        {"id": "c1", "function": {"name": "t", "arguments": "{oops"}},
        {"id": "c2", "function": {"name": "t", "arguments": '{"a": 1}'}},
    ]
    response = _parse_response(_completion({"content": None, "tool_calls": calls}))
    assert [r.id for r in response.tool_requests] == ["c1", "c2"]
    assert response.tool_requests[0].arguments_error is not None
    assert response.tool_requests[1].arguments_error is None


def test_echoing_a_bad_arguments_request_sends_valid_json() -> None:
    request = ToolRequest("c1", "t", {}, arguments_error="the arguments are not valid JSON")
    history = [Message.user("hi"), Message.assistant("", (request,))]
    (_, assistant) = _to_wire_messages(history)
    assert assistant["tool_calls"][0]["function"]["arguments"] == "{}"


@pytest.mark.parametrize("arguments", [None, "null", "", "  "])
def test_parse_response_missing_null_or_blank_arguments_mean_no_arguments(arguments: Any) -> None:
    call = {"id": "c1", "function": {"name": "t", "arguments": arguments}}
    response = _parse_response(_completion({"content": None, "tool_calls": [call]}))
    assert response.tool_requests == (ToolRequest("c1", "t", {}),)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{}]},
        {"choices": [{"message": "nope"}]},
        {"choices": [{"message": {"content": 5}}]},
        {"choices": [{"message": {"tool_calls": [{"id": "c1"}]}}]},
        {"choices": [{"message": {"tool_calls": ["x"]}}]},
    ],
)
def test_parse_response_malformed_payload_raises_api_error(payload: dict[str, Any]) -> None:
    with pytest.raises(APIError) as excinfo:
        _parse_response(payload)
    assert not excinfo.value.retryable


def test_send_builds_request_with_auth_header_and_no_key_in_body() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content.decode()
        seen["timeout"] = request.extensions["timeout"]
        return httpx.Response(200, json=_completion({"content": "pong"}))

    response = _client(handler).send([Message.user("ping")], [CALC], system="be brief")
    assert response.text == "pong"
    assert seen["url"] == GROQ_CHAT_URL
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    assert FAKE_KEY not in seen["body"]
    body = json.loads(seen["body"])
    assert body["model"] == "test-model"
    assert body["messages"][0] == {"role": "system", "content": "be brief"}
    assert body["tools"] == _to_wire_tools([CALC])
    assert seen["timeout"] == {"connect": 7.0, "read": 7.0, "write": 7.0, "pool": 7.0}


def test_send_omits_tools_key_when_no_tools() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion({"content": "ok"}))

    _client(handler).send([Message.user("hi")], [])
    assert "tools" not in seen["body"]


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_retryable_http_statuses(status: int) -> None:
    client = _client(_json_handler(status, {"error": {"message": "slow down"}}))
    with pytest.raises(APIError) as excinfo:
        client.send([Message.user("hi")], [])
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is True
    assert "slow down" in str(excinfo.value)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_non_retryable_http_statuses(status: int) -> None:
    client = _client(_json_handler(status, {"error": {"message": "bad request"}}))
    with pytest.raises(APIError) as excinfo:
        client.send([Message.user("hi")], [])
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is False


def test_timeout_raises_llm_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMTimeoutError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.retryable is True


def test_connection_error_is_retryable_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.retryable is True


DEEPLY_NESTED = b"[" * 100000  # json.loads raises RecursionError, not a ValueError


@pytest.mark.parametrize(
    "body", [b"<html>oops</html>", b"[1, 2]", b'{"choices": []}', DEEPLY_NESTED]
)
def test_garbage_success_body_raises_api_error(body: bytes) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert type(excinfo.value) is APIError
    assert not excinfo.value.retryable


def test_deeply_nested_error_body_still_gives_api_error_with_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=DEEPLY_NESTED)

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.status_code == 500
    assert excinfo.value.retryable is True


def test_invalid_argument_json_from_send_returns_a_request_with_an_error() -> None:
    call = {"id": "c1", "function": {"name": "t", "arguments": "{oops"}}
    client = _client(_json_handler(200, _completion({"content": None, "tool_calls": [call]})))
    response = client.send([Message.user("hi")], [CALC])
    assert response.tool_requests[0].arguments_error is not None


def test_non_json_error_body_still_raises_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, content=b"<html>bad gateway</html>")

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.status_code == 502


def _failing_handlers() -> dict[str, Any]:
    """One handler per failure path; the last two echo the key in the response."""

    def read_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    return {
        "timeout": read_timeout,
        "connect": connect_error,
        "status_401": _json_handler(401, {"error": {"message": f"bad key {FAKE_KEY}"}}),
        "non_json_500": lambda request: httpx.Response(500, content=f"oops {FAKE_KEY}".encode()),
    }


def _chain(error: BaseException) -> list[BaseException]:
    links: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in links:
        links.append(current)
        current = current.__cause__ or current.__context__
    return links


@pytest.mark.parametrize("path", ["timeout", "connect", "status_401", "non_json_500"])
def test_api_key_never_leaks_through_errors_chain_or_logs(
    path: str, caplog: pytest.LogCaptureFixture
) -> None:
    client = _client(_failing_handlers()[path])
    caplog.set_level("DEBUG")
    with pytest.raises(LLMError) as excinfo:
        client.send([Message.user("hi")], [])
    for link in _chain(excinfo.value):
        assert FAKE_KEY not in str(link)
        assert FAKE_KEY not in repr(link)
        assert not hasattr(link, "request")  # httpx errors carry the request and its headers
    assert FAKE_KEY not in caplog.text
    assert FAKE_KEY not in repr(client)


def test_401_error_text_has_key_redacted() -> None:
    client = _client(_failing_handlers()["status_401"])
    with pytest.raises(APIError) as excinfo:
        client.send([Message.user("hi")], [])
    assert "[redacted]" in str(excinfo.value)


def test_transport_failures_are_logged_with_error_type_and_latency(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="assistant.llm")
    for path in ("timeout", "connect"):
        with pytest.raises(LLMError):
            _client(_failing_handlers()[path]).send([Message.user("hi")], [])
    messages = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("error=ReadTimeout" in m and "latency_ms=" in m for m in messages)
    assert any("error=ConnectError" in m and "latency_ms=" in m for m in messages)


def test_decoding_error_is_not_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.DecodingError("bad gzip", request=request)

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.retryable is False
    assert str(excinfo.value) == "Unexpected response from the model API."


def test_other_http_errors_are_not_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TooManyRedirects("loop", request=request)

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.retryable is False


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ConnectTimeout("t"),
        httpx.WriteTimeout("t"),
        httpx.PoolTimeout("t"),
    ],
)
def test_every_timeout_kind_raises_llm_timeout_error(exc: httpx.TimeoutException) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    with pytest.raises(LLMTimeoutError):
        _client(handler).send([Message.user("hi")], [])


@pytest.mark.parametrize("exc", [httpx.ReadError("r"), httpx.RemoteProtocolError("p")])
def test_other_transport_errors_are_retryable(exc: httpx.TransportError) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    with pytest.raises(APIError) as excinfo:
        _client(handler).send([Message.user("hi")], [])
    assert excinfo.value.retryable is True


def _error_body(**extra: Any) -> dict[str, Any]:
    return {"error": {"message": "Invalid tool call generated", "type": "x", **extra}}


@pytest.mark.parametrize(
    ("status", "extra", "retryable"),
    [
        (400, {"failed_generation": {"reason": "Tool call arguments are not valid JSON"}}, True),
        (400, {}, False),
        (400, {"failed_generation": None}, False),
        (400, {"failed_generation": {}}, False),
        (401, {"failed_generation": {"reason": "x"}}, False),
        (404, {"failed_generation": {"reason": "x"}}, False),
    ],
)
def test_only_a_400_with_failed_generation_is_retryable(
    status: int, extra: dict[str, Any], retryable: bool
) -> None:
    client = _client(_json_handler(status, _error_body(**extra)))
    with pytest.raises(APIError) as excinfo:
        client.send([Message.user("hi")], [])
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is retryable


def _nested(depth: int) -> Any:
    value: Any = []
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize(
    "arguments",
    [{"x": object()}, {"x": {1, 2}}, {"x": float("nan")}, {"x": float("inf")}, _nested(5000)],
    ids=["object", "set", "nan", "inf", "deeply-nested"],
)
def test_unencodable_tool_arguments_raise_plain_llm_error(arguments: dict[str, Any]) -> None:
    history = [Message.user("hi"), Message.assistant("", [ToolRequest("c1", "t", arguments)])]
    client = _client(_json_handler(200, _completion({"content": "ok"})))
    with pytest.raises(LLMError) as excinfo:
        client.send(history, [])
    assert type(excinfo.value) is LLMError
    assert excinfo.value.__cause__ is None
    assert "object at" not in str(excinfo.value)  # no argument repr is echoed


def test_unencodable_tool_schema_raises_plain_llm_error() -> None:
    bad = ToolSchema(name="t", description="d", parameters={"default": float("nan")})
    client = _client(_json_handler(200, _completion({"content": "ok"})))
    with pytest.raises(LLMError) as excinfo:
        client.send([Message.user("hi")], [bad])
    assert type(excinfo.value) is LLMError


def test_lone_surrogate_in_message_text_is_sent_escaped_not_crashing() -> None:
    client = _client(_json_handler(200, _completion({"content": "ok"})))
    assert client.send([Message.user("bad \ud800 text")], []).text == "ok"


def test_missing_api_key_raises_config_error() -> None:
    with pytest.raises(ConfigError):
        GroqClient(Settings(model_name="m", api_key=None))


@pytest.mark.parametrize("key", ["", "   ", "gsk_abc”def", "gsk_abc\ndef", "gsk abc"])
def test_malformed_api_key_raises_config_error_without_echoing_it(key: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        GroqClient(Settings(model_name="m", api_key=key))
    assert "gsk_abc" not in str(excinfo.value)


def test_surrounding_whitespace_in_api_key_is_stripped() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json=_completion({"content": "ok"}))

    client = _client(handler, Settings(model_name="m", api_key=f"{FAKE_KEY}\n"))
    client.send([Message.user("hi")], [])
    assert seen["auth"] == f"Bearer {FAKE_KEY}"


def test_unparseable_success_response_is_logged_as_rejected(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="assistant.llm")
    with pytest.raises(APIError):
        _client(_json_handler(200, {"choices": []})).send([Message.user("hi")], [])
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("rejected" in m and "error=APIError" in m for m in warnings)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("SSL_CERT_FILE", r"C:\definitely\missing\ca.pem"),
        ("HTTPS_PROXY", "ftp://user:pw-secret@proxy.example:8080"),
        ("HTTPS_PROXY", "socks5://user:pw-secret@proxy.example:1080"),
    ],
)
def test_bad_http_environment_raises_config_error_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    for name in ("SSL_CERT_FILE", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(variable, value)
    with pytest.raises(ConfigError) as excinfo:
        build_llm_client(SETTINGS)
    assert "pw-secret" not in str(excinfo.value)
    assert "missing" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_build_llm_client_satisfies_protocol(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SSL_CERT_FILE", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)  # keep the real httpx.Client environment-proof
    client: LLMClient = build_llm_client(SETTINGS)
    assert isinstance(client, RetryingLLMClient)
    assert isinstance(client.inner, GroqClient)
    assert callable(client.send)
    client.close()


def test_groq_client_close_closes_the_http_client_it_created(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("SSL_CERT_FILE", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    client = GroqClient(SETTINGS)
    http = client._http
    assert not http.is_closed

    client.close()

    assert http.is_closed


def test_groq_client_close_leaves_a_caller_supplied_http_client_open() -> None:
    http = httpx.Client(transport=httpx.MockTransport(_json_handler(200, _completion({}))))
    GroqClient(SETTINGS, http=http).close()
    assert not http.is_closed
    http.close()


def test_retrying_client_close_closes_the_wrapped_client(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SSL_CERT_FILE", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    client = build_llm_client(SETTINGS)
    assert isinstance(client, RetryingLLMClient)
    assert isinstance(client.inner, GroqClient)
    http = client.inner._http

    client.close()

    assert http.is_closed


def test_retrying_client_close_ignores_a_wrapped_client_without_close() -> None:
    class NoClose:
        def send(
            self,
            messages: Any,
            tools: Any,
            *,
            system: str | None = None,
        ) -> Any:  # pragma: no cover - never called
            raise AssertionError

    RetryingLLMClient(NoClose()).close()
