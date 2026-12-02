"""Tests for the shared outside-text cleaner in `assistant.tools._text`."""

import pytest

from assistant.tools._text import clean_text, sanitize


def test_control_characters_become_single_spaces() -> None:
    assert clean_text("a\nb\t\tc\r\nd", 50) == "a b c d"


@pytest.mark.parametrize(
    "hidden",
    ["​", "‮", "⁠", "﻿", "͏", "ㅤ", "\U000e0041", "️"],
)
def test_invisible_characters_are_removed(hidden: str) -> None:
    assert clean_text(f"ab{hidden}cd", 50) == "abcd"


def test_joiner_is_kept_only_after_a_non_ascii_letter() -> None:
    assert clean_text("ന‍", 50) == "ന‍"
    assert clean_text("a‍b", 50) == "ab"
    assert clean_text("‍ab", 50) == "ab"


def test_result_is_capped_and_trailing_space_stripped() -> None:
    assert clean_text("ab cd", 3) == "ab"
    assert clean_text("x" * 100, 10) == "x" * 10


def test_only_a_bounded_prefix_is_scanned() -> None:
    assert sanitize("a" * 1000, 10) == "a" * 10
