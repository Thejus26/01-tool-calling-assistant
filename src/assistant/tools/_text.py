"""Shared cleaning for text that comes from an outside service and goes into the model's context."""

from __future__ import annotations

import unicodedata

# Unicode categories removed from outside text: format characters (zero-width space, bidi
# controls, tag characters), surrogates, private use and unassigned code points. Control
# characters become spaces. ZWJ/ZWNJ are format characters too; see `_joins_letter` for when
# they are kept.
_DROPPED_CATEGORIES = frozenset({"Cf", "Cs", "Co", "Cn"})
_JOINERS = frozenset({0x200C, 0x200D})
# Invisible characters that are NOT format characters, so the category check misses them:
# combining grapheme joiner, Hangul fillers, Khmer inherent vowels, Mongolian and general
# variation selectors, Braille blank. They can carry hidden text, so they are removed as well.
_HIDDEN_RANGES = (
    (0x034F, 0x034F),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x2800, 0x2800),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFFA0, 0xFFA0),
    (0xE0100, 0xE01EF),
)
_HIDDEN_CODE_POINTS = frozenset(
    code for low, high in _HIDDEN_RANGES for code in range(low, high + 1)
)


def _joins_letter(previous: str) -> bool:
    """Return True when a joiner after `previous` is meaningful text, not a hidden channel.

    ZWJ and ZWNJ are needed in Indic scripts (for example Malayalam chillu letters) and Persian,
    where they directly follow a non-ASCII letter or mark. Anywhere else (after ASCII, after
    another joiner, between emoji, at the start, or after any character that was removed) they
    are dropped, which also splits emoji ZWJ sequences.
    """
    return bool(previous) and not previous.isascii() and unicodedata.category(previous)[0] in "LM"


def _keep(char: str, previous: str) -> str:
    """Return what to emit for `char`: itself, a space, or "" when it is removed.

    `previous` is what was emitted for the previous character ("" when that one was removed).
    """
    category = unicodedata.category(char)
    if category == "Cc":
        return " "
    code = ord(char)
    if code in _JOINERS:
        return char if _joins_letter(previous) else ""
    if category in _DROPPED_CATEGORIES or code in _HIDDEN_CODE_POINTS:
        return ""
    return char


def sanitize(text: str, scan_limit: int) -> str:
    """Drop control and invisible characters from the first `scan_limit` chars; collapse spaces."""
    kept: list[str] = []
    previous = ""
    for char in text[:scan_limit]:
        previous = _keep(char, previous)
        kept.append(previous)
    return " ".join("".join(kept).split())


def clean_text(text: str, limit: int) -> str:
    """Sanitize `text` and cap it at `limit` characters."""
    # Scan a bounded prefix so a huge field cannot make this slow.
    return sanitize(text, limit * 8)[:limit].rstrip()
