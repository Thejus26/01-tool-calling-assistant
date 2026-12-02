"""Tests for structured logging in the agent loop (offline: FakeLLM and httpx.MockTransport)."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from typing import Any

import httpx
import pytest

from assistant import agent as agent_module
from assistant.agent import MAX_ARG_SUMMARY_CHARS, Agent, summarize_arguments
from assistant.config import Settings
from assistant.errors import LLMError, MaxIterationsError, ToolExecutionError
from assistant.llm import GroqClient
from assistant.models import ToolRequest, ToolSchema
from assistant.tools.registry import ToolRegistry
from assistant.tools.web_search import SCHEMA as WEB_SEARCH_SCHEMA
from assistant.tools.web_search import make_web_search
from tests.fakes import FakeLLM, text_response, tool_request, tool_response

FAKE_KEY = "sk-test-123"
ESC = chr(0x1B)
RLO = chr(0x202E)  # right-to-left override, an invisible format character


def _echo_schema(name: str = "echo") -> ToolSchema:
    return ToolSchema(
        name=name,
        description="Echo tool",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    )


def _echo_registry(func: Callable[..., str] | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(_echo_schema(), func or (lambda text: f"echo:{text}"))
    return registry


def _agent_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "assistant.agent"]


def _agent_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in _agent_records(caplog)]


# --- the event sequence (spec scenarios 1, 2 and 6) ---------------------------------------------


def test_one_tool_run_logs_exactly_these_events_in_order(caplog: pytest.LogCaptureFixture) -> None:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "hi"})), text_response("done")])
    agent = Agent(llm, _echo_registry(), max_iterations=5)

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        assert agent.run("hello") == "done"

    records = _agent_records(caplog)
    messages = [r.getMessage() for r in records]
    assert len(messages) == 5
    assert messages[0] == "run_start history_messages=0"
    assert re.fullmatch(r"llm_call iteration=1/5 duration_ms=\d+ tool_requests=1", messages[1])
    assert re.fullmatch(r"tool_call name=echo args=text='hi' duration_ms=\d+ ok=True", messages[2])
    assert re.fullmatch(r"llm_call iteration=2/5 duration_ms=\d+ tool_requests=0", messages[3])
    assert messages[4] == "run_end iterations=2"
    assert {r.levelno for r in records} == {logging.INFO}


def test_second_run_reports_the_earlier_history_length(caplog: pytest.LogCaptureFixture) -> None:
    llm = FakeLLM([text_response("one"), text_response("two")])
    agent = Agent(llm, ToolRegistry())
    agent.run("first")

    with caplog.at_level(logging.INFO, logger="assistant"):
        agent.run("second")

    assert _agent_messages(caplog)[0] == "run_start history_messages=2"


def test_failing_tool_logs_a_warning_and_ok_false_with_a_duration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def boom(text: str) -> str:
        raise ToolExecutionError("kaboom")

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "hi"})), text_response("handled")])
    agent = Agent(llm, _echo_registry(boom))

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        assert agent.run("go") == "handled"

    records = _agent_records(caplog)
    warnings = [r for r in records if r.levelno == logging.WARNING]
    assert [r.getMessage() for r in warnings] == [
        "tool_error name=echo error=ToolExecutionError: kaboom"
    ]
    tool_calls = [r.getMessage() for r in records if r.getMessage().startswith("tool_call ")]
    assert len(tool_calls) == 1
    assert re.fullmatch(
        r"tool_call name=echo args=text='hi' duration_ms=\d+ ok=False", tool_calls[0]
    )


def test_the_registry_no_longer_logs_a_second_line_per_tool_call(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "hi"})), text_response("ok")])
    agent = Agent(llm, _echo_registry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("go")

    assert [r for r in caplog.records if r.name == "assistant.tools.registry"] == []
    assert len([m for m in _agent_messages(caplog) if m.startswith("tool_call ")]) == 1


def test_a_tool_that_raises_an_ordinary_exception_is_logged_as_a_tool_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(text: str) -> str:
        raise RuntimeError("disk on fire")

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "x"})), text_response("recovered")])
    agent = Agent(llm, _echo_registry(broken))

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        assert agent.run("go") == "recovered"

    messages = _agent_messages(caplog)
    assert any(m.endswith("ok=False") and m.startswith("tool_call name=echo") for m in messages)
    assert any(
        m.startswith(
            "tool_error name=echo error=ToolExecutionError: Tool 'echo' failed: RuntimeError"
        )
        for m in messages
    )


def test_max_iterations_logs_the_last_call_then_run_failed_and_no_run_end(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"}))])
    agent = Agent(llm, _echo_registry(), max_iterations=1)

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(MaxIterationsError):
            agent.run("loop")

    records = _agent_records(caplog)
    messages = [r.getMessage() for r in records]
    assert messages[0] == "run_start history_messages=0"
    assert messages[1].startswith("llm_call iteration=1/1 ")
    assert messages[-1] == "run_failed error_type=MaxIterationsError"
    assert not any(m.startswith(("run_end", "tool_call")) for m in messages)
    assert records[-1].levelno == logging.ERROR
    assert agent.history == ()


def test_empty_model_reply_logs_the_call_then_run_failed(caplog: pytest.LogCaptureFixture) -> None:
    agent = Agent(FakeLLM([text_response("   ")]), ToolRegistry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(LLMError):
            agent.run("hi")

    messages = _agent_messages(caplog)
    assert messages[1].startswith("llm_call iteration=1/")
    assert messages[-1] == "run_failed error_type=LLMError"
    assert not any(m.startswith("run_end") for m in messages)
    assert agent.history == ()


def test_llm_exception_logs_run_failed_and_rolls_back(caplog: pytest.LogCaptureFixture) -> None:
    agent = Agent(FakeLLM([LLMError("boom")]), ToolRegistry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(LLMError):
            agent.run("hi")

    assert agent.history == ()
    assert _agent_messages(caplog) == [
        "run_start history_messages=0",
        "run_failed error_type=LLMError",
    ]


def test_ctrl_c_during_a_tool_is_logged_at_info_not_error(caplog: pytest.LogCaptureFixture) -> None:
    def interrupted(text: str) -> str:
        raise KeyboardInterrupt

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "x"}))])
    agent = Agent(llm, _echo_registry(interrupted))

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(KeyboardInterrupt):
            agent.run("go")

    records = _agent_records(caplog)
    tool_calls = [r.getMessage() for r in records if r.getMessage().startswith("tool_call ")]
    assert len(tool_calls) == 1 and tool_calls[0].endswith("ok=False")
    assert records[-1].getMessage() == "run_failed error_type=KeyboardInterrupt"
    assert records[-1].levelno == logging.INFO  # the user's choice, not an error
    assert agent.history == ()


def test_traceback_is_attached_only_when_debug_is_enabled(caplog: pytest.LogCaptureFixture) -> None:
    def failing_agent() -> Agent:
        return Agent(FakeLLM([LLMError("boom")]), ToolRegistry())

    with caplog.at_level(logging.INFO, logger="assistant"):
        with pytest.raises(LLMError):
            failing_agent().run("hi")
    info_failure = [r for r in _agent_records(caplog) if r.levelno == logging.ERROR][0]
    assert not info_failure.exc_info  # exc_info=False: no traceback attached
    assert "Traceback" not in caplog.text

    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(LLMError):
            failing_agent().run("hi")
    debug_failure = [r for r in _agent_records(caplog) if r.levelno == logging.ERROR][0]
    assert debug_failure.exc_info is not None
    assert "Traceback" in caplog.text


# --- summarize_arguments (spec scenario 3) -------------------------------------------------------


def test_summarize_arguments_spec_example_and_scalar_variants() -> None:
    assert summarize_arguments({"expression": "(1234 * 5678) / 12"}) == (
        "expression='(1234 * 5678) / 12'"
    )
    assert summarize_arguments({}) == ""
    assert summarize_arguments({"a": 1, "b": None, "c": True, "d": 2.5}) == (
        "a=1, b=None, c=True, d=2.5"
    )
    assert summarize_arguments({"a": {"b": [1, 2.5, None]}}) == "a={'b': [1, 2.5, None]}"


def test_summarize_arguments_cap_boundary() -> None:
    arguments = {"a": "bcdef"}  # summary "a='bcdef'" is 9 characters
    assert summarize_arguments(arguments, max_chars=9) == "a='bcdef'"
    cut = summarize_arguments(arguments, max_chars=8)
    assert cut == "a='bc..." and len(cut) == 8
    for max_chars in (0, 1, 2, 3):
        assert len(summarize_arguments(arguments, max_chars=max_chars)) <= max_chars
    assert summarize_arguments(arguments, max_chars=0) == ""


def test_summarize_arguments_many_keys_stay_under_the_total_cap() -> None:
    arguments = {f"key{i}": "v" * 30 for i in range(20)}

    summary = summarize_arguments(arguments)

    assert len(summary) == MAX_ARG_SUMMARY_CHARS
    assert summary.endswith("...")
    assert summary.startswith("key0='vvvv")


def test_summarize_arguments_survives_hostile_values() -> None:
    class BadRepr:
        def __repr__(self) -> str:
            raise ValueError("no repr for you")

    deep: dict[str, Any] = {}
    cursor = deep
    for _ in range(5000):  # deeper than the interpreter's recursion limit
        nxt: dict[str, Any] = {}
        cursor["k"] = nxt
        cursor = nxt

    assert summarize_arguments({"x": BadRepr()}) == "x=<unrepresentable>"
    assert summarize_arguments({"deep": deep}) == "deep=<unrepresentable>"
    huge = summarize_arguments({"q": "x" * 10_000_000})
    assert len(huge) <= MAX_ARG_SUMMARY_CHARS and huge.endswith("...")


def test_summarize_arguments_handles_a_non_mapping_and_odd_keys() -> None:
    assert summarize_arguments(["a", "b"]) == "<list>"  # type: ignore[arg-type]
    assert summarize_arguments({1: "x"}) == "1='x'"  # type: ignore[dict-item]
    assert summarize_arguments({("a", 1): 2}) == "('a', 1)=2"  # type: ignore[dict-item]
    long_key = summarize_arguments({"k" * 100: 1})
    assert long_key == "k" * 37 + "...=1"


def test_summarize_arguments_never_emits_a_raw_control_character() -> None:
    summary = summarize_arguments({"a\nb": "x\ny" + ESC + "[2J" + RLO, ESC + "[2J": 1})

    assert summary.isprintable()
    assert "\\n" in summary and "\\x1b" in summary and "\\u202e" in summary


# --- what must never be logged (spec scenarios 4 and 5) ----------------------------------------


def test_prompt_tool_output_arguments_and_error_text_never_reach_a_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    prompt = "PROMPT_" + "P" * 5000
    output = "OUTPUT_" + "O" * 5000
    argument = "ARG_" + "A" * 5000
    error_text = "ERR_" + "E" * 5000

    def tool(text: str) -> str:
        if text.startswith("ARG_"):
            raise ToolExecutionError(error_text)
        return output

    llm = FakeLLM(
        [
            tool_response(
                tool_request("echo", {"text": argument}, id="c1"),
                tool_request("echo", {"text": "ok"}, id="c2"),
            ),
            text_response("final"),
        ]
    )
    agent = Agent(llm, _echo_registry(tool))

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run(prompt)

    records = _agent_records(caplog)
    assert len(records) >= 6  # positive control: the run really was logged
    texts = (
        [r.getMessage() for r in records]
        + [r.exc_text or "" for r in records]
        + [str(r.args) for r in records]
    )
    for text in texts:
        assert "PROMPT_" not in text
        assert "OUTPUT_" not in text
        assert (
            "P" * 50 not in text and "O" * 50 not in text and "E" * 200 not in text
        )  # the error text is capped, not dropped
        assert "A" * 100 not in text
        assert len(text) < 400
    assert any(m.startswith("tool_error name=echo error=ToolExecutionError: ERR_") for m in texts)
    assert any("args=text='ARG_" in m and m.count("...") >= 1 for m in texts)


def _groq_tool_call_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "web_search",
                                    "arguments": '{"query": "python"}',
                                },
                            }
                        ],
                    }
                }
            ]
        },
    )


def _groq_text_response() -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]}
    )


def _run_real_clients(
    groq: Callable[[httpx.Request, int], httpx.Response],
    tavily: Callable[[httpx.Request], httpx.Response],
    caplog: pytest.LogCaptureFixture,
) -> tuple[str | None, BaseException | None]:
    """Run the agent with the real GroqClient and web_search over mock transports, at DEBUG."""
    calls = 0

    def groq_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return groq(request, calls)

    settings = Settings(model_name="test-model", api_key=FAKE_KEY, search_api_key=FAKE_KEY)
    result: str | None = None
    error: BaseException | None = None
    with (
        httpx.Client(transport=httpx.MockTransport(groq_handler)) as llm_http,
        httpx.Client(transport=httpx.MockTransport(tavily)) as search_http,
    ):
        registry = ToolRegistry()
        registry.register(
            WEB_SEARCH_SCHEMA, make_web_search(search_http, api_key=FAKE_KEY, timeout_s=5.0)
        )
        agent = Agent(GroqClient(settings, http=llm_http), registry)
        with caplog.at_level(logging.DEBUG, logger="assistant"):
            try:
                result = agent.run("search python")
            except Exception as exc:
                error = exc
    return result, error


def _tavily_ok(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200, json={"results": [{"title": "Python", "url": "https://python.org", "content": "lang"}]}
    )


def _assert_key_absent(caplog: pytest.LogCaptureFixture) -> None:
    assert FAKE_KEY not in caplog.text  # the formatted output, including any traceback
    for record in caplog.records:
        assert FAKE_KEY not in record.getMessage()
        assert FAKE_KEY not in (record.exc_text or "")
        assert FAKE_KEY not in str(record.args)


def test_key_never_logged_on_a_successful_run_with_the_real_clients(
    caplog: pytest.LogCaptureFixture,
) -> None:
    seen: dict[str, str | None] = {}

    def groq(request: httpx.Request, call: int) -> httpx.Response:
        seen["groq"] = request.headers.get("Authorization")
        return _groq_tool_call_response() if call == 1 else _groq_text_response()

    def tavily(request: httpx.Request) -> httpx.Response:
        seen["tavily"] = request.headers.get("Authorization")
        return _tavily_ok(request)

    result, error = _run_real_clients(groq, tavily, caplog)

    assert (result, error) == ("ok", None)
    # positive controls: the key really travelled to both services, and the run was logged
    assert seen == {"groq": f"Bearer {FAKE_KEY}", "tavily": f"Bearer {FAKE_KEY}"}
    assert any(m.startswith("tool_call name=web_search") for m in _agent_messages(caplog))
    _assert_key_absent(caplog)


def test_key_never_logged_when_the_search_service_rejects_it_and_echoes_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def groq(_request: httpx.Request, call: int) -> httpx.Response:
        return _groq_tool_call_response() if call == 1 else _groq_text_response()

    def tavily(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": {"error": f"bad key {FAKE_KEY}"}})

    result, error = _run_real_clients(groq, tavily, caplog)

    assert (result, error) == ("ok", None)
    assert any(m.startswith("tool_error name=web_search") for m in _agent_messages(caplog))
    _assert_key_absent(caplog)


def test_key_never_logged_in_the_debug_traceback_after_a_transport_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def groq(_request: httpx.Request, _call: int) -> httpx.Response:
        raise httpx.ConnectError("refused")

    result, error = _run_real_clients(groq, _tavily_ok, caplog)

    assert result is None and isinstance(error, LLMError)
    assert "Traceback" in caplog.text  # positive control: the DEBUG traceback is in the output
    _assert_key_absent(caplog)


def test_key_never_logged_when_the_model_api_rejects_it_and_echoes_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def groq(_request: httpx.Request, _call: int) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"Invalid API key {FAKE_KEY}"}})

    result, error = _run_real_clients(groq, _tavily_ok, caplog)

    assert result is None and isinstance(error, LLMError)
    assert "Traceback" in caplog.text
    _assert_key_absent(caplog)


def test_key_never_logged_when_the_model_api_fails_with_a_server_error_that_echoes_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    seen: dict[str, str | None] = {}

    def groq(request: httpx.Request, _call: int) -> httpx.Response:
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(500, text=f"upstream exploded for key {FAKE_KEY}")

    result, error = _run_real_clients(groq, _tavily_ok, caplog)

    assert result is None and isinstance(error, LLMError)
    assert seen["auth"] == f"Bearer {FAKE_KEY}"  # positive control: the key did travel
    assert "Traceback" in caplog.text
    _assert_key_absent(caplog)


def test_key_never_logged_in_the_debug_traceback_after_a_timeout(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def groq(request: httpx.Request, _call: int) -> httpx.Response:
        raise httpx.ReadTimeout("read timed out", request=request)

    result, error = _run_real_clients(groq, _tavily_ok, caplog)

    assert result is None and isinstance(error, LLMError)
    assert "Traceback" in caplog.text
    _assert_key_absent(caplog)


# --- hostile text from the model: log lines stay on one line ------------------------------------

HOSTILE_NAMES = [
    pytest.param("bad\nname\r\n" + "x" * 200, id="newlines"),
    pytest.param("echo\n", id="trailing newline"),
    pytest.param(ESC + "[2J" + ESC + "[31mred", id="ansi escape"),
    pytest.param("x" * 10_000, id="huge"),
    pytest.param("two words", id="space"),
    pytest.param("", id="empty"),
    pytest.param("a" + RLO + "b", id="bidi override"),
]


@pytest.mark.parametrize("name", HOSTILE_NAMES)
def test_hostile_tool_names_log_on_one_bounded_line(
    name: str, caplog: pytest.LogCaptureFixture
) -> None:
    llm = FakeLLM([tool_response(tool_request(name, {"a": 1})), text_response("done")])
    agent = Agent(llm, ToolRegistry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("hi")

    messages = _agent_messages(caplog)
    assert len([m for m in messages if m.startswith("tool_call ")]) == 1
    assert len([m for m in messages if m.startswith("tool_error ")]) == 1
    for message in messages:
        assert message.isprintable(), ascii(message)
        assert len(message) < 400


def test_a_non_string_tool_name_is_logged_as_its_type(caplog: pytest.LogCaptureFixture) -> None:
    request = ToolRequest(id="c1", name=123, arguments={})  # type: ignore[arg-type]
    agent = Agent(FakeLLM([tool_response(request), text_response("done")]), ToolRegistry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("hi")

    assert any(m.startswith("tool_call name=<int> ") for m in _agent_messages(caplog))
    assert any(m.startswith("tool_error name=<int> ") for m in _agent_messages(caplog))


def test_a_registered_name_with_a_trailing_newline_is_not_treated_as_safe(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeLLM([tool_response(tool_request("echo\n", {"text": "x"})), text_response("done")])
    agent = Agent(llm, _echo_registry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("hi")

    assert any(m.startswith("tool_call name='echo\\n' ") for m in _agent_messages(caplog))


def test_hostile_argument_keys_cannot_forge_log_lines(caplog: pytest.LogCaptureFixture) -> None:
    fake_line = "a\n2026-12-02 ERROR assistant.agent run_end iterations=1" + ESC + "[2J"
    llm = FakeLLM([tool_response(tool_request("echo", {fake_line: 1})), text_response("done")])
    agent = Agent(llm, _echo_registry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("hi")

    messages = _agent_messages(caplog)
    assert len([m for m in messages if m.startswith("tool_call ")]) == 1
    assert [m for m in messages if m.startswith("run_end")] == ["run_end iterations=2"]
    assert all(m.isprintable() and len(m) < 400 for m in messages)


def test_hostile_error_text_is_escaped_in_the_log_but_not_in_the_model_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw = "line1\nline2 " + ESC + "[2J" + RLO + "x"

    def tool(text: str) -> str:
        raise ToolExecutionError(raw)

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "x"})), text_response("done")])
    agent = Agent(llm, _echo_registry(tool))

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("go")

    (warning,) = [r.getMessage() for r in _agent_records(caplog) if r.levelno == logging.WARNING]
    assert warning.isprintable()
    assert "line1\\nline2 \\x1b[2J\\u202ex" in warning
    # The model still gets the original text: logging does not change behaviour.
    tool_message = agent.history[2]
    assert tool_message.tool_results[0].content == "Error: " + raw


def test_non_object_arguments_are_still_an_invalid_arguments_error_for_the_model(
    caplog: pytest.LogCaptureFixture,
) -> None:
    request = ToolRequest(id="c1", name="echo", arguments=["a"])  # type: ignore[arg-type]
    agent = Agent(FakeLLM([tool_response(request), text_response("done")]), _echo_registry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        assert agent.run("hi") == "done"

    assert agent.history[2].tool_results[0].content == (
        "Error: Invalid arguments for 'echo': expected a JSON object."
    )
    assert any("name=echo args=<list> " in m for m in _agent_messages(caplog))


# --- cost and failure safety ---------------------------------------------------------------------


def test_the_argument_summary_is_only_built_when_info_is_enabled(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls: list[object] = []

    def spy(arguments: object, *args: object, **kwargs: object) -> str:
        calls.append(arguments)
        return "spied"

    monkeypatch.setattr(agent_module, "summarize_arguments", spy)

    def run_once() -> None:
        llm = FakeLLM([tool_response(tool_request("echo", {"text": "x"})), text_response("ok")])
        Agent(llm, _echo_registry()).run("go")

    with caplog.at_level(logging.WARNING, logger="assistant"):
        run_once()
    assert calls == []

    with caplog.at_level(logging.INFO, logger="assistant"):
        run_once()
    assert calls == [{"text": "x"}]


class _ExplodingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        raise RuntimeError("handler failed")


def test_history_is_rolled_back_even_if_the_log_handler_raises() -> None:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"}))])
    agent = Agent(llm, _echo_registry(), max_iterations=1)
    handler = _ExplodingHandler(level=logging.ERROR)
    logger = logging.getLogger("assistant.agent")
    logger.addHandler(handler)
    try:
        with pytest.raises(RuntimeError, match="handler failed"):
            agent.run("loop")
    finally:
        logger.removeHandler(handler)

    assert agent.history == ()


# --- logging must not change behaviour (spec scenario 7) ----------------------------------------


def _build_success() -> Agent:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"})), text_response("answer")])
    return Agent(llm, _echo_registry())


def _build_tool_error() -> Agent:
    def boom(text: str) -> str:
        raise ToolExecutionError("kaboom")

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"})), text_response("handled")])
    return Agent(llm, _echo_registry(boom))


def _build_unknown_tool() -> Agent:
    llm = FakeLLM([tool_response(tool_request("nope", {})), text_response("handled")])
    return Agent(llm, ToolRegistry())


def _build_max_iterations() -> Agent:
    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"}))])
    return Agent(llm, _echo_registry(), max_iterations=1)


def _build_empty_reply() -> Agent:
    return Agent(FakeLLM([text_response("  ")]), ToolRegistry())


def _build_llm_error() -> Agent:
    return Agent(FakeLLM([LLMError("boom")]), ToolRegistry())


def _outcome(build: Callable[[], Agent]) -> tuple[Any, ...]:
    agent = build()
    try:
        result = agent.run("hi")
    except BaseException as exc:
        return ("raised", type(exc).__name__, str(exc), agent.history)
    return ("returned", result, agent.history)


@pytest.mark.parametrize(
    "build",
    [
        _build_success,
        _build_tool_error,
        _build_unknown_tool,
        _build_max_iterations,
        _build_empty_reply,
        _build_llm_error,
    ],
)
def test_results_exceptions_and_history_are_identical_with_logging_on_and_off(
    build: Callable[[], Agent], caplog: pytest.LogCaptureFixture
) -> None:
    logging.disable(logging.CRITICAL)
    try:
        disabled = _outcome(build)
    finally:
        logging.disable(logging.NOTSET)
    assert _agent_records(caplog) == []  # positive control: nothing was logged while disabled

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        enabled = _outcome(build)

    assert _agent_records(caplog)  # positive control: this time it was logged
    assert enabled == disabled


# --- failure safety: logging must not corrupt the history or hide an exception -----------------


def test_history_is_rolled_back_even_if_a_warning_handler_raises() -> None:
    def boom(text: str) -> str:
        raise ToolExecutionError("kaboom")

    llm = FakeLLM([tool_response(tool_request("echo", {"text": "1"})), text_response("never")])
    agent = Agent(llm, _echo_registry(boom))
    handler = _ExplodingHandler(level=logging.WARNING)
    logger = logging.getLogger("assistant.agent")
    logger.addHandler(handler)
    try:
        with pytest.raises(RuntimeError, match="handler failed"):
            agent.run("go")  # the tool_error WARNING raises inside the handler
    finally:
        logger.removeHandler(handler)

    assert agent.history == ()


class _RuntimeErrorRegistry(ToolRegistry):
    """A registry that breaks the contract (raises a non-ToolError), to test the loop's guard."""

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        raise RuntimeError("stub failure")


def test_a_non_tool_error_from_the_registry_logs_ok_false_then_run_failed_and_propagates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeLLM([tool_response(tool_request("any", {"a": 1}))])
    agent = Agent(llm, _RuntimeErrorRegistry())

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        with pytest.raises(RuntimeError, match="stub failure"):
            agent.run("go")

    records = _agent_records(caplog)
    messages = [r.getMessage() for r in records]
    assert len(messages) == 4
    assert re.fullmatch(r"tool_call name=any args=a=1 duration_ms=\d+ ok=False", messages[2])
    assert messages[3] == "run_failed error_type=RuntimeError"
    assert records[3].levelno == logging.ERROR  # an Exception, unlike Ctrl+C
    assert not any(m.startswith("tool_error") for m in messages)
    assert agent.history == ()


def test_summarize_arguments_never_raises_for_a_broken_mapping_or_key() -> None:
    class BrokenMapping(Mapping):  # type: ignore[type-arg]
        def __getitem__(self, key: object) -> object:
            raise KeyError(key)

        def __iter__(self):  # type: ignore[no-untyped-def]
            raise RuntimeError("cannot iterate")

        def __len__(self) -> int:
            return 1

    class BadKey:
        def __repr__(self) -> str:
            raise ValueError("no repr")

    assert summarize_arguments(BrokenMapping()) == "<unsummarizable>"
    assert summarize_arguments({BadKey(): 1}) == "<BadKey>=1"  # type: ignore[dict-item]


def test_error_summary_falls_back_to_the_class_name_when_str_fails() -> None:
    class WeirdError(ToolExecutionError):
        def __str__(self) -> str:
            raise ValueError("no str")

    assert agent_module._format_error_summary(WeirdError("x")) == "WeirdError"


def test_summary_escapes_control_characters_returned_by_a_custom_repr() -> None:
    class Sneaky:
        def __repr__(self) -> str:
            return "a\nb" + ESC + "[2J" + RLO

    summary = summarize_arguments({"k": Sneaky()})

    backslash = chr(92)
    assert summary == "k=a" + backslash + "nb" + backslash + "x1b[2J" + backslash + "u202e"
    assert summary.isprintable()
