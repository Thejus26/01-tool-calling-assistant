# Spec 4.1: Agent Loop Core

- **Task**: 4.1 `agent-loop-core` · Phase 4 Agent loop · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 2.1
- **Branch**: `feature/agent-loop-core`

## Goal
The smallest working `Agent`: it keeps a message history, sends it to the LLM, and returns the model's text when there is no tool request. This is the skeleton the next two tasks grow into the full tool loop.

## Deliverables
1. `src/assistant/agent.py`
2. `tests/test_agent_core.py`

## Key Signatures
```python
DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)

class Agent:
    def __init__(self, llm: LLMClient, *, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None: ...

    @property
    def history(self) -> tuple[Message, ...]: ...      # read-only snapshot

    def run(self, user_input: str) -> str: ...
    def reset(self) -> None: ...                       # clear the history
```

## Behavior / Design Notes
- `run(user_input)`:
  1. append `Message.user(user_input)`;
  2. call `self._llm.send(self._messages, tools=[], system=self._system_prompt)`;
  3. if the response has **no** tool requests: append `Message.assistant(response.text)` and return `response.text`;
  4. if it **has** tool requests: raise `NotImplementedError("Tool dispatch is added in 4.2")`. This is a deliberate placeholder for this task only.
- The history **persists across `run` calls** on the same `Agent` (a conversation). `reset()` clears it.
- `history` returns a tuple copy so callers cannot mutate internal state.
- Empty or whitespace-only `user_input` raises `ValueError` before anything is appended.
- The agent depends only on the `LLMClient` protocol (no provider code, no registry yet).
- Log nothing at this stage (logging is task 6.2).

## Errors
`ValueError` for empty input. Errors from `llm.send` propagate unchanged (guards come in 4.3).

## Test Scenarios (Definition of Done)
Use `FakeLLM` from `tests/fakes.py`.
1. Direct answer: `run("hi")` returns the scripted text; `fake.calls` has exactly one call.
2. History after one run is `[user("hi"), assistant(text)]` in that order.
3. Second `run` on the same agent sends the full earlier history to the LLM (inspect `fake.calls[1].messages`).
4. `system` argument passed to the LLM equals the configured system prompt; a custom prompt overrides the default.
5. `tools` passed to the LLM is empty in this task.
6. `reset()` empties the history.
7. `history` cannot be used to mutate agent state (tuple; mutating a copy has no effect).
8. Empty and whitespace-only input raise `ValueError` and leave the history unchanged.
9. A scripted response with tool requests raises `NotImplementedError` (this test is deleted in 4.2).

## Out of Scope
Tool dispatch (4.2), iteration limit and error handling (4.3), logging (6.2), streaming.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
