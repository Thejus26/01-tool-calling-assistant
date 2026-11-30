# Python Coding Standards, Linting & Error Architecture

> The condensed, agent-loaded version of these rules is `.claude/rules/python-standards.md` (mirrored in `.agents/rules/`). Keep the two in agreement.

## 1. Core Engineering Philosophy

This project builds a tool-calling agent loop by hand, to understand what agent frameworks do. The code must be small, readable, and safe, because a model decides which tools run and with what arguments.

1. **Bounded and predictable**: the loop always ends, either on a final answer or on a clear `MaxIterationsError`.
2. **Safe by default**: model-controlled input is untrusted. It is validated before use and never reaches `eval`, `exec` or a shell.
3. **Explicit errors**: a small exception hierarchy, no silent failures, and tool errors reported back to the model instead of crashing the loop.
4. **Observable**: structured `logging` of tool calls and latency, with no secrets in logs.
5. **Testable offline**: the LLM sits behind a thin client that tests can replace with a scripted fake.

```mermaid
flowchart TD
    subgraph Guidelines ["Engineering Guidelines"]
        direction TB
        Fmt["Formatting (ruff format)<br/>- 100 char max width<br/>- 4-space indent"]
        Lint["Linting (ruff check)<br/>- E, F, I, B, UP, S, T20"]
        Types["Typing (mypy --strict on src/)"]
        Err["Error Hierarchy<br/>- AssistantError and subclasses"]
        Safe["Tool Safety<br/>- no eval/exec/shell on model input<br/>- schema-validated arguments"]
    end
    Fmt --> Gate["Quality gates:<br/>pytest, ruff, mypy"]
    Lint --> Gate
    Types --> Gate
    Err --> Gate
    Safe --> Gate
```

---

## 2. Formatting & Style (`ruff`)

- Line length 100, 4-space indent, double quotes (ruff format defaults).
- Type hints on every function signature. Use `X | None` instead of `Optional[X]`, and built-in generics (`list[str]`, `dict[str, Any]`).
- Docstrings on public modules, classes and functions. A one-line summary is enough.
- Prefer `pathlib.Path`, f-strings, `dataclasses` or `pydantic` models for structured data.
- No mutable default arguments, no wildcard imports, no `global` state for configuration.

### 2.1 Import Grouping
Separated by blank lines (ruff's `I` rule enforces this):

```python
# 1. Standard library
import json
import logging
from dataclasses import dataclass

# 2. Third-party
import httpx
from dotenv import load_dotenv

# 3. Local package
from assistant.errors import ToolError
from assistant.tools.registry import ToolRegistry
```

---

## 3. Forbidden Patterns

1. **No dynamic code execution on model input**: `eval`, `exec`, `compile`, `__import__`, `os.system`, `os.popen`, `subprocess(..., shell=True)`, `pickle.loads`, `yaml.load`. The calculator tool uses an `ast`-based evaluator that allows only numbers and arithmetic operators.
2. **No bare or silent exception handlers**: `except:` and `except Exception: pass` are forbidden. Catch the narrowest exception, then log with context or re-raise.
3. **No unbounded loops or waits**: the agent loop has `MAX_ITERATIONS`; every HTTP call has a timeout.
4. **No `print()` or `breakpoint()` in library code**: only `cli.py` prints.
5. **No secrets in code, logs, tests, or commits.**

---

## 4. Error Architecture

```mermaid
flowchart TD
    Base["AssistantError (base)"]
    Base --> ToolErr["ToolError<br/>- UnknownToolError<br/>- InvalidArgumentsError<br/>- ToolExecutionError"]
    Base --> LLMErr["LLMError<br/>- APIError / RateLimitError<br/>- TimeoutError"]
    Base --> LoopErr["MaxIterationsError"]
    Base --> CfgErr["ConfigError (missing API key, bad env)"]
```

- **Inside the loop**: `ToolError` subclasses are caught at the dispatch boundary and returned to the model as the tool result (`"Error: unknown tool 'x'"`), so the model can recover.
- **Escaping the loop**: `LLMError`, `MaxIterationsError` and `ConfigError` propagate to `cli.py`, which prints a clear message and exits non-zero.
- Chain causes with `raise ToolExecutionError(...) from exc` so tracebacks stay useful.

```python
class AssistantError(Exception):
    """Base class for all assistant errors."""


class ToolError(AssistantError):
    """A tool could not be found, validated, or executed."""
```

---

## 5. Agent-Loop Invariants

1. **Bounded**: hitting `MAX_ITERATIONS` raises `MaxIterationsError`.
2. **Stops on a final answer**: a model reply with no tool request ends the loop.
3. **Valid history**: the assistant turn that contains the tool request is appended first, then one tool result per request (matching IDs, same order), all before the next model call.
4. **All requests handled**: if the model asks for several tools in one turn, every one is executed and answered.
5. **Validated arguments**: arguments are parsed and checked against the tool's JSON schema before the tool runs.
6. **Tool output is data**: tool results are returned as text for the model to read. Never execute them.

---

## 6. Logging Standards

```python
logger = logging.getLogger(__name__)
logger.info("tool_call name=%s duration_ms=%.0f ok=%s", name, elapsed_ms, ok)
```

- `DEBUG`: full request/response shapes (never with keys or headers).
- `INFO`: each loop iteration, each tool call (name, argument summary, latency).
- `WARNING`: tool failures returned to the model, retries.
- `ERROR`: API failures and unrecoverable states.
- Configure logging once, in `cli.py`. Libraries only create loggers.

---

## 7. Secrets & Privacy

1. API keys are read from the environment (`python-dotenv` loads `.env`). Missing keys raise `ConfigError` with a helpful message that does not echo the value.
2. `.env` is in `.gitignore`; `.env.example` holds placeholders.
3. Never log request headers, API keys, or full prompts that may contain personal data.

---

## 8. Testing Standards

- pytest, one test module per source module, files named `tests/test_<module>.py`.
- A `FakeLLM` returns scripted responses (a final answer, or a tool request followed by a final answer). No real API in the default run; live smoke tests use `@pytest.mark.live`.
- Required scenarios:
  1. direct answer (no tool)
  2. single tool call, then answer
  3. several tool calls in a row, and several in one turn
  4. tool raises an exception
  5. unknown tool name
  6. malformed or schema-invalid arguments
  7. `MAX_ITERATIONS` reached
  8. API error or timeout
  9. message history stays valid (every request has a matching result)
- Tool tests cover the tool alone: normal input, edge cases, and hostile input (for the calculator: `__import__('os')`, huge exponents, division by zero).

---

## 9. Cross-Document References

- **Environment & Quality Gates**: [`code-build.md`](code-build.md)
- **Layout & Module Boundaries**: [`project-structure.md`](project-structure.md)
- **Scope & Goals**: [`project-overview.md`](project-overview.md)
- **Working Agreement**: [`ai-interaction.md`](ai-interaction.md)
