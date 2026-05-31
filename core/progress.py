"""Terminal progress bar."""

from __future__ import annotations

import os
import re
import sys


def _wcwidth(c: str) -> int:
    """Return the terminal display width of a single character."""
    if c in ("\n", "\r", "\b", "\t"):
        return 0
    # CJK Unified Ideographs, CJK Extensions, fullwidth forms, etc.
    cp = ord(c)
    if (
        (0x1100 <= cp <= 0x115F)       # Hangul Jamo
        or (0x2329 <= cp <= 0x232A)    # Angle brackets
        or (0x2E80 <= cp <= 0x303E)    # CJK Radicals Supplement, Kangxi, CJK Strokes
        or (0x3041 <= cp <= 0x33BF)    # Hiragana, Katakana, Bopomofo, Hangul, CJK Compatibility
        or (0x3400 <= cp <= 0x4DBF)    # CJK Extension A
        or (0x4E00 <= cp <= 0x9FFF)    # CJK Unified Ideographs
        or (0xA000 <= cp <= 0xA4CF)    # Yi
        or (0xAC00 <= cp <= 0xD7AF)    # Hangul Syllables
        or (0xF900 <= cp <= 0xFAFF)    # CJK Compatibility Ideographs
        or (0xFE10 <= cp <= 0xFE19)    # Vertical forms
        or (0xFE30 <= cp <= 0xFE6F)    # CJK Compatibility Forms
        or (0xFF00 <= cp <= 0xFF60)    # Fullwidth Forms
        or (0xFFE0 <= cp <= 0xFFE6)    # Fullwidth Signs
        or (0x20000 <= cp <= 0x2FFFF)  # CJK Extension B, etc.
        or (0x30000 <= cp <= 0x3FFFF)  # CJK Extension G, etc.
    ):
        return 2
    return 1


def _str_width(s: str) -> int:
    """Calculate terminal display width of a string."""
    return sum(_wcwidth(c) for c in s)


def progress_bar(
    iteration: int,
    total: int,
    prefix: str = "",
    suffix: str = "",
    decimals: int = 1,
    length: int | None = None,
    fill: str = "#",
    enabled: bool = True,
) -> None:
    """Print a single-line terminal progress bar with in-place refresh.

    Args:
        iteration: Current progress value.
        total: Final value (100%).
        prefix: Label before the bar.
        suffix: Text after the percentage.
        decimals: Decimal places for the percentage.
        length: Fixed bar width in characters (auto-detect if None).
        fill: Bar fill character.
        enabled: Suppress output when False.
    """
    if not enabled:
        return

    if not length:
        try:
            length = min(os.get_terminal_size().columns - 4, 100)
        except OSError:
            length = 78
    # Cap to reasonable range
    length = max(30, min(length, 120))

    percent = ("{0:." + str(decimals) + "f}").format(
        100 * (iteration / float(total))
    )

    full_prefix = f"{prefix} |"
    full_suffix = f"| {percent}% {suffix}"
    bar_len = length - _str_width(full_prefix) - _str_width(full_suffix)
    if bar_len < 10:
        bar_len = 10

    filled_len = int(bar_len * iteration // total)
    bar = fill * filled_len + " " * (bar_len - filled_len)

    # \r + ANSI clear-to-end-of-line → overwrite same line cleanly
    sys.stdout.write(f"\r\033[K{full_prefix}{bar}{full_suffix}")
    sys.stdout.flush()

    if iteration >= total:
        sys.stdout.write("\n")
        sys.stdout.flush()
