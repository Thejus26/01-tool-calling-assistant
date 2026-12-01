# Spec 3.2: Calculator Tool

- **Task**: 3.2 `calculator-tool` · Phase 3 Tools · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 3.1
- **Branch**: `feature/calculator-tool`

## Goal
A calculator the model can call with an arithmetic expression. It must be safe against hostile input: the model controls the string, so it is parsed with `ast` and evaluated by a small whitelist walker. **Never `eval`.**

## Deliverables
1. `src/assistant/tools/calculator.py`
2. `tests/test_calculator.py`

## Key Signatures
```python
MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 100

SCHEMA = ToolSchema(
    name="calculator",
    description=(
        "Evaluate an arithmetic expression and return the result. Supports + - * / // % ** "
        "and parentheses on numbers. Example: '(1234 * 5678) / 12'."
    ),
    parameters={
        "type": "object",
        "properties": {
            "expression": {
                "type": "string",
                "minLength": 1,
                "maxLength": MAX_EXPRESSION_LENGTH,
                "description": "The arithmetic expression to evaluate.",
            }
        },
        "required": ["expression"],
        "additionalProperties": False,
    },
)

def evaluate(expression: str) -> int | float: ...
def calculate(expression: str) -> str: ...      # the registered tool function
```

## Behavior / Design Notes
- Parse with `ast.parse(expression.strip(), mode="eval")`; walk the tree with an explicit whitelist:
  - `ast.Expression`, `ast.BinOp` (`Add`, `Sub`, `Mult`, `Div`, `FloorDiv`, `Mod`, `Pow`), `ast.UnaryOp` (`UAdd`, `USub`), `ast.Constant` whose value is an `int` or `float` (reject `bool`, `complex`, `str`, `bytes`, `None`).
  - Everything else (names, calls, attributes, subscripts, comprehensions, lambdas, f-strings) is rejected.
- Limits: expression length at most `MAX_EXPRESSION_LENGTH`; for `**`, reject an exponent whose absolute value exceeds `MAX_EXPONENT` (this also blocks `9**9**9`); reject any result that is not finite (`inf`, `nan`).
- `calculate` returns a plain string: integers as-is, floats with `format(x, ".12g")`. Examples: `"2 + 2"` returns `"4"`; `"10 / 4"` returns `"2.5"`; `"2 ** 0.5"` returns `"1.41421356237"`.
- Syntax errors and disallowed constructs raise `InvalidArgumentsError`. Division by zero, overflow and non-finite results raise `ToolExecutionError`. Messages are short and model-readable, e.g. `Division by zero.` or `Unsupported syntax: function calls are not allowed.`
- Pure function: no I/O, no globals, no imports of `agent`, `llm`, or `registry`.
- Register in tests with `registry.register(SCHEMA, calculate)`.

## Errors
| Input | Raised | Message gist |
|---|---|---|
| `"2 +"` | `InvalidArgumentsError` | not a valid arithmetic expression |
| `"__import__('os')"`, `"abs(-1)"` | `InvalidArgumentsError` | function calls are not allowed |
| `"x + 1"` | `InvalidArgumentsError` | names/variables are not allowed |
| `"'a' * 3"` | `InvalidArgumentsError` | only numbers are allowed |
| `"1 / 0"` | `ToolExecutionError` | division by zero |
| `"2 ** 1000"` | `InvalidArgumentsError` | exponent too large (max 100) |
| 201-character expression | `InvalidArgumentsError` | expression too long |

## Test Scenarios (Definition of Done)
1. Correct results: `2 + 2`, `(1234 * 5678) / 12`, `-3 ** 2` (Python precedence: `-9`), `7 // 2`, `7 % 3`, `2 ** 10`, `1_000 + 1`, `0.1 + 0.2` (formatted), whitespace and surrounding spaces.
2. Output formatting for integer vs float results.
3. Hostile input rejected without side effects: `__import__('os').system('echo hi')`, `().__class__.__bases__`, `[x for x in range(10)]`, `lambda: 1`, `"a" * 10**9`, `open('x')`, `eval('1')`.
4. Resource abuse: `9**9**9`, `10**1000`, `1e308 * 10`, a 201-character expression, deeply nested parentheses (`"(" * 90 + "1" + ")" * 90` is 181 characters, under the length cap, and must evaluate to `1` without crashing; `"(" * 150 + "1" + ")" * 150` is over the cap and is rejected as too long).
5. `1 / 0` and `1 // 0` and `1 % 0` raise `ToolExecutionError`.
6. Empty and whitespace-only strings raise `InvalidArgumentsError`.
7. Through the registry: valid call works; missing `expression` and `expression=5` are rejected by schema validation before `calculate` runs.
8. A grep-style test asserts the module source contains no `eval(` or `exec(` call (`assert "eval(" not in source`).

## Out of Scope
Named constants (`pi`), functions (`sqrt`), units, symbolic math, variables.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | Limits: length, exponent <= 100, finite result | Added `MAX_RESULT_BITS = 2048`: integer results wider than this raise `ToolExecutionError("Result is too large.")`, and `**` pre-checks `bit_length * exponent` before computing | `((9**100)**100)**100` passes the exponent cap but builds a huge integer; the cap bounds memory and time |
| D-02 | Non-finite results raise `ToolExecutionError` | Also reject a complex result (`(-8) ** 0.5`) with `ToolExecutionError("Result is not a real number.")` | Python returns `complex` there, which would break the `int \| float` contract |
| D-03 | Syntax errors raise `InvalidArgumentsError` | `ValueError` (null bytes), `RecursionError` and `MemoryError` from `ast.parse` also map to `InvalidArgumentsError`; `OverflowError` maps to `ToolExecutionError` | Hostile strings must never crash the loop |
