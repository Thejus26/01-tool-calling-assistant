"""Tests for the calculator tool: correctness, formatting, hostile input and registry use."""

from pathlib import Path

import pytest

from assistant.errors import InvalidArgumentsError, ToolExecutionError
from assistant.tools import calculator
from assistant.tools.calculator import (
    MAX_EXPRESSION_LENGTH,
    SCHEMA,
    calculate,
    evaluate,
)
from assistant.tools.registry import ToolRegistry


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 2", 4),
        ("(1234 * 5678) / 12", 1234 * 5678 / 12),
        ("-3 ** 2", -9),
        ("7 // 2", 3),
        ("7 % 3", 1),
        ("2 ** 10", 1024),
        ("1_000 + 1", 1001),
        ("  2 * 3  ", 6),
        ("+5", 5),
        ("2 ** -1", 0.5),
    ],
)
def test_correct_results(expression: str, expected: float) -> None:
    assert evaluate(expression) == expected


@pytest.mark.parametrize(
    ("expression", "text"),
    [
        ("2 + 2", "4"),
        ("10 / 4", "2.5"),
        ("2 ** 0.5", "1.41421356237"),
        ("0.1 + 0.2", "0.3"),
        ("10 / 2", "5"),
        ("7 // 2", "3"),
    ],
)
def test_output_formatting(expression: str, text: str) -> None:
    assert calculate(expression) == text


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo hi')",
        "().__class__.__bases__",
        "[x for x in range(10)]",
        "lambda: 1",
        "'a' * 10**9",
        "open('x')",
        "eval('1')",
        "abs(-1)",
        "x + 1",
        "'a' * 3",
        "True + 1",
        "1j * 2",
        "None",
        "[1][0]",
        "f'{1}'",
        "1 << 2",
        "2 @ 3",
        "~1",
        "1 < 2",
    ],
)
def test_hostile_or_unsupported_input_is_rejected(expression: str) -> None:
    with pytest.raises(InvalidArgumentsError):
        evaluate(expression)


def test_error_messages_are_model_readable() -> None:
    with pytest.raises(InvalidArgumentsError, match="function calls are not allowed"):
        evaluate("__import__('os')")
    with pytest.raises(InvalidArgumentsError, match="names and variables are not allowed"):
        evaluate("x + 1")
    with pytest.raises(InvalidArgumentsError, match="only numbers are allowed"):
        evaluate("'a' * 3")
    with pytest.raises(InvalidArgumentsError, match="Not a valid arithmetic expression"):
        evaluate("2 +")


@pytest.mark.parametrize("expression", ["9**9**9", "10**1000", "2 ** 101", "2 ** -101"])
def test_exponent_too_large_is_rejected(expression: str) -> None:
    with pytest.raises(InvalidArgumentsError, match="Exponent too large"):
        evaluate(expression)


def test_chained_powers_cannot_build_huge_integers() -> None:
    with pytest.raises(ToolExecutionError, match="too large"):
        evaluate("((9 ** 100) ** 100) ** 100")


def test_float_overflow_is_a_tool_execution_error() -> None:
    with pytest.raises(ToolExecutionError):
        evaluate("1e308 * 10")
    with pytest.raises(ToolExecutionError):
        evaluate("1e308 ** 2")


def test_negative_base_fractional_exponent_is_rejected() -> None:
    with pytest.raises(ToolExecutionError, match="not a real number"):
        evaluate("(-8) ** 0.5")


def test_expression_length_cap_boundary() -> None:
    at_cap = "+1" * (MAX_EXPRESSION_LENGTH // 2)
    assert len(at_cap) == MAX_EXPRESSION_LENGTH
    assert evaluate(at_cap) == MAX_EXPRESSION_LENGTH // 2

    too_long = at_cap + " "
    assert len(too_long) == MAX_EXPRESSION_LENGTH + 1
    with pytest.raises(InvalidArgumentsError, match="too long"):
        evaluate(too_long)


def test_deep_nesting_under_cap_evaluates() -> None:
    expression = "(" * 90 + "1" + ")" * 90
    assert len(expression) == 181
    assert evaluate(expression) == 1


def test_deep_nesting_over_cap_is_rejected_as_too_long() -> None:
    expression = "(" * 150 + "1" + ")" * 150
    with pytest.raises(InvalidArgumentsError, match="too long"):
        evaluate(expression)


def test_long_unary_chain_evaluates() -> None:
    assert evaluate("-" * 199 + "1") == -1
    assert evaluate("-" * 198 + "1") == 1


@pytest.mark.parametrize("expression", ["1 / 0", "1 // 0", "1 % 0", "1.0 / 0", "0 ** -1"])
def test_division_by_zero_is_a_tool_execution_error(expression: str) -> None:
    with pytest.raises(ToolExecutionError, match="Division by zero"):
        evaluate(expression)


@pytest.mark.parametrize("expression", ["", "   ", "\n\t"])
def test_empty_expression_is_rejected(expression: str) -> None:
    with pytest.raises(InvalidArgumentsError):
        evaluate(expression)


def test_null_byte_is_rejected_cleanly() -> None:
    with pytest.raises(InvalidArgumentsError):
        evaluate("1 +\x002")


def test_huge_literal_that_overflows_float_is_rejected() -> None:
    with pytest.raises(ToolExecutionError):
        evaluate("1e999")


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(SCHEMA, calculate)
    return reg


def test_registry_valid_call(registry: ToolRegistry) -> None:
    assert registry.execute("calculator", {"expression": "2 + 2"}) == "4"


@pytest.mark.parametrize(
    "arguments",
    [{}, {"expression": 5}, {"expression": ""}, {"expression": "1", "extra": 1}],
)
def test_registry_rejects_bad_arguments_before_running(arguments: dict[str, object]) -> None:
    # The stub raises AssertionError (wrapped as ToolExecutionError) if it is ever reached,
    # so InvalidArgumentsError proves schema validation ran first.
    def fail(expression: str) -> str:
        raise AssertionError("calculate must not run for schema-invalid arguments")

    reg = ToolRegistry()
    reg.register(SCHEMA, fail)
    with pytest.raises(InvalidArgumentsError):
        reg.execute("calculator", arguments)


def test_registry_tags_tool_errors_with_tool_name(registry: ToolRegistry) -> None:
    with pytest.raises(ToolExecutionError) as info:
        registry.execute("calculator", {"expression": "1 / 0"})
    assert info.value.tool_name == "calculator"


def test_source_has_no_eval_or_exec() -> None:
    source = Path(calculator.__file__).read_text(encoding="utf-8")
    assert "eval(" not in source
    assert "exec(" not in source
