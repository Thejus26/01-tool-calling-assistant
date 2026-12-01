# Current Feature: calculator-tool

## Status
In Progress

## Goals
Task 3.2 (`context/specs/calculator-tool.md`), branch `feature/calculator-tool`, ~2.0h. Depends on 3.1 (done, `4e76cf3`).

A calculator the model can call with an arithmetic expression. The model controls the string, so it is parsed with `ast` and evaluated by a whitelist walker. **Never `eval`/`exec`.**

### Deliverables
1. `src/assistant/tools/calculator.py`
2. `tests/test_calculator.py`

### Key Signatures
```python
MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 100

SCHEMA = ToolSchema(                       # assistant.models.ToolSchema(name, description, parameters)
    name="calculator",
    description="Evaluate an arithmetic expression ... Supports + - * / // % ** and parentheses on numbers. Example: '(1234 * 5678) / 12'.",
    parameters={
        "type": "object",
        "properties": {"expression": {"type": "string", "minLength": 1,
                       "maxLength": MAX_EXPRESSION_LENGTH,
                       "description": "The arithmetic expression to evaluate."}},
        "required": ["expression"],
        "additionalProperties": False,
    },
)

def evaluate(expression: str) -> int | float: ...
def calculate(expression: str) -> str: ...   # the registered tool function (ToolFunction = Callable[..., str])
```
Register in tests with `registry.register(SCHEMA, calculate)`; run with `registry.execute("calculator", {"expression": "2 + 2"})`.

### Errors (from `assistant.errors`, `ToolError(message, *, tool_name=None)`)
| Input | Raised | Message gist |
|---|---|---|
| `"2 +"` | `InvalidArgumentsError` | not a valid arithmetic expression |
| `"__import__('os')"`, `"abs(-1)"` | `InvalidArgumentsError` | function calls are not allowed |
| `"x + 1"` | `InvalidArgumentsError` | names/variables are not allowed |
| `"'a' * 3"` | `InvalidArgumentsError` | only numbers are allowed |
| `"1 / 0"`, `"1 // 0"`, `"1 % 0"` | `ToolExecutionError` | division by zero |
| `"2 ** 1000"` | `InvalidArgumentsError` | exponent too large (max 100) |
| 201-char expression | `InvalidArgumentsError` | expression too long |
| overflow / `inf` / `nan` result | `ToolExecutionError` | non-finite result |

Surfaced to the model: the registry passes `ToolError` through unchanged (adds `tool_name`), and the agent loop (4.3) returns its text as the tool result. Messages are short and model-readable.

### Test Scenarios (Definition of Done)
1. Correct results: `2 + 2`, `(1234 * 5678) / 12`, `-3 ** 2` (= `-9`), `7 // 2`, `7 % 3`, `2 ** 10`, `1_000 + 1`, `0.1 + 0.2` (formatted), surrounding whitespace.
2. Output formatting: ints as-is; floats via `format(x, ".12g")` (`"10 / 4"` -> `"2.5"`, `"2 ** 0.5"` -> `"1.41421356237"`).
3. Hostile input rejected without side effects: `__import__('os').system('echo hi')`, `().__class__.__bases__`, `[x for x in range(10)]`, `lambda: 1`, `"a" * 10**9`, `open('x')`, `eval('1')`.
4. Resource abuse: `9**9**9`, `10**1000`, `1e308 * 10`, 201-char expression, `"(" * 90 + "1" + ")" * 90` evaluates to `1` without crashing, `"(" * 150 + "1" + ")" * 150` rejected as too long.
5. `1 / 0`, `1 // 0`, `1 % 0` raise `ToolExecutionError`.
6. Empty and whitespace-only strings raise `InvalidArgumentsError`.
7. Through the registry: valid call works; missing `expression` and `expression=5` rejected by schema validation before `calculate` runs.
8. Source-grep test: module source contains no `eval(` or `exec(`.

## Notes
- **Parsing**: `ast.parse(expression.strip(), mode="eval")`. Whitelist: `ast.Expression`, `ast.BinOp` (`Add, Sub, Mult, Div, FloorDiv, Mod, Pow`), `ast.UnaryOp` (`UAdd, USub`), `ast.Constant` with `int`/`float` value (reject `bool`, `complex`, `str`, `bytes`, `None`). Everything else is rejected.
- **Limits**: length <= `MAX_EXPRESSION_LENGTH`; `**` exponent with `abs() > MAX_EXPONENT` rejected (also blocks `9**9**9`); non-finite results rejected. Watch for `ast.parse` raising `RecursionError`/`MemoryError`/`ValueError` (e.g. null bytes) on odd input and map them to `InvalidArgumentsError`; catch `OverflowError` -> `ToolExecutionError`.
- **Output**: `calculate` returns a plain string.
- **Boundaries**: pure function, no I/O, no globals. Imports only `assistant.errors` and `assistant.models`; never `agent`, `llm` or `registry`. Import direction: `calculator` -> `errors`, `models`.
- **Standards**: type hints on all signatures, one-line docstrings, ruff line length 100, `mypy --strict` clean. No `eval`/`exec`/`print`. No network, so no timeout needed.
- **Tests**: one module, `tests/test_calculator.py`, offline, no LLM. Use a `ToolRegistry` for scenario 7.
- **Out of scope**: named constants (`pi`), functions (`sqrt`), units, symbolic math, variables.
- **Deviations**: record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
- **errors-hierarchy** (task 1.1, 2026-11-30): `src/assistant/errors.py` with `AssistantError` and `ToolError` (+ `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (+ `APIError`, `LLMTimeoutError`, `retryable`), `MaxIterationsError`, `ConfigError`; 24 tests in `tests/test_errors.py`. All four gates green (25 tests passed). No deviations. Open follow-ups: optional drift test listing every subclass (F-1); in task 6.3 read `e.retryable` from the instance, and handle a future `APIError` subclass that sets a class-level `retryable` (W-1). Merged as `673ba70`.
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
