"""Tests for the CLI entrypoint and default tool registry."""

from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import httpx
import pytest

from assistant import cli
from assistant.agent import Agent
from assistant.config import Settings
from assistant.errors import AssistantError, ConfigError, LLMError, MaxIterationsError
from assistant.tools import build_default_registry
from assistant.tools.calculator import MAX_EXPRESSION_LENGTH
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, text_response, tool_request, tool_response

SENTINEL_KEY = "sk-SENTINEL-123"


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read the developer's real `.env` or optional overrides."""
    monkeypatch.setattr("assistant.config.load_dotenv", lambda **_kwargs: False)
    for name in (
        "MODEL_NAME",
        "LLM_API_KEY",
        "MAX_ITERATIONS",
        "LLM_TIMEOUT_S",
        "TOOL_TIMEOUT_S",
        "MAX_RETRIES",
        "RETRY_BASE_DELAY_S",
        "MAX_TOOL_OUTPUT_CHARS",
        "SEARCH_API_KEY",  # a real key in the shell would add a third tool
        # a real httpx.Client reads these when it is built
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    """Undo what `cli.main` does to the root logger (pytest's own handlers are left alone)."""
    root = logging.getLogger()
    level = root.level
    yield
    for handler in root.handlers[:]:
        if type(handler) is logging.StreamHandler:  # exactly what basicConfig installs
            root.removeHandler(handler)
    root.setLevel(level)


@pytest.fixture
def valid_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide the two required settings."""
    monkeypatch.setenv("MODEL_NAME", "fake-model")
    monkeypatch.setenv("LLM_API_KEY", SENTINEL_KEY)


@pytest.fixture
def http_clients(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Client]:
    """Record every `httpx.Client` the CLI creates."""
    created: list[httpx.Client] = []
    real_client = httpx.Client

    def _spy_client(*args: object, **kwargs: object) -> httpx.Client:
        client = real_client(*args, **kwargs)  # type: ignore[arg-type]
        created.append(client)
        return client

    monkeypatch.setattr(cli.httpx, "Client", _spy_client)
    return created


class _ScriptedAgent(Agent):
    """Agent whose `run` returns or raises scripted outcomes in order."""

    def __init__(self, outcomes: Sequence[str | BaseException]) -> None:
        super().__init__(FakeLLM([]), ToolRegistry())
        self._outcomes = list(outcomes)
        self.questions: list[str] = []

    def run(self, user_input: str) -> str:
        self.questions.append(user_input)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _feed_input(monkeypatch: pytest.MonkeyPatch, lines: Sequence[str]) -> None:
    """Script `input()`; running out of lines behaves like EOF."""
    remaining = iter(lines)

    def _input(_prompt: str = "") -> str:
        try:
            return next(remaining)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", _input)


@pytest.mark.usefixtures("valid_env")
def test_one_shot_prints_answer_and_returns_zero(
    capsys: pytest.CaptureFixture[str], http_clients: list[httpx.Client]
) -> None:
    """One-shot mode prints the fake answer to stdout and returns 0."""
    fake_llm = FakeLLM([text_response("4")])

    def factory(settings: Settings) -> Agent:
        return Agent(fake_llm, ToolRegistry(), max_iterations=settings.max_iterations)

    code = cli.main(["what is 2+2"], agent_factory=factory)
    captured = capsys.readouterr()

    assert code == cli.EXIT_OK
    assert captured.out == "4\n"
    assert captured.err == ""
    assert http_clients == []  # an injected agent needs no HTTP client (deviation D2)


@pytest.mark.usefixtures("valid_env")
def test_chat_reuses_agent_across_turns_and_exits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Chat mode calls agent.run twice on the same agent and exits cleanly."""
    fake_llm = FakeLLM([text_response("first"), text_response("second")])
    agents: list[Agent] = []

    def factory(settings: Settings) -> Agent:
        agent = Agent(fake_llm, ToolRegistry(), max_iterations=settings.max_iterations)
        agents.append(agent)
        return agent

    _feed_input(monkeypatch, ["hello", "   ", "again", "EXIT"])

    code = cli.main([], agent_factory=factory)
    captured = capsys.readouterr()

    assert code == cli.EXIT_OK
    assert len(agents) == 1
    assert len(fake_llm.calls) == 2
    assert len(fake_llm.calls[1].messages) == 3  # user, assistant, user: the history carried over
    assert captured.out.splitlines() == ["first", "second"]


@pytest.mark.parametrize(
    ("exc", "expected_code"),
    [
        (ConfigError("bad config"), cli.EXIT_CONFIG),
        (MaxIterationsError(3), cli.EXIT_MAX_ITERATIONS),
        (LLMError("api down"), cli.EXIT_LLM),
        (AssistantError("general failure"), cli.EXIT_ERROR),
        (KeyboardInterrupt(), cli.EXIT_INTERRUPTED),
    ],
)
@pytest.mark.usefixtures("valid_env")
def test_one_shot_error_exit_codes(
    capsys: pytest.CaptureFixture[str], exc: BaseException, expected_code: int
) -> None:
    """One-shot mode maps errors to the documented exit codes and keeps stdout empty."""
    code = cli.main(["hi"], agent_factory=lambda _s: _ScriptedAgent([exc]))
    captured = capsys.readouterr()

    assert code == expected_code
    assert captured.out == ""
    expected_err = "Interrupted.\n" if isinstance(exc, KeyboardInterrupt) else f"Error: {exc}\n"
    assert captured.err == expected_err


@pytest.mark.parametrize(
    "exc",
    [MaxIterationsError(2), LLMError("api down"), AssistantError("general failure")],
)
@pytest.mark.usefixtures("valid_env")
def test_chat_continues_after_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], exc: AssistantError
) -> None:
    """Chat mode prints the error on turn 1 and still answers turn 2."""
    agent = _ScriptedAgent([exc, "recovered"])
    _feed_input(monkeypatch, ["q1", "q2", "quit"])

    code = cli.main([], agent_factory=lambda _s: agent)
    captured = capsys.readouterr()

    assert code == cli.EXIT_OK
    assert agent.questions == ["q1", "q2"]
    assert captured.err == f"Error: {exc}\n"
    assert captured.out == "recovered\n"


def test_chat_max_iterations_message_is_the_documented_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], valid_env: None
) -> None:
    """The MaxIterationsError text matches the spec's error table."""
    _feed_input(monkeypatch, ["q1"])
    cli.main([], agent_factory=lambda _s: _ScriptedAgent([MaxIterationsError(2)]))
    assert "Error: Stopped after 2 model calls without a final answer." in capsys.readouterr().err


@pytest.mark.usefixtures("valid_env")
def test_chat_ends_cleanly_on_eof(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """EOF (Ctrl+Z / Ctrl+D) ends the chat with exit code 0 and no output."""
    _feed_input(monkeypatch, [])

    code = cli.main([], agent_factory=lambda _s: _ScriptedAgent([]))
    captured = capsys.readouterr()

    assert code == cli.EXIT_OK
    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.usefixtures("valid_env")
def test_chat_keyboard_interrupt_at_prompt_returns_130(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ctrl+C at the prompt returns 130."""

    def _raise_interrupt(_prompt: str = "") -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", _raise_interrupt)

    code = cli.main([], agent_factory=lambda _s: _ScriptedAgent([]))

    assert code == cli.EXIT_INTERRUPTED
    assert capsys.readouterr().err == "Interrupted.\n"


@pytest.mark.usefixtures("valid_env")
def test_chat_keyboard_interrupt_during_a_run_returns_130(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ctrl+C while the agent is working returns 130."""
    _feed_input(monkeypatch, ["q1", "q2"])
    agent = _ScriptedAgent([KeyboardInterrupt(), "never reached"])

    code = cli.main([], agent_factory=lambda _s: agent)
    captured = capsys.readouterr()

    assert code == cli.EXIT_INTERRUPTED
    assert agent.questions == ["q1"]
    assert captured.out == ""
    assert captured.err == "Interrupted.\n"


@pytest.mark.parametrize("argv", [["hi"], []])
@pytest.mark.usefixtures("valid_env")
def test_config_error_from_agent_factory_exits_2(
    capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """A ConfigError while building the agent exits immediately, in both modes."""

    def factory(_s: Settings) -> Agent:
        raise ConfigError("bad provider config")

    code = cli.main(argv, agent_factory=factory)
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err == "Error: bad provider config\n"


@pytest.mark.parametrize("question", ["", "   "])
@pytest.mark.usefixtures("valid_env")
def test_blank_question_is_rejected_before_any_wiring(
    capsys: pytest.CaptureFixture[str], question: str
) -> None:
    """A blank one-shot question is a clean error, not a traceback from Agent.run."""
    built: list[Settings] = []

    def factory(settings: Settings) -> Agent:
        built.append(settings)
        return _ScriptedAgent([])

    code = cli.main([question], agent_factory=factory)
    captured = capsys.readouterr()

    assert code == cli.EXIT_ERROR
    assert built == []
    assert captured.out == ""
    assert captured.err == "Error: the question must not be blank.\n"


def test_default_logging_is_warning_to_stderr(
    capsys: pytest.CaptureFixture[str], valid_env: None
) -> None:
    """Without -v the root logger is WARNING, with the spec format, writing to stderr."""
    logging.getLogger().setLevel(logging.ERROR)  # make sure main, not the default, sets it

    cli.main(["hi"], agent_factory=lambda _s: _ScriptedAgent(["ok"]))
    capsys.readouterr()

    root = logging.getLogger()
    assert root.level == logging.WARNING
    assert len(root.handlers) == 1
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    assert handler.stream is sys.stderr
    assert handler.formatter is not None
    assert handler.formatter._fmt == "%(asctime)s %(levelname)s %(name)s %(message)s"


def test_verbose_flag_sets_debug_logging(valid_env: None) -> None:
    """-v and --verbose set the root logger to DEBUG."""
    for flag in ("-v", "--verbose"):
        logging.getLogger().setLevel(logging.ERROR)
        cli.main([flag, "hi"], agent_factory=lambda _s: _ScriptedAgent(["ok"]))
        assert logging.getLogger().level == logging.DEBUG


def test_missing_model_name_returns_config_error_without_leaking_the_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A config error exits 2 and neither stream contains the API key."""
    monkeypatch.setenv("LLM_API_KEY", SENTINEL_KEY)  # MODEL_NAME stays unset

    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err.startswith("Error: ")
    assert "MODEL_NAME" in captured.err
    assert SENTINEL_KEY not in captured.out + captured.err


def test_missing_api_key_returns_config_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With MODEL_NAME set but no key, main returns 2 and names the missing variable."""
    monkeypatch.setenv("MODEL_NAME", "fake-model")

    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err.startswith("Error: ")
    assert "LLM_API_KEY" in captured.err


@pytest.mark.usefixtures("valid_env")
def test_invalid_override_returns_config_error_without_leaking_the_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A config error raised after the key was read still never prints the key."""
    monkeypatch.setenv("MAX_ITERATIONS", "abc")

    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert "MAX_ITERATIONS" in captured.err
    assert SENTINEL_KEY not in captured.out + captured.err


def test_no_environment_at_all_returns_config_error(capsys: pytest.CaptureFixture[str]) -> None:
    """With nothing configured, main returns 2 and writes only to stderr."""
    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err.startswith("Error: ")


@pytest.mark.parametrize(
    ("search_api_key", "expected"),
    [
        (None, ["calculator", "get_weather"]),
        ("", ["calculator", "get_weather"]),
        ("tvly-test-456", ["calculator", "get_weather", "web_search"]),
    ],
)
def test_build_default_registry_names(search_api_key: str | None, expected: list[str]) -> None:
    """web_search is registered only when a search key is configured."""
    settings = Settings(
        model_name="fake-model", api_key=SENTINEL_KEY, search_api_key=search_api_key
    )
    with httpx.Client() as http:
        registry = build_default_registry(settings, http)
    assert registry.names() == expected
    assert "tvly-test-456" not in json.dumps([s.parameters for s in registry.schemas()])


def test_build_default_registry_fails_loudly_on_a_blank_search_key() -> None:
    """A blank key is normalised to None by load_settings; passed directly it is an error."""
    settings = Settings(model_name="fake-model", api_key=SENTINEL_KEY, search_api_key="   ")
    with httpx.Client() as http, pytest.raises(ConfigError, match="SEARCH_API_KEY"):
        build_default_registry(settings, http)


@pytest.mark.usefixtures("valid_env")
def test_search_key_in_the_environment_adds_web_search_through_main(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEARCH_API_KEY in the environment reaches the registry the CLI builds."""
    monkeypatch.setenv("SEARCH_API_KEY", "tvly-test-456")
    fake_llm = FakeLLM([text_response("done")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: fake_llm)

    assert cli.main(["hi"]) == cli.EXIT_OK
    assert [tool.name for tool in fake_llm.calls[0].tools] == [
        "calculator",
        "get_weather",
        "web_search",
    ]


@pytest.mark.usefixtures("valid_env")
def test_unusable_search_key_is_a_clean_config_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    http_clients: list[httpx.Client],
) -> None:
    """A search key that cannot be sent as a header exits 2 without echoing it."""
    monkeypatch.setenv("SEARCH_API_KEY", "tvly-…QWERTY")
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: FakeLLM([]))

    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err.startswith("Error: SEARCH_API_KEY")
    assert "QWERTY" not in captured.err
    assert http_clients[0].is_closed


@pytest.mark.usefixtures("valid_env")
def test_http_client_closed_after_main_returns(
    monkeypatch: pytest.MonkeyPatch, http_clients: list[httpx.Client]
) -> None:
    """The default HTTP client is closed when main returns."""
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: FakeLLM([text_response("done")]))

    code = cli.main(["hi"])

    assert code == cli.EXIT_OK
    assert len(http_clients) == 1
    assert http_clients[0].is_closed


@pytest.mark.usefixtures("valid_env")
def test_default_wiring_sends_the_default_tools_and_prints_the_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real `_build_agent` gives the model the calculator and weather schemas."""
    fake_llm = FakeLLM([text_response("done")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: fake_llm)

    code = cli.main(["hi"])

    assert code == cli.EXIT_OK
    assert capsys.readouterr().out == "done\n"
    assert {tool.name for tool in fake_llm.calls[0].tools} == {"calculator", "get_weather"}


@pytest.mark.usefixtures("valid_env")
def test_default_wiring_passes_max_iterations_to_the_agent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MAX_ITERATIONS from the environment reaches the Agent built by the CLI."""
    monkeypatch.setenv("MAX_ITERATIONS", "1")
    request = tool_request("calculator", {"expression": "1+1"})
    fake_llm = FakeLLM([tool_response(request), text_response("never reached")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: fake_llm)

    code = cli.main(["hi"])

    assert code == cli.EXIT_MAX_ITERATIONS
    assert len(fake_llm.calls) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    # Default verbosity (root level WARNING): the ERROR log line, then the CLI's own message.
    log_line, error_line = captured.err.splitlines()
    assert " ERROR assistant.agent run_failed error_type=MaxIterationsError" in log_line
    assert error_line == "Error: Stopped after 1 model calls without a final answer."


@pytest.mark.usefixtures("valid_env")
def test_default_wiring_passes_max_tool_output_chars_to_the_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MAX_TOOL_OUTPUT_CHARS from the environment reaches the Agent built by the CLI."""
    monkeypatch.setenv("MAX_TOOL_OUTPUT_CHARS", "100")
    # The calculator echoes a 150-digit integer back unchanged; this relies on that staying
    # under its expression-length and result-size limits.
    digits = 150
    assert digits <= MAX_EXPRESSION_LENGTH
    request = tool_request("calculator", {"expression": "9" * digits})
    fake_llm = FakeLLM([tool_response(request), text_response("done")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: fake_llm)

    code = cli.main(["hi"])

    assert code == cli.EXIT_OK
    content = fake_llm.calls[1].messages[-1].tool_results[0].content
    assert content == "9" * 100 + f"\n[truncated {digits - 100} characters]"


@pytest.mark.usefixtures("valid_env")
def test_http_client_closed_when_the_llm_client_cannot_be_built(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    http_clients: list[httpx.Client],
) -> None:
    """A ConfigError from build_llm_client exits 2 and still closes the HTTP client."""

    def _boom(_s: Settings) -> FakeLLM:
        raise ConfigError("bad key format")

    monkeypatch.setattr(cli, "build_llm_client", _boom)

    code = cli.main(["hi"])

    assert code == cli.EXIT_CONFIG
    assert capsys.readouterr().err == "Error: bad key format\n"
    assert len(http_clients) == 1
    assert http_clients[0].is_closed


@pytest.mark.usefixtures("valid_env")
def test_http_client_closed_when_an_unexpected_bug_propagates(
    monkeypatch: pytest.MonkeyPatch, http_clients: list[httpx.Client]
) -> None:
    """Unexpected exceptions are not swallowed, but the HTTP client is still closed."""
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: FakeLLM([RuntimeError("bug")]))

    with pytest.raises(RuntimeError, match="bug"):
        cli.main(["hi"])

    assert http_clients[0].is_closed


class _ClosableLLM(FakeLLM):
    """A scripted LLM that records `close()` calls, like the real clients."""

    closes = 0

    def close(self) -> None:
        self.closes += 1


@pytest.mark.usefixtures("valid_env")
def test_llm_client_closed_after_main_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The LLM client's connections are closed when main returns."""
    llm = _ClosableLLM([text_response("done")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: llm)

    assert cli.main(["hi"]) == cli.EXIT_OK
    assert llm.closes == 1


@pytest.mark.usefixtures("valid_env")
def test_llm_client_closed_when_the_tool_registry_cannot_be_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bad search key fails after the LLM client exists; it is still closed."""
    monkeypatch.setenv("SEARCH_API_KEY", "tvly-…QWERTY")
    llm = _ClosableLLM([])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: llm)

    assert cli.main(["hi"]) == cli.EXIT_CONFIG
    assert llm.closes == 1


@pytest.mark.usefixtures("valid_env")
def test_llm_client_closed_when_an_unexpected_bug_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unexpected exception is not swallowed, and the LLM client is still closed."""
    llm = _ClosableLLM([RuntimeError("bug")])
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: llm)

    with pytest.raises(RuntimeError, match="bug"):
        cli.main(["hi"])
    assert llm.closes == 1


@pytest.mark.usefixtures("valid_env")
def test_http_client_creation_failure_is_a_clean_config_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A bad proxy / SSL environment exits 2 with a fixed message that echoes nothing."""

    def _boom(*_args: object, **_kwargs: object) -> httpx.Client:
        raise ValueError("http://user:hunter2@proxy.invalid is not allowed")

    monkeypatch.setattr(cli.httpx, "Client", _boom)

    code = cli.main(["hi"])
    captured = capsys.readouterr()

    assert code == cli.EXIT_CONFIG
    assert captured.out == ""
    assert captured.err.startswith("Error: could not create the HTTP client")
    assert "hunter2" not in captured.err


@pytest.mark.usefixtures("valid_env")
def test_unencodable_answer_does_not_crash_on_a_narrow_console(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Redirected stdout on Windows can be cp1252; the answer is degraded, not lost."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", newline="\n"))

    code = cli.main(["hi"], agent_factory=lambda _s: _ScriptedAgent(["done → ok"]))
    sys.stdout.flush()

    assert code == cli.EXIT_OK
    assert raw.getvalue() == b"done ? ok\n"


def test_python_m_assistant_help_exits_zero() -> None:
    """python -m assistant --help exits 0, without relying on an editable install."""
    project_root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(project_root / "src")}
    result = subprocess.run(
        [sys.executable, "-m", "assistant", "--help"],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "usage: assistant" in result.stdout
    assert result.stderr == ""
