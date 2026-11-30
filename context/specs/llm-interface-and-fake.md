# Spec 2.1: LLM Interface and Fake

- **Task**: 2.1 `llm-interface-and-fake` · Phase 2 Messages & LLM interface · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 1.1
- **Branch**: `feature/llm-interface-and-fake`

## Goal
Define the provider-neutral data types and the `LLMClient` interface the agent loop talks to, plus a scripted `FakeLLM` for tests. After this task the whole loop can be built and tested with no API key.

## Deliverables
1. `src/assistant/models.py`: shared data types (imports nothing from the package).
2. `src/assistant/llm.py`: the `LLMClient` protocol only (real client arrives in 5.1).
3. `tests/fakes.py`: `FakeLLM` and small builder helpers.
4. `tests/conftest.py`: fixtures that expose the fakes.
5. `tests/test_models.py`, `tests/test_fake_llm.py`.

## Key Signatures
```python
# models.py
@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]            # JSON Schema, "type": "object"

@dataclass(frozen=True)
class ToolRequest:
    id: str
    name: str
    arguments: dict[str, Any]

@dataclass(frozen=True)
class ToolResult:
    tool_request_id: str
    content: str
    is_error: bool = False

Role = Literal["user", "assistant", "tool"]

@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()   # assistant only
    tool_results: tuple[ToolResult, ...] = ()     # tool only

    @classmethod
    def user(cls, text: str) -> "Message": ...
    @classmethod
    def assistant(cls, text: str = "", tool_requests: Sequence[ToolRequest] = ()) -> "Message": ...
    @classmethod
    def tool(cls, results: Sequence[ToolResult]) -> "Message": ...

@dataclass(frozen=True)
class LLMResponse:
    text: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()

    @property
    def has_tool_requests(self) -> bool: ...

# llm.py
class LLMClient(Protocol):
    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        *,
        system: str | None = None,
    ) -> LLMResponse: ...
```

```python
# tests/fakes.py
@dataclass(frozen=True)
class FakeCall:
    messages: tuple[Message, ...]       # snapshot at call time
    tools: tuple[ToolSchema, ...]
    system: str | None

class FakeLLM:
    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None: ...
    calls: list[FakeCall]
    @property
    def remaining(self) -> int: ...
    def send(self, messages, tools, *, system=None) -> LLMResponse: ...

def text_response(text: str) -> LLMResponse: ...
def tool_response(*requests: ToolRequest, text: str = "") -> LLMResponse: ...
def tool_request(name: str, arguments: dict[str, Any], id: str = "call_1") -> ToolRequest: ...
```

## Behavior / Design Notes
- **Synchronous** API. No `async` in this project.
- The internal history is provider-neutral. One assistant turn with N tool requests is followed by **one** `role="tool"` message carrying N results (same order, matching IDs). The real client (5.1) translates this to each provider's wire format.
- `Message` validates in `__post_init__` (raise `ValueError`): `user` has non-empty `content` and no requests/results; `assistant` has no `tool_results`; `tool` has at least one result, no `content`, no `tool_requests`.
- `FakeLLM.send` pops the next scripted item. If it is an `Exception`, raise it. If the script is empty, raise `AssertionError("FakeLLM script exhausted")` so a runaway loop fails loudly. It stores a **snapshot** (`tuple(messages)`) in `calls`, not a live reference.
- **Deviation from the roadmap wording**: `FakeLLM` lives in `tests/fakes.py` (importable from tests as `from tests.fakes import ...`), not inside `conftest.py`. `conftest.py` only provides fixtures.
- `LLMClient` is a `typing.Protocol`, so `FakeLLM` and the real client satisfy it without inheritance.

## Errors
`ValueError` for invalid `Message` construction (programmer error, not an `AssistantError`).

## Test Scenarios (Definition of Done)
1. `Message.user("hi")`, `.assistant("x")`, `.assistant("", [req])`, `.tool([result])` build correctly; invalid combinations (empty user text, tool message without results, assistant with results) raise `ValueError`.
2. `LLMResponse.has_tool_requests` is true only when requests are present.
3. `FakeLLM` returns scripted responses in order and records one `FakeCall` per `send`.
4. `FakeLLM` raises a scripted exception; raises `AssertionError` when exhausted.
5. `calls[0].messages` is unchanged after the caller later appends to its own list (snapshot proof).
6. A `FakeLLM` instance type-checks as `LLMClient` (`mypy src tests` accepts `client: LLMClient = FakeLLM([...])`; run `mypy src tests` once locally, the gate is `mypy src`).
7. `models.py` has no imports from other `assistant` modules.

## Out of Scope
Real provider client (5.1), tool registry (3.1), loop (4.x), streaming.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | Assistant rule only forbids `tool_results`; silent on an empty assistant message | Kept: `Message.assistant()` and `LLMResponse()` with no text and no requests are allowed, pinned by tests | Task 4.3 owns "handle an empty model response"; rejecting here would hide it from the loop |
| D-02 | `Message`/`LLMResponse` are frozen dataclasses with tuple fields; coercion only in the factory classmethods | `__post_init__` on both coerces `tool_requests`/`tool_results` to tuples on direct construction | Real client (5.1) builds `LLMResponse(...)` directly; avoids a mutable list inside a frozen object |
| D-03 | `FakeLLMFactory` alias unspecified | Defined in `tests/fakes.py` and imported from there | Avoid importing from `conftest.py` |
