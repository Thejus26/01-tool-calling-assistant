# Research: Groq tool-use message format

## Output
`docs/tool-use-message-format.md`

## Research Scope
Groq's chat-completions API (OpenAI-compatible) as used by `GroqClient` in task 5.1 (`context/specs/real-llm-client.md`). The provider was chosen in decision D-1: Groq free tier, called directly with `httpx`, no SDK.

## Questions to answer (cite the official docs URL and the access date for every claim)
1. **Request shape**
   - Endpoint URL and HTTP method.
   - Auth header format.
   - How the system prompt, messages, tool schemas and model name are sent.
   - `tool_choice` options and the default when `tools` is present.
   - Whether `tools` may be empty or must be omitted.
   - Any `parallel_tool_calls` or `max_tokens` setting that matters.
2. **Response shape**
   - Where text and tool calls appear (`choices[0].message`).
   - `finish_reason` values.
   - Whether `content` is `null` when tool calls are present.
   - Whether tool-call arguments are a JSON **string** or an object.
   - Whether tool-call IDs are always returned.
3. **Tool results**
   - Message role and fields for returning results.
   - ID matching (`tool_call_id`).
   - One message per result and in what order.
   - Whether the assistant message with `tool_calls` must be echoed back verbatim.
   - Whether there is any error flag (if not, recommend a convention).
4. **Models**: which currently available **free-tier** models support tool use. Confirm or replace the proposed default `llama-3.3-70b-versatile`. Note any known tool-calling failures or caveats (for example malformed tool calls).
5. **Errors and limits**
   - HTTP status codes and the error body shape (`{"error": {...}}`).
   - How 400 `tool_use_failed` style errors look.
   - 429 rate-limit signalling (`retry-after`, `x-ratelimit-*` headers).
   - 5xx behavior.
   - Free-tier rate limits.
   - Recommended client timeouts.
6. **Minimal runnable example**: an `httpx` request and a full tool round trip (request, tool call, tool result, final answer) with real JSON bodies. Use a placeholder key, never a real one.

## Include
Exact JSON bodies for: a plain request, a response with two tool calls, and the follow-up request carrying both tool results.

## Sources
Official Groq documentation (console.groq.com/docs) only. If the docs do not state something, say "not documented" rather than assuming.

## Rules
Documentation only. Do not modify source code, create branches, or commit. No API keys anywhere in the output.
