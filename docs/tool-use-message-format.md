# Groq tool-use message format

Research for `GroqClient` (task 5.1, `context/specs/real-llm-client.md`, decision D-1).
Scope: Groq chat-completions API, called directly with `httpx`.
Every source was fetched on **2026-12-01** (access date). Sources are official Groq docs only.
"not documented" means the Groq docs pages listed below were silent. It does not mean the API lacks the behavior.

Convention for citations: `[S1]` etc. are defined here, each accessed 2026-12-01.

| Tag | URL |
|---|---|
| S1 | https://console.groq.com/docs/tool-use |
| S2 | https://console.groq.com/docs/tool-use/local-tool-calling |
| S3 | https://console.groq.com/docs/api-reference (and `.md` variant) |
| S4 | https://console.groq.com/docs/errors |
| S5 | https://console.groq.com/docs/rate-limits (and `.md` variant) |
| S6 | https://console.groq.com/docs/models |
| S7 | https://console.groq.com/docs/model/llama-3.3-70b-versatile |
| S8 | https://console.groq.com/docs/deprecations |
| S9 | https://console.groq.com/docs/openai |
| S10 | https://console.groq.com/docs/reasoning |
| S11 | https://console.groq.com/docs/model/openai/gpt-oss-120b |

Caveat on method: pages were read through a summarizing fetch tool, so prose is quoted only where short. JSON bodies in section 6 are
**constructed by us from the documented field shapes**. They are not captured from a live call, and the ids, timings and token counts in them are invented.

---

## Key findings and decisions needed

1. **The proposed default `llama-3.3-70b-versatile` cannot be confirmed as safe.** [S8] lists it with a shutdown date of **08/16/26**, applying to free and developer tiers. Today is 2026-12-01, which is after that date. Yet [S6] (still lists it under Production Models) and [S7] (no deprecation notice) show it as available on the access date. The docs contradict each other, and none says whether the model still serves requests. Treat it as unreliable until a live call proves otherwise.
2. **Docs-named replacements** for it [S8]: `openai/gpt-oss-120b` or `qwen/qwen3.6-27b`. The latter has its own shutdown date of 09/14/26 (replacement `qwen/qwen3.8-27b`), so it is also past its date.
3. **Suggested default (recommendation, not a documented fact):** `openai/gpt-oss-120b`. It is a Production model [S6], supports tool use [S1][S11], and is the primary named replacement [S8]. Caveat: [S1] marks it "No" for parallel tool use. Make the model name an env/config value so it can be changed without code edits.
4. **Free-tier limits are not documented.** The rate-limits page [S5] has "Free Plan Limits" and "Developer Plan Limits" tabs, but the fetched text contained only one table, which the page labels as Developer plan base limits. The free-plan numbers must be read from the account Limits page in the console.
5. **Docs conflict on `name` in tool messages.** [S1][S2] put `name` in the `role: "tool"` message. [S9] says `messages[].name` is unsupported and "will result in a 400 error". Not documented which applies to tool messages on the native endpoint. Recommendation: test live once; if a 400 appears, drop `name` (matching by `tool_call_id` is the documented requirement).

---

## 1. Request shape

| Item | Finding | Source |
|---|---|---|
| Endpoint and method | `POST https://api.groq.com/openai/v1/chat/completions` | [S3] |
| OpenAI base URL | `https://api.groq.com/openai/v1` | [S9] |
| Auth | `Authorization: Bearer $GROQ_API_KEY`, plus `Content-Type: application/json` | [S3] |
| `model` | string, required, "ID of the model to use" | [S3] |
| `messages` | array, required, "A list of messages comprising the conversation so far." Item schema collapsed in the page, so per-role fields are not documented there. Roles shown in examples: `system`, `user`, `assistant`, `tool` | [S3][S1] |
| System prompt | Sent as a message with `role: "system"` inside `messages`. There is no separate top-level field shown in the docs | [S1] |
| `tools` | array or null, optional, "A list of tools the model may call." "only functions are supported"; "A max of 128 functions" | [S3] |
| Tool entry | `{"type": "function", "function": {"name", "description", "parameters"}}`, `parameters` a JSON Schema object | [S1] |
| Empty `tools` | Not documented. Recommendation: omit the key when there are no tools | [S3] silent |
| `tool_choice` | `none`, `auto`, `required`, or `{"type": "function", "function": {"name": "my_function"}}`. Default: `none` when no tools are present, `auto` when tools are present | [S3] |
| `tool_choice` failure modes | `required` with no tool used: "the API will return an error (400 Bad Request)". `none` may still return 400 if the model tries to call tools. A specific function that is not called gives 400 | [S2] |
| `parallel_tool_calls` | boolean or null, default `true`: "Whether to enable parallel function calling during tool use." | [S3] |
| Parallel support by model | Per [S1] table: `llama-3.3-70b-versatile` Yes, `llama-3.1-8b-instant` Yes, `qwen/qwen3.8-27b` Yes, `openai/gpt-oss-20b` No, `openai/gpt-oss-120b` No. What happens if `parallel_tool_calls: true` is sent to a "No" model: not documented | [S1] |
| `max_tokens` | deprecated in favor of `max_completion_tokens` (integer or null) | [S3] |
| `temperature` | number, default 1, range 0 to 2. Docs advise keeping it low for deterministic tool calling. A value of 0 is converted to `1e-8` | [S3][S2][S9] |
| `stream` | default `false`; stream ends with `data: [DONE]` | [S3] |
| Unsupported fields (400) | `logprobs`, `logit_bias`, `top_logprobs`, `messages[].name`; `n` if supplied must equal 1 | [S9] |
| Tool count advice | 3 to 5 tools per request, max 10 to 15 | [S2] |
| Max output | llama-3.3-70b-versatile 32,768; gpt-oss-120b 65,536; context window 131,072 for both | [S6][S7][S11] |
| gpt-oss reasoning | `reasoning_format` not supported for GPT-OSS. `include_reasoning` default includes a `reasoning` field on the assistant message. `reasoning_effort`: `low`/`medium`/`high`. Whether reasoning must be passed back in tool follow-ups: not documented | [S10] |

## 2. Response shape

| Item | Finding | Source |
|---|---|---|
| Location | `choices[0].message` holds `role`, `content`, and `tool_calls` | [S3][S1] |
| Plain response fields | `id`, `object: "chat.completion"`, `created`, `model`, `choices[]` (`index`, `message`, `logprobs`, `finish_reason`), `usage`, `system_fingerprint`, `x_groq: {id}` | [S3] |
| `usage` | `prompt_tokens`, `completion_tokens`, `total_tokens`, plus `queue_time`, `prompt_time`, `completion_time`, `total_time` | [S3] |
| Tool call entry | `id`, `type: "function"`, `function: {name, arguments}` | [S1][S2] |
| `arguments` type | **A JSON string, not an object**. [S1] says it "needs parsing"; [S2] describes it as a "JSON string of arguments to pass to the function" | [S1][S2] |
| `finish_reason` | `"tool_calls"` when the model wants tools [S2]; `"stop"` for a normal answer [S3]. Full value list (for example `length`): not documented | [S2][S3] |
| `content` with tool calls | Not stated directly. [S2] shows tool-call responses with no `content` and, in a parallel-call note, implies `content` can be null. Recommendation: treat `content` as `str | None` | [S2] |
| Tool-call `id` always present | The `id` is described as the "Unique identifier for this tool call (used when sending results back)." Whether it is guaranteed on every call: not documented | [S2] |
| Multiple calls | A single assistant message can carry several entries in `tool_calls`; [S2] says to "process all of them before making the second API call" | [S2] |

## 3. Returning tool results

| Item | Finding | Source |
|---|---|---|
| Role and fields | `{"role": "tool", "tool_call_id": "<id>", "name": "<function name>", "content": "<string>"}` | [S1][S2] |
| ID matching | "`tool` message's `tool_call_id` must match the `id` from the assistant's `tool_calls`." | [S1] |
| `content` | "can be any string value"; docs advise a structured (JSON) string where possible | [S1][S2] |
| One message per result | The examples append one `role: "tool"` message per tool call. An explicit "must be one per call" rule: not documented | [S2] |
| Order | Results are appended after the assistant message, looping over the calls in order. A strict ordering requirement: not documented | [S2] |
| Echo the assistant message | The complete example does `messages.append(response_message)` before the tool messages, so the assistant message with `tool_calls` is in the history. A "must be verbatim" rule: not documented, but the example implies it. Recommendation: echo it unchanged (role, content, tool_calls) | [S2][S1] |
| `name` field | See finding 5 above: tool docs include it, the OpenAI-compat page lists `messages[].name` as unsupported (400) | [S1][S2][S9] |
| Error flag | No native flag. The docs' own examples return the error as the tool content: `{"error": "<message>", "is_error": true}` (code line `"content": json.dumps({"error": str(e), "is_error": True})`), with the comment "Return error to model so it can adjust its approach." | [S2] |
| Recommended convention | Adopt the docs' own convention: `content = json.dumps({"error": <text>, "is_error": true})` for unknown tool, bad arguments and tool exceptions | [S2] |
| Second call | Send the full history again, with the same `tools`. | [S1][S2] |

## 4. Models (free-tier tool use)

Tool-use support table, from [S1]:

| Model ID | Tool use | Parallel tool use | JSON mode | Built-in tools |
|---|---|---|---|---|
| `openai/gpt-oss-20b` | Yes | No | Yes | Yes |
| `openai/gpt-oss-120b` | Yes | No | Yes | Yes |
| `openai/gpt-oss-safeguard-20b` | Yes | No | Yes | No |
| `qwen/qwen3.8-27b` | Yes | Yes | Yes | No |
| `minimaxai/minimax-m2.7` | Yes | Yes | Yes | No |
| `meta-models/muse-spark-open` | Yes | Yes | Yes | No |
| `llama-3.3-70b-versatile` | Yes | Yes | Yes | No |
| `llama-3.1-8b-instant` | Yes | Yes | Yes | No |

Status from [S6] (Production vs Preview) and [S8]:

| Model | Tier per [S6] | Context / max output | Deprecation per [S8] |
|---|---|---|---|
| `llama-3.3-70b-versatile` | Production | 131,072 / 32,768 | Shutdown 08/16/26 (past date, still listed) |
| `llama-3.1-8b-instant` | Production | 131,072 / 131,072 | Shutdown 08/16/26 (replacement `openai/gpt-oss-20b`) |
| `openai/gpt-oss-120b` | Production | 131,072 / 65,536 | none listed |
| `openai/gpt-oss-20b` | Production | 131,072 / 65,536 | none listed |
| `qwen/qwen3.8-27b` | Preview | 131,072 / 16,384 | none listed |
| `minimaxai/minimax-m2.7` | Preview | 196,608 / 131,072 | none listed |
| `meta-models/muse-spark-open` | Preview | 131,072 / 131,072 | none listed |

- Which of these models are available on the **free** plan: not documented in the pages fetched. [S8] states the Aug 16 deprecations "apply to free and developer-tier usage", which implies those models were free-tier models.
- Preview models "should not be used in production environments" [S6].
- Known tool-calling failures: the docs describe the 400 `failed_generation` case (section 5). Rates of malformed calls per model: not documented.
- [S2] caveat: with `tool_choice: "none"`, a model may still attempt tool calls and the API may return 400.

**Verdict on the proposed default:** not confirmed (see Key findings). Suggested replacement: `openai/gpt-oss-120b` (recommendation). Alternative: `openai/gpt-oss-20b` (Production, same no-parallel caveat, smaller).

## 5. Errors and limits

### HTTP status codes [S4]

| Code | Meaning in docs |
|---|---|
| 200 | Success |
| 206 | Partial content |
| 400 | Bad request, invalid syntax |
| 401 | Missing or invalid credentials |
| 403 | Insufficient permissions |
| 404 | Not found |
| 413 | Request entity too large |
| 422 | Well-formed but semantically failed, or "model hallucinations"; "verify the data or retry" |
| 424 | Failed dependency (example: Remote MCP auth) |
| 429 | Too many requests (rate limit) |
| 498 | Custom: flex tier capacity exceeded |
| 499 | Custom: request cancelled |
| 500 | Internal server error, "Retry later" |
| 502 | Bad gateway, often temporary, retry may help |
| 503 | Service unavailable, maintenance or overload, wait before retrying |

### Error body shape [S4]

```json
{"error": {"message": "String - description of the specific error", "type": "invalid_request_error"}}
```

Other values of `type` and an error `code` field: not documented on this page.

### 400 tool-call generation failure [S2]

The docs describe a 400 whose body carries `failed_generation`. The page does **not** use the string `tool_use_failed` anywhere in what was fetched, so do not match on that string without a live check.
Documented structure (field names from [S2]; values are the docs' example values):

```json
{
  "error": {
    "message": "Invalid tool call generated",
    "type": "invalid_request_error",
    "failed_generation": {
      "reason": "Tool call arguments are not valid JSON",
      "tool_call_id": "call_abc123",
      "attempted_arguments": "{'location': 'New York'}"
    }
  }
}
```

Docs guidance: retry on this 400 with a changed temperature. [S2] gives two examples that move in opposite directions (one lowers from a moderate value with a floor of 0.2, the other raises from 0.2 by 0.2 up to 1.0), so the direction is a judgment call. Recommendation: retry a small bounded number of times, or feed the error back to the model as a tool-style error message.
Also from [S3]: `disable_tool_validation` exists only under `compound_custom`, not as a top-level parameter.

### 429 rate limits [S5]

- Status: `429 Too Many Requests`. Response body example: not documented.
- Headers (example values are labeled illustrative by the docs):

| Header | Meaning |
|---|---|
| `retry-after` | seconds; set only on a 429 |
| `x-ratelimit-limit-requests` | always refers to requests per day (RPD) |
| `x-ratelimit-limit-tokens` | always tokens per minute (TPM) |
| `x-ratelimit-remaining-requests` | RPD remaining |
| `x-ratelimit-remaining-tokens` | TPM remaining |
| `x-ratelimit-reset-requests` | RPD reset, e.g. `2m59.56s` |
| `x-ratelimit-reset-tokens` | TPM reset, e.g. `7.66s` |

### Limits table (Developer plan base limits, NOT confirmed free) [S5]

| Model | RPM | RPD | TPM | TPD |
|---|---|---|---|---|
| openai/gpt-oss-120b | 30 | 1K | 8K | 200K |
| openai/gpt-oss-20b | 30 | 1K | 8K | 200K |
| openai/gpt-oss-safeguard-20b | 3 | 1K | 2K | 200K |
| qwen/qwen3.8-27b | 30 | 1K | 8K | 200K |

- `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` do not appear in this table at all.
- **Free-tier limits for any tool-capable model: not documented** in the pages fetched. Read them from the console Limits page for the account.
- A TPM of 8K is small for an agent loop that resends full history each iteration. Recommendation: budget tokens and handle 429 with `retry-after`.

### 5xx and timeouts

- 5xx: "You will not be charged for requests that return server error codes." [S4]. Retry guidance per code is in the table above.
- Recommended client timeouts: **not documented** ([S2] "doesn't mention timeouts"; [S3] none). Recommendation (ours): connect 5 s, read 60 s, and always set one.

## 6. Minimal runnable example

All bodies below are constructed from the documented shapes. The model is `openai/gpt-oss-120b` per the recommendation above (swap via config). Key is a placeholder read from the environment.

### 6.1 Plain request (no tools)

```json
{
  "model": "openai/gpt-oss-120b",
  "messages": [
    {"role": "system", "content": "You are a concise assistant."},
    {"role": "user", "content": "Say hello."}
  ]
}
```

Response (shape per [S3]):

```json
{
  "id": "chatcmpl-example1",
  "object": "chat.completion",
  "created": 1730241104,
  "model": "openai/gpt-oss-120b",
  "choices": [
    {
      "index": 0,
      "message": {"role": "assistant", "content": "Hello!"},
      "logprobs": null,
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 18, "completion_tokens": 4, "total_tokens": 22}
}
```

### 6.2 Request with tools, and a response carrying two tool calls

Note: per [S1], gpt-oss models do not support parallel tool use, so a two-call response like this is expected from parallel-capable models such as `llama-3.3-70b-versatile` or `qwen/qwen3.8-27b`.

```json
{
  "model": "llama-3.3-70b-versatile",
  "messages": [
    {"role": "system", "content": "Use tools when needed."},
    {"role": "user", "content": "What is 17*23, and what is the weather in Paris?"}
  ],
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "calculator",
        "description": "Evaluate an arithmetic expression.",
        "parameters": {
          "type": "object",
          "properties": {"expression": {"type": "string"}},
          "required": ["expression"]
        }
      }
    },
    {
      "type": "function",
      "function": {
        "name": "get_weather",
        "description": "Get current weather for a city.",
        "parameters": {
          "type": "object",
          "properties": {"location": {"type": "string"}},
          "required": ["location"]
        }
      }
    }
  ],
  "tool_choice": "auto",
  "parallel_tool_calls": true
}
```

Response:

```json
{
  "id": "chatcmpl-example2",
  "object": "chat.completion",
  "created": 1730241200,
  "model": "llama-3.3-70b-versatile",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": null,
        "tool_calls": [
          {
            "id": "call_1",
            "type": "function",
            "function": {"name": "calculator", "arguments": "{\"expression\": \"17*23\"}"}
          },
          {
            "id": "call_2",
            "type": "function",
            "function": {"name": "get_weather", "arguments": "{\"location\": \"Paris\"}"}
          }
        ]
      },
      "logprobs": null,
      "finish_reason": "tool_calls"
    }
  ],
  "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160}
}
```

(`"content": null` is our reading of [S2]; the docs show the field absent and imply null.)

### 6.3 Follow-up request carrying both tool results

```json
{
  "model": "llama-3.3-70b-versatile",
  "messages": [
    {"role": "system", "content": "Use tools when needed."},
    {"role": "user", "content": "What is 17*23, and what is the weather in Paris?"},
    {
      "role": "assistant",
      "content": null,
      "tool_calls": [
        {
          "id": "call_1",
          "type": "function",
          "function": {"name": "calculator", "arguments": "{\"expression\": \"17*23\"}"}
        },
        {
          "id": "call_2",
          "type": "function",
          "function": {"name": "get_weather", "arguments": "{\"location\": \"Paris\"}"}
        }
      ]
    },
    {"role": "tool", "tool_call_id": "call_1", "name": "calculator", "content": "391"},
    {
      "role": "tool",
      "tool_call_id": "call_2",
      "name": "get_weather",
      "content": "{\"error\": \"weather service timed out\", \"is_error\": true}"
    }
  ],
  "tools": ["...same tools array as 6.2..."],
  "tool_choice": "auto"
}
```

The second tool message shows the documented error convention [S2]. Remove the `name` keys if the API rejects them (finding 5). Final answer response has the same shape as 6.1 with `finish_reason: "stop"`.

### 6.4 `httpx` sketch

```python
import json
import os

import httpx

URL = "https://api.groq.com/openai/v1/chat/completions"
HEADERS = {
    "Authorization": f"Bearer {os.environ['GROQ_API_KEY']}",  # key comes from .env, never source
    "Content-Type": "application/json",
}
TIMEOUT = httpx.Timeout(60.0, connect=5.0)  # timeout values are our recommendation


def chat(payload: dict) -> dict:
    """POST one chat-completions request and return the parsed JSON body."""
    resp = httpx.post(URL, headers=HEADERS, json=payload, timeout=TIMEOUT)
    if resp.status_code == 429:
        retry_after = resp.headers.get("retry-after")  # seconds, only set on 429
        raise RuntimeError(f"rate limited, retry-after={retry_after}")
    if resp.status_code >= 400:
        raise RuntimeError(resp.json().get("error", {}).get("message", resp.text))
    return resp.json()


def round_trip(payload: dict, run_tool) -> str:
    """One full tool round trip: request, execute tool calls, send results, return final text."""
    msg = chat(payload)["choices"][0]["message"]
    calls = msg.get("tool_calls") or []
    if not calls:
        return msg.get("content") or ""
    payload["messages"].append(msg)  # echo the assistant message unchanged
    for call in calls:
        args = json.loads(call["function"]["arguments"])  # arguments is a JSON string
        payload["messages"].append(
            {
                "role": "tool",
                "tool_call_id": call["id"],
                "content": run_tool(call["function"]["name"], args),
            }
        )
    return chat(payload)["choices"][0]["message"].get("content") or ""
```

## 7. Items still "not documented" (verify with one live call, key from `.env`)

- Whether `llama-3.3-70b-versatile` still serves requests after its 08/16/26 shutdown date.
- Free-plan limits (RPM, RPD, TPM, TPD) for every tool-capable model.
- Whether `parallel_tool_calls: true` is accepted or ignored by `openai/gpt-oss-*`.
- Whether `name` is accepted on `role: "tool"` messages (conflict between [S1]/[S2] and [S9]).
- `content` being null versus absent alongside `tool_calls`; full list of `finish_reason` values.
- Behavior of an empty `tools` array.
- Whether gpt-oss `reasoning` text must be passed back in follow-up requests.
- The exact string of the 400 error `type`/`code` for malformed tool calls (docs never say `tool_use_failed`).
- Recommended client timeouts.
