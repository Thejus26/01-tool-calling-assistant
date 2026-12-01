# Spec 3.1: Tool Registry

- **Task**: 3.1 `tool-registry` · Phase 3 Tools · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 1.1, 2.1 (types), decision D-4
- **Branch**: `feature/tool-registry`

## Goal
One place that holds every tool: its JSON schema (sent to the model) and its Python function (run when the model asks). It validates the model's arguments against the schema and turns every failure into a `ToolError`, so the agent loop has a single, safe call: `registry.execute(...)`.

## Deliverables
1. `src/assistant/tools/__init__.py` (empty for now; `build_default_registry` arrives in 5.2)
2. `src/assistant/tools/registry.py`
3. `tests/test_registry.py`

## Key Signatures
```python
ToolFunction = Callable[..., str]      # called with the validated arguments as keyword arguments

class ToolRegistry:
    def register(self, schema: ToolSchema, func: ToolFunction) -> None: ...
    def schemas(self) -> list[ToolSchema]: ...         # registration order
    def names(self) -> list[str]: ...
    def __contains__(self, name: str) -> bool: ...
    def execute(self, name: str, arguments: dict[str, Any]) -> str: ...
```

## Behavior / Design Notes
- **Decision D-4**: validate with `jsonschema.Draft202012Validator` (the same schema the model sees). If you pick `pydantic` instead, record it under Deviations.
- `register` (programmer errors raise `ValueError`):
  - name must match `^[a-zA-Z0-9_-]{1,64}$`;
  - duplicate name is rejected;
  - `schema.parameters` must be a valid JSON Schema (`Draft202012Validator.check_schema`) with `"type": "object"`.
- `execute(name, arguments)` steps, in order:
  1. unknown name: `UnknownToolError("Unknown tool 'x'. Available tools: a, b.")`;
  2. `arguments` must be a `dict`, then validate. On failure raise `InvalidArgumentsError` with a one-line, model-readable message built from the first up to 3 validation errors, e.g. `Invalid arguments for 'calculator': 'expression' is a required property.`;
  3. call `func(**arguments)`;
  4. `ToolError` raised by the tool passes through unchanged (set `tool_name` if missing);
  5. any other `Exception` becomes `ToolExecutionError(f"Tool '{name}' failed: {type(exc).__name__}: {exc}", tool_name=name)` with `from exc`;
  6. a non-`str` return value becomes `ToolExecutionError("Tool 'x' returned a non-text result.")`.
- Never catch `BaseException` (let `KeyboardInterrupt` through).
- The registry never executes anything the model sends except by calling the registered function with schema-validated keyword arguments.
- Use `additionalProperties: false` in every tool schema so unexpected keys are rejected rather than passed to `func`.

## Errors
`UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError` (all `ToolError`). `ValueError` at registration.

## Test Scenarios (Definition of Done)
Use small fake tools (echo, adder, one that raises `ZeroDivisionError`, one that raises `ToolExecutionError`, one that returns `5`).
1. Register and execute a valid call; the string result is returned unchanged.
2. `schemas()` and `names()` return registration order; `"echo" in registry` works.
3. Duplicate name, bad name, non-object schema, and invalid JSON Schema each raise `ValueError`.
4. Unknown tool raises `UnknownToolError`; the message lists available tools.
5. Missing required argument, wrong type (`"2"` for an integer), and extra argument each raise `InvalidArgumentsError` with a readable message.
6. `arguments` that is not a dict (e.g. a list) raises `InvalidArgumentsError`.
7. A tool raising `ZeroDivisionError` becomes `ToolExecutionError` with `__cause__` set; a tool raising `ToolExecutionError` passes through with the same message.
8. A tool returning a non-string becomes `ToolExecutionError`.
9. `KeyboardInterrupt` raised inside a tool is not swallowed.

## Out of Scope
Concrete tools (3.2, 3.3, 6.1), truncating long output (6.4), timeouts for pure-Python tools.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | `__contains__(self, name: str)` | Parameter typed `object` | Matches the `Container` protocol so `mypy --strict` accepts the override; behavior is identical. |
| D-02 | Validation message format unspecified for nested paths | Errors on a named argument are prefixed `argument 'a': `; each message is collapsed to one line and capped at 200 chars | Keeps the text model-readable and stops a huge bad value being echoed back into the history. |
| D-03 | Unknown-tool message uses the raw name; tool exception text embedded verbatim | The unknown name (and `tool_name` on that error), the argument path and `str(exc)` go through the same collapse-and-cap helper (`_clip`); a non-`str` name is treated as unknown | The name and exception text can be huge, multi-line or non-hashable, and they are fed back to the model. Short messages are unchanged. |
| D-04 | Not specified | `register` stores a deep copy of `parameters`; `schemas()` returns copies | Later edits to a caller's or provider adapter's dict cannot change what `execute` validates. |
| D-05 | Not specified | A failure while validating (e.g. a dangling `$ref` that `check_schema` accepts) becomes `ToolExecutionError("Tool 'x' has an unusable schema: <ExcType>.")` | Keeps the "only `ToolError` escapes `execute`" contract; it is a schema bug, not the model's mistake. |
| D-06 | Name rule `^[a-zA-Z0-9_-]{1,64}$` | Applied with `fullmatch` | `$` in `match` also accepts a trailing newline. |
