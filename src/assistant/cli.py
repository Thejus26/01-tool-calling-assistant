"""Command-line interface for the tool-calling assistant."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Sequence

import httpx

from assistant.agent import Agent
from assistant.config import Settings, load_settings
from assistant.errors import AssistantError, ConfigError, LLMError, MaxIterationsError
from assistant.llm import LLMClient, build_llm_client
from assistant.tools import build_default_registry

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2
EXIT_LLM = 3
EXIT_MAX_ITERATIONS = 4
EXIT_INTERRUPTED = 130


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="assistant",
        description="Run the tool-calling assistant in one-shot or interactive chat mode.",
    )
    parser.add_argument(
        "question",
        nargs="?",
        help="Optional single question to answer and exit.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help=(
            "Log every model and tool call (and debug details) to stderr. "
            "Warnings and errors are always logged there."
        ),
    )
    return parser


def _make_streams_tolerant() -> None:
    """Replace unencodable characters instead of crashing on a narrow console code page."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="replace")


def _configure_logging(verbose: bool) -> None:
    """Configure root logging to stderr."""
    level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
        force=True,
    )


def _close_llm(llm: LLMClient | None) -> None:
    """Close the LLM client's HTTP connections when it has a `close()` method."""
    close = getattr(llm, "close", None)
    if callable(close):
        close()


def _build_agent(settings: Settings, http: httpx.Client, llm: LLMClient) -> Agent:
    """Wire the LLM client, default tool registry, and Agent from settings."""
    registry = build_default_registry(settings, http)
    return Agent(
        llm,
        registry,
        max_iterations=settings.max_iterations,
        max_tool_output_chars=settings.max_tool_output_chars,
    )


def _report(exc: AssistantError) -> int:
    """Print `Error: <message>` to stderr and return the matching exit code."""
    print(f"Error: {exc}", file=sys.stderr)
    if isinstance(exc, ConfigError):
        return EXIT_CONFIG
    if isinstance(exc, MaxIterationsError):
        return EXIT_MAX_ITERATIONS
    if isinstance(exc, LLMError):
        return EXIT_LLM
    return EXIT_ERROR


def _run_oneshot(agent: Agent, question: str) -> int:
    """Run a single question and return the process exit code."""
    try:
        answer = agent.run(question)
    except AssistantError as exc:
        return _report(exc)
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return EXIT_INTERRUPTED

    print(answer)
    return EXIT_OK


def _run_chat(agent: Agent) -> int:
    """Run an interactive REPL loop until exit, quit, EOF, or Ctrl+C."""
    while True:
        try:
            line = input("> ")
        except EOFError:
            return EXIT_OK
        except KeyboardInterrupt:
            print("Interrupted.", file=sys.stderr)
            return EXIT_INTERRUPTED

        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower() in {"exit", "quit"}:
            return EXIT_OK

        try:
            answer = agent.run(stripped)
        except AssistantError as exc:
            _report(exc)  # the agent rolled back its history, so the chat carries on
        except KeyboardInterrupt:
            print("Interrupted.", file=sys.stderr)
            return EXIT_INTERRUPTED
        else:
            print(answer)


def _run(agent: Agent, question: str | None) -> int:
    """Answer `question` once, or start the chat when there is none."""
    if question is not None:
        return _run_oneshot(agent, question)
    return _run_chat(agent)


def main(
    argv: Sequence[str] | None = None,
    *,
    agent_factory: Callable[[Settings], Agent] | None = None,
) -> int:
    """Entry point for the assistant CLI."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    _make_streams_tolerant()
    _configure_logging(args.verbose)

    if args.question is not None and not args.question.strip():
        print("Error: the question must not be blank.", file=sys.stderr)
        return EXIT_ERROR

    try:
        settings = load_settings()
    except ConfigError as exc:
        return _report(exc)

    if agent_factory is not None:
        try:
            agent = agent_factory(settings)
        except ConfigError as exc:
            return _report(exc)
        return _run(agent, args.question)

    try:
        http = httpx.Client(timeout=settings.tool_timeout_s)
    except (OSError, ValueError, ImportError, httpx.InvalidURL):
        # The underlying message can echo proxy credentials, so print a fixed one.
        print(
            "Error: could not create the HTTP client; check the proxy and SSL_CERT_FILE settings.",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    llm: LLMClient | None = None
    try:
        try:
            llm = build_llm_client(settings)
            agent = _build_agent(settings, http, llm)
        except ConfigError as exc:
            return _report(exc)
        return _run(agent, args.question)
    finally:
        _close_llm(llm)
        http.close()
