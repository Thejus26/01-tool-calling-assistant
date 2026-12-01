# Spec 4.2: Tool Dispatch in the Loop

- **Task**: 4.2 `tool-dispatch-in-loop` · Phase 4 Agent loop · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 3.1, 4.1
- **Branch**: `feature/tool-dispatch-in-loop`

## Goal
Turn the skeleton into the real loop: when the model requests tools, run them through the registry, append the results to the history, and call the model again, until it answers in plain text. This is "what every agent framework does under the hood."

## Deliverables
1. `src/assistant/agent.py` (modified)
2. `tests/test_agent_dispatch.py`; update `tests/test_agent_core.py` for the new constructor and delete the `NotImplementedError` test.

## Key Signatures
```python
class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None: ...
    # history, run, reset unchanged

    def _dispatch(self, requests: Sequence[ToolRequest]) -> Message: ...   # returns the role="tool" message
```

## Behavior / Design Notes
Loop in `run`:
```
append user message
while True:
    response = llm.send(history, registry.schemas(), system=...)
    if not response.has_tool_requests:
        append assistant(response.text); return response.text
    append assistant(response.text, response.tool_requests)    # BEFORE the results
    append _dispatch(response.tool_requests)                   # one tool message, N results
```
- `_dispatch` runs requests **in the order given**, one `ToolResult` per request with `tool_request_id == request.id`, collected into a single `Message.tool(results)`.
- Success: `ToolResult(request.id, output)`.
- **In this task `ToolError` is not handled** and propagates (handled in 4.3). The loop is unbounded until 4.3 adds `MAX_ITERATIONS`. Only the happy path is tested here.
- The assistant message that carries the tool requests is appended **before** the tool message, so the history is always valid for the provider.
- The model may request several tools in one turn (all are executed, all answered) and may chain several turns.
- Pass `registry.schemas()` to every `send` call.

## Errors
Unchanged from 4.1; tool errors propagate until 4.3.

## Test Scenarios (Definition of Done)
Use `FakeLLM` and a registry with a fake `add`/`echo` tool.
1. One tool call then answer: history is `[user, assistant(tool_requests=[r1]), tool([result(r1.id)]), assistant(final)]`; the tool ran once with the model's arguments; the final text is returned.
2. The second LLM call receives the tool result (inspect `fake.calls[1].messages[-1]`).
3. Two tool requests in one turn: both execute in order; the tool message holds two results with the matching IDs in the same order.
4. Chained turns: tool, tool, answer (three LLM calls; history grows correctly each time).
5. The assistant turn with tool requests keeps its `text` (model said something before calling).
6. Every `fake.calls[i].tools` equals `registry.schemas()`.
7. **History-validity helper** `assert_history_valid(history)` in `tests/fakes.py`: every assistant message with N requests is followed immediately by a tool message with N results with matching IDs in order. Run it at the end of tests 1, 3 and 4.
8. Arguments reach the tool exactly as the model sent them (after schema validation).

## Out of Scope
Handling `ToolError`, iteration cap, rollback on failure (4.3); logging (6.2); truncation (6.4); parallel execution.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Update `test_agent_core.py` for the new constructor | Also replaced `test_no_tools_are_sent_yet` with `test_registry_schemas_are_sent` and `test_empty_registry_sends_no_tools` | The old test asserted `tools == ()`, which no longer describes the behavior; the loop now forwards `registry.schemas()`. |
| D2 | `assert_history_valid` checks assistant requests are followed by a matching tool message | Also rejects a tool message with no preceding request, and added 5 tests of the helper itself | A validity helper that is never tested can silently pass bad histories. |
| D4 | Loop appends the assistant turn, then dispatches, then appends the tool message | `_dispatch` runs first; the assistant turn and tool message are then appended together (order in history unchanged). Added `test_failing_tool_leaves_history_valid_and_agent_reusable`. | Review W1: a raising tool left an assistant turn with tool requests and no results, which breaks the next `run()`. Note for 4.3: a failed turn still leaves its user message in the history (two user messages in a row on the next `run`); a checkpoint/rollback in `run` would cover that and a failing first `send`. |
| D5 | Helper tests | Helper tests use `match=` on each `pytest.raises`; added swapped-order and non-tool-message-after-requests tests | Review S1-S3: bare `AssertionError` could pass for the wrong reason, and two helper branches were untested. |
| D3 | Tests 1-8 | Added `test_history_is_valid_after_several_runs` (two `run` calls on one agent) | Confirms the history stays valid across runs, not just within one. |
