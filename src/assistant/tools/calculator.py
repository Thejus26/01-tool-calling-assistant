"""Safe arithmetic calculator tool: parses with `ast` and walks a strict whitelist."""

import ast
import math
import operator
from collections.abc import Callable

from assistant.errors import InvalidArgumentsError, ToolExecutionError
from assistant.models import ToolSchema

MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 100
MAX_RESULT_BITS = 2048
"""Integer results wider than this are rejected, so chained powers cannot exhaust memory."""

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

Number = int | float

_BINARY_OPS: dict[type[ast.operator], Callable[[Number, Number], Number]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Callable[[Number], Number]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_NOT_ALLOWED: dict[type[ast.AST], str] = {
    ast.Call: "function calls are not allowed",
    ast.Name: "names and variables are not allowed",
    ast.Attribute: "attribute access is not allowed",
    ast.Subscript: "indexing is not allowed",
    ast.Lambda: "lambdas are not allowed",
    ast.ListComp: "comprehensions are not allowed",
    ast.SetComp: "comprehensions are not allowed",
    ast.DictComp: "comprehensions are not allowed",
    ast.GeneratorExp: "comprehensions are not allowed",
    ast.JoinedStr: "f-strings are not allowed",
}


def _unsupported(node: ast.AST) -> InvalidArgumentsError:
    """Build the error for a syntax node outside the whitelist."""
    reason = _NOT_ALLOWED.get(type(node), f"{type(node).__name__} is not allowed")
    return InvalidArgumentsError(f"Unsupported syntax: {reason}.")


def _checked(value: Number) -> Number:
    """Reject non-finite or oversized results so they never propagate."""
    if isinstance(value, float) and not math.isfinite(value):
        raise ToolExecutionError("Result is not a finite number.")
    if isinstance(value, int) and value.bit_length() > MAX_RESULT_BITS:
        raise ToolExecutionError("Result is too large.")
    return value


def _power(base: Number, exponent: Number) -> Number:
    """Evaluate `base ** exponent` with the exponent and result size bounded."""
    if abs(exponent) > MAX_EXPONENT:
        raise InvalidArgumentsError(f"Exponent too large (max {MAX_EXPONENT}).")
    if isinstance(base, int) and isinstance(exponent, int) and exponent > 0:
        if base.bit_length() * exponent > MAX_RESULT_BITS:
            raise ToolExecutionError("Result is too large.")
    result = base**exponent
    if isinstance(result, complex):
        # A negative base with a fractional exponent has no real result.
        raise ToolExecutionError("Result is not a real number.")
    return result


def _eval_node(node: ast.AST) -> Number:
    """Evaluate one whitelisted AST node, raising on anything else."""
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        value = node.value
        # bool is an int subclass, so exclude it explicitly (complex, str, bytes, None fail too).
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise InvalidArgumentsError("Unsupported syntax: only numbers are allowed.")
        return _checked(value)
    if isinstance(node, ast.UnaryOp):
        unary = _UNARY_OPS.get(type(node.op))
        if unary is None:
            raise InvalidArgumentsError("Unsupported syntax: operator is not allowed.")
        return _checked(unary(_eval_node(node.operand)))
    if isinstance(node, ast.BinOp):
        binary = _BINARY_OPS.get(type(node.op))
        if binary is None:
            raise InvalidArgumentsError("Unsupported syntax: operator is not allowed.")
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow):
            return _checked(_power(left, right))
        return _checked(binary(left, right))
    raise _unsupported(node)


def evaluate(expression: str) -> int | float:
    """Evaluate an arithmetic expression safely and return the numeric result."""
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise InvalidArgumentsError(
            f"Expression too long ({len(expression)} characters, max {MAX_EXPRESSION_LENGTH})."
        )
    text = expression.strip()
    if not text:
        raise InvalidArgumentsError("Expression is empty.")
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise InvalidArgumentsError("Not a valid arithmetic expression.") from exc
    try:
        return _eval_node(tree)
    except ZeroDivisionError as exc:
        raise ToolExecutionError("Division by zero.") from exc
    except OverflowError as exc:
        raise ToolExecutionError("Result is too large.") from exc
    except RecursionError as exc:
        raise InvalidArgumentsError("Expression is nested too deeply.") from exc


def calculate(expression: str) -> str:
    """Tool entry point: evaluate `expression` and return the result as text."""
    result = evaluate(expression)
    if isinstance(result, int):
        return str(result)
    return format(result, ".12g")
