# Spec 5.1: Real LLM Client

- **Task**: 5.1 `real-llm-client` · Phase 5 Real LLM & CLI · ~2.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 2.1, 1.2, **decision D-1 (provider and model; must be made before starting)**
- **Branch**: `feature/real-llm-client`

## Goal
Implement `LLMClient` for the chosen provider so the loop built in Phase 4 can talk to a real model. This is the only module that knows a provider's wire format. Everything else stays provider-neutral.

## Prerequisite: research the wire format
Before coding, run `/research` with a prompt file `context/research/tool-use-message-format.md` and write the result to `docs/tool-use-message-format.md`. It must record, from the provider's **current official docs** (cite URL and date):
- request shape: how the system prompt, messages, tool schemas and model name are sent;
- response shape: how text and tool requests come back (and what identifies "the model wants a tool");
- how tool results must be sent back (message role/format, ID matching, error flag if any);
- HTTP status codes and error body shapes, rate-limit signalling, and timeouts.

The notes below describe the typical differences between providers so you know what to look for. **They are not verified facts; the research document is the source of truth.**
- Some providers return tool arguments as a JSON object, others as a JSON **string** that must be parsed.
- Some require tool results inside a user-role message with typed blocks; others use a separate `tool` role message per result.
- Some local servers do not return tool-call IDs; the client then generates stable IDs itself.

## Deliverables
1. `context/research/tool-use-message-format.md` (research prompt) and `docs/tool-use-message-format.md` (findings).
2. `src/assistant/llm.py` (modified): add `<Provider>Client` (name after the provider, e.g. `AnthropicClient`) and `build_llm_client(settings: Settings) -> LLMClient`.
3. `requirements.txt`: the provider SDK if you use one (pinned). **Alternative:** call the HTTP API directly with `httpx`. Record the choice under Deviations.
4. `tests/test_llm_client.py` (offline) and `tests/test_llm_live.py` (marked `live`).

## Key Signatures
```python
class <Provider>Client:                       # satisfies LLMClient
    def __init__(self, settings: Settings, *, http: httpx.Client | None = None) -> None: ...
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             *, system: str | None = None) -> LLMResponse: ...

def build_llm_client(settings: Settings) -> LLMClient: ...
```
Translation helpers (private, unit-tested directly):
```python
def _to_wire_messages(messages: Sequence[Message]) -> list[dict[str, Any]]: ...
def _to_wire_tools(tools: Sequence[ToolSchema]) -> list[dict[str, Any]]: ...
def _parse_response(payload: dict[str, Any]) -> LLMResponse: ...
```

## Behavior / Design Notes
- **Offline testability**: accept an injected `httpx.Client` (or an injected SDK client object). Tests supply a mock transport or fake object. Nothing in the default test run opens a socket.
- **Timeouts**: every request uses `settings.llm_timeout_s`.
- **Authentication**: the API key comes from `settings.api_key` and is placed only in the auth header. It must never appear in an exception message, a log line, or `repr`.
- **Error mapping** (`errors.py`):
  | Condition | Error |
  |---|---|
  | Timeout | `LLMTimeoutError` (retryable) |
  | Connection failure | `APIError(retryable=True)` |
  | HTTP 429 or 5xx | `APIError(status_code=..., retryable=True)` |
  | Other 4xx (400, 401, 403, 404) | `APIError(status_code=..., retryable=False)`, message includes the provider's error text with the key removed |
  | Body is not JSON or lacks the expected fields | `APIError("Unexpected response from the model API.", retryable=False)` |
- Parsing tool arguments: if the provider sends a JSON string, parse it; invalid JSON becomes an `LLMError` (not a crash). Arguments must be an object (`dict`); otherwise `LLMError`.
- `build_llm_client` returns the plain client now; 6.3 wraps it with retries.
- Keep this module under about 300 lines. If it grows, split into an `llm/` package and update [`../project-structure.md`](../project-structure.md).

## Errors
See the mapping table. Nothing in this module raises `ToolError`.

## Test Scenarios (Definition of Done)
Offline (mock transport, no network):
1. `_to_wire_tools` produces the provider's tool format from a `ToolSchema`.
2. `_to_wire_messages` for a full history (user, assistant with two tool requests, tool message with two results, assistant) matches the provider format exactly, with IDs preserved and results in order.
3. `_parse_response` returns text only, tool requests only, and text plus tool requests.
4. Request sent by `send` includes model name, system prompt, tools, and the auth header; assert the API key is in the header and **not** in the body.
5. HTTP 429 and 503 raise `APIError(retryable=True)`; 400 and 401 raise `APIError(retryable=False)`; a timeout raises `LLMTimeoutError`; a connection error raises `APIError(retryable=True)`.
6. Garbage body, missing fields, and invalid argument JSON raise `LLMError`/`APIError`, never `KeyError` or `JSONDecodeError`.
7. The fake API key never appears in any raised error message or in `repr(client)`.
8. `build_llm_client` returns an object that satisfies `LLMClient`.

Live (`@pytest.mark.live`, skipped by default, run manually with `pytest -m live`):
9. Send "Reply with the single word: pong" with no tools; the reply is non-empty text.
10. Send a prompt that should trigger the `calculator` schema; the response contains a tool request named `calculator` with an `expression` argument.

## Out of Scope
Streaming, retries (6.3), multiple providers at once, token or cost accounting.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| DEV-1 | `<Provider>Client`, provider chosen in D-1 | `GroqClient`, Groq free tier via `httpx` (no SDK, so `requirements.txt` is unchanged) | D-1 decision, 2026-12-01 |
| DEV-2 | `_to_wire_messages(messages)` | `_to_wire_messages(messages, system=None)` | Groq takes the system prompt as a `system`-role message |
| DEV-3 | Default model unspecified | `openai/gpt-oss-120b` in `.env.example` instead of the proposed `llama-3.3-70b-versatile` | The docs list `llama-3.3-70b-versatile` with a shutdown date (08/16/26) that has passed, and name `openai/gpt-oss-120b` as the replacement. Not yet confirmed by a live call |
| DEV-4 | Error results sent with an error flag "if any" | Error results are sent as `{"error": ..., "is_error": true}` JSON content; `name` is omitted from tool messages | Groq has no error flag, and that is the convention in its own examples. The docs conflict on whether `messages[].name` causes a 400, so it is left out. Matching is by `tool_call_id` |
| DEV-5 | Missing tool-call ID not mentioned for Groq | A missing `id` becomes `call_<index>`; missing, `null` or blank arguments become `{}` | The docs do not guarantee an `id`, and some models send empty or `null` arguments for no-argument tools |
| DEV-6 | `ConfigError` not mentioned | `GroqClient(...)` strips the key and raises `ConfigError` (never echoing it) when it is empty, non-ASCII, non-printable or contains whitespace | Fail early. A pasted smart quote would otherwise raise `UnicodeEncodeError` inside httpx, and a newline would be misreported as a retryable connection error |
| DEV-7 | Other 4xx are `retryable=False` | A 400 whose error body has a non-empty `failed_generation` is `retryable=True` (other statuses never are) | Groq's docs call it a transient model error worth retrying; 6.3 can then retry it. Note for 6.3: the client sends no temperature, so an identical retry may fail the same way |
| DEV-8 | `tool_choice: "auto"` in the brief | `tool_choice` is not sent | `auto` is Groq's documented default when tools are present |
| DEV-9 | Connection failure is `APIError(retryable=True)` | Only `httpx.TransportError` is retryable. `DecodingError` maps to the "Unexpected response" error and any other `httpx.HTTPError` to a non-retryable `APIError`. Anything that stops the request body being encoded (un-serializable or NaN/Infinity tool arguments, over-deep nesting) raises `LLMError`, and NaN/Infinity in tool arguments from the model is rejected when parsing the reply. Response bodies nested too deeply to decode are treated as not JSON. `GroqClient()` raises `ConfigError` when httpx cannot build its client from `SSL_CERT_FILE` or the proxy variables | Corrupt bodies and bad schemas are not transient. Transport errors are raised outside the `except` block so the key-bearing httpx request is never attached as `__context__` |
