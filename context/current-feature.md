# Current Feature: real-llm-client

## Status
In Progress

## Goals
Task 5.1 · Spec: [`specs/real-llm-client.md`](specs/real-llm-client.md) · Branch: `feature/real-llm-client`

**Decision D-1 (made 2026-12-01):** provider is **Groq** (free tier), called directly with `httpx` (no SDK; `httpx` is already a runtime dependency). Groq exposes an OpenAI-compatible chat-completions API. Proposed default model: `llama-3.3-70b-versatile`. Both the model name and every wire-format detail below are **unverified until the research step confirms them** against Groq's current official docs.

### Deliverables
1. Research (do first): `context/research/tool-use-message-format.md` (prompt) and `docs/tool-use-message-format.md` (findings, with URL and date), via `/research`. It must confirm for Groq:
   - request shape (endpoint, auth header, system prompt, messages, tools, `tool_choice`, model name);
   - response shape (text, tool calls, `finish_reason`, whether arguments are a JSON string);
   - how tool results are sent back (role, `tool_call_id` matching, any error flag);
   - HTTP status codes, error body shape, rate-limit headers (429, `retry-after`), timeouts;
   - which free models support tool use (to confirm or replace the default model).
2. `src/assistant/llm.py` (modified): add `GroqClient`, `build_llm_client`, and the private translation helpers. Keep under about 300 lines, otherwise split into an `llm/` package and update `context/project-structure.md`.
3. `tests/test_llm_client.py` (offline, `httpx.MockTransport`) and `tests/test_llm_live.py` (`@pytest.mark.live`, skipped by default).
4. `.env.example`: set `MODEL_NAME` to the chosen default and note that `API_KEY` is the Groq key. `requirements.txt`: no change expected (record under Deviations).
5. Fill in the spec's Deviations table, and update the `D-1` row in `context/specs/spec-roadmap.md`.

### Key Signatures
Existing (do not change):
```python
# src/assistant/llm.py
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

# src/assistant/models.py (frozen dataclasses)
ToolSchema(name: str, description: str, parameters: dict[str, Any])
ToolRequest(id: str, name: str, arguments: dict[str, Any])
ToolResult(tool_request_id: str, content: str, is_error: bool = False)
Message(role: "user"|"assistant"|"tool", content: str = "",
        tool_requests: tuple[ToolRequest, ...] = (), tool_results: tuple[ToolResult, ...] = ())
LLMResponse(text: str = "", tool_requests: tuple[ToolRequest, ...] = ())  # .has_tool_requests

# src/assistant/config.py
Settings(model_name: str, api_key: str | None = field(repr=False), max_iterations: int = 10,
         llm_timeout_s: float = 30.0, tool_timeout_s: float = 10.0)

# src/assistant/errors.py
LLMError(AssistantError)            # .retryable: bool = False
APIError(LLMError)(message, *, status_code: int | None = None, retryable: bool = False)
LLMTimeoutError(LLMError)           # retryable = True
```
To add:
```python
class GroqClient:                         # satisfies LLMClient
    def __init__(self, settings: Settings, *, http: httpx.Client | None = None) -> None: ...
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

def build_llm_client(settings: Settings) -> LLMClient: ...

def _to_wire_messages(messages: Sequence[Message], system: str | None = None) -> list[dict[str, Any]]: ...
def _to_wire_tools(tools: Sequence[ToolSchema]) -> list[dict[str, Any]]: ...
def _parse_response(payload: dict[str, Any]) -> LLMResponse: ...
```
(The spec shows `_to_wire_messages(messages)`. Groq uses a `system`-role message, so a `system` parameter is added there. Record under Deviations if kept.)

### Errors
| Condition | Raised | Surfaced to |
|---|---|---|
| Request timeout (`httpx.TimeoutException`) | `LLMTimeoutError` | `agent.run_turn` wraps and rolls back history; CLI shows it |
| Connection failure (`httpx.TransportError`) | `APIError(retryable=True)` | same |
| HTTP 429 or 5xx | `APIError(status_code=..., retryable=True)` | same; 6.3 retries it |
| Other 4xx (400, 401, 403, 404) | `APIError(status_code=..., retryable=False)`, provider error text with the key removed | same |
| Non-JSON body or missing expected fields | `APIError("Unexpected response from the model API.", retryable=False)` | same |
| Tool arguments not valid JSON or not an object | `LLMError` (not retryable) | same |

Nothing in this module raises `ToolError`. No `KeyError` or `JSONDecodeError` may escape.

### Expected Wire Format (UNVERIFIED, from the OpenAI-compatible API; the research doc overrides this)
- `POST https://api.groq.com/openai/v1/chat/completions`, header `Authorization: Bearer <api_key>`.
- Body: `{"model", "messages", "tools": [{"type": "function", "function": {"name", "description", "parameters"}}], "tool_choice": "auto"}`. Omit `tools` when the list is empty.
- System prompt: first message `{"role": "system", "content": ...}`.
- Assistant with tool requests: `{"role": "assistant", "content": <text or null>, "tool_calls": [{"id", "type": "function", "function": {"name", "arguments": "<JSON string>"}}]}`.
- Tool results: one `{"role": "tool", "tool_call_id", "content"}` message **per result**, in order (our single `tool` Message with N results expands to N wire messages). There is probably no error flag, so a result with `is_error=True` is sent as `Error: <content>`.
- Reply: `choices[0].message.content` and `choices[0].message.tool_calls`. Arguments are a JSON string that must be parsed.

### Test Scenarios (Definition of Done)
Offline (`httpx.MockTransport`, no network):
1. `_to_wire_tools` maps a `ToolSchema` to the provider tool format.
2. `_to_wire_messages` on a full history (user, assistant with two tool requests, tool message with two results, assistant) matches the wire format exactly, with IDs preserved and results in order. Include the `is_error=True` case.
3. `_parse_response`: text only, tool requests only, text plus tool requests.
4. `send` request includes model name, system prompt, tools and the auth header. The API key is in the header and **not** in the body.
5. HTTP 429 and 503 give `APIError(retryable=True)`. 400 and 401 give `APIError(retryable=False)`. A timeout gives `LLMTimeoutError`. A connection error gives `APIError(retryable=True)`.
6. Garbage body, missing fields, and invalid or non-object argument JSON raise `LLMError`/`APIError`, never `KeyError` or `JSONDecodeError`.
7. The fake API key never appears in any raised error message or in `repr(client)`.
8. `build_llm_client` returns an object that satisfies `LLMClient`.

Live (`@pytest.mark.live`, skipped by default, run manually with `pytest -m live`, needs a real Groq key in `.env`):
9. "Reply with the single word: pong" with no tools returns non-empty text.
10. A prompt that should trigger the `calculator` schema returns a tool request named `calculator` with an `expression` argument.

## Notes
- **Import direction**: `llm.py` imports `models`, `errors`, `config`. Nothing imports `llm.py` provider details except `build_llm_client` callers (the CLI in 5.2). `agent.py` keeps depending only on the `LLMClient` protocol.
- **Timeouts**: every request passes `timeout=settings.llm_timeout_s` (default 30.0 s). Injected clients must not bypass it.
- **Secrets**: `settings.api_key` goes only in the `Authorization` header. Never in an exception message, log line, body, or `repr`. Scrub the key from provider error text before putting it in `APIError`. Log only status, latency and model name. Never log request or response bodies.
- **Missing key**: `GroqClient.__init__` should raise `ConfigError` (or the existing mechanism) if `settings.api_key` is `None`. Confirm how `load_settings` signals a required key before deciding.
- **Out of scope**: streaming, retries (6.3), multiple providers, token or cost accounting, rate-limit backoff beyond marking `retryable=True`.
- **Tests never call a real LLM** in the default run. The live tests are the only exception and are skipped unless `-m live`. Register the `live` marker in `pyproject.toml` if it is not already there, and make sure `-m "not live"` is the default.
- **Verification**: `.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`.
- **Research result (2026-12-01)**: `docs/tool-use-message-format.md`. `llama-3.3-70b-versatile` is past its documented shutdown date, so the default is now `openai/gpt-oss-120b` (supports tool use, but not parallel tool calls). Free-tier limits are not documented. The Developer-plan table shows 8K tokens per minute for this model, which is tight for an agent loop that resends its history.
- **Implementation status**: `GroqClient`, `build_llm_client`, the helpers and the offline tests are written. The review fixes from both rounds (W1 to W13, L11 to L13) are applied (405 passed, 4 live deselected, ruff and mypy clean; `llm.py` is 295 lines, close to the 300 cap, so split into an `llm/` package if it grows). Deferred: S1 to S10 and L14 move to 5.2, 6.2 and 6.3. Remaining: a manual `pytest -m live` run with a real key and a valid `MODEL_NAME`, to confirm the model name, the `name`-field question and the second-request round trip.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
- **weather-tool** (task 3.3, 2026-12-01): `src/assistant/tools/weather.py` (`SCHEMA`, `make_weather_tool`, Open-Meteo geocoding + forecast lookup with `httpx.MockTransport` support and `ToolExecutionError` handling) and `tests/test_weather.py`. Merged as `da9bf66`.
- **agent-loop-core** (task 4.1, 2026-12-01): `src/assistant/agent.py` (`TurnResult`, `run_turn` synchronous loop with `DEFAULT_MAX_ITERATIONS` bound and `MaxIterationsError`) and `tests/test_agent_core.py`. Merged as `30832ea`.
- **tool-dispatch-in-loop** (task 4.2, 2026-12-01): wired `ToolRegistry` dispatch into `run_turn` (per-request `ToolResult` with error isolation, `tools=registry.schemas()`, `on_tool_call` hook, `history` updates), added `FakeRegistry` in `tests/fakes.py`, updated `tests/test_agent_core.py`, and added `tests/test_agent_dispatch.py`. Merged as `e02f9e3`.
- **loop-guards-and-errors** (task 4.3, 2026-12-01): added input validation, `max_iterations` validation, history rollback on failure, and `LLMError` wrapping in `src/assistant/agent.py`, plus `tests/test_agent_guards.py`. Merged as `31f13d3`.
