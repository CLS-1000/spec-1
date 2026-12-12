"""Terminal banner and status glyph for SPEC-1.

Shared CLS-1000 TUI mark, direction B ("bracket"): the four-gate glyph (U+259A),
the letter-spaced name in brackets, a hairline rule and a subtitle. Stdlib only.

    python -m spec1_core.tui_banner

    \u259a  [ S P E C - 1 ]
       ───────────────
       RESEARCH ENGINE

Rules it follows on its own:
- NO_COLOR set, or output is not a terminal -> no ANSI codes.
- Terminal narrower than the banner -> the one-line status form.
- Output encoding can't draw the glyph or rule -> plain ASCII fallback.
"""

from __future__ import annotations

import os
import shutil
import sys
from typing import TextIO

NAME = "SPEC-1"
SUBTITLE = "RESEARCH ENGINE"

# Four-gate block: one cell, upper-left + lower-right quadrants.
GLYPH = "\u259a"
GLYPH_ASCII = "#"
RULE_CHAR = "\u2500"
RULE_ASCII = "-"

_SPACED = " ".join(NAME)
_RULE_WIDTH = max(len(_SPACED) + 4, len(SUBTITLE))

# Mark + name, then the rule. The subtitle is added by banner().
BANNER = f"{GLYPH}  [ {_SPACED} ]\n   {RULE_CHAR * _RULE_WIDTH}"
BANNER_WIDTH = 3 + _RULE_WIDTH

_DIM = "\033[2m"
_BOLD = "\033[1m"
_RESET = "\033[0m"


def _use_color(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def _can_draw(stream: TextIO) -> bool:
    encoding = getattr(stream, "encoding", None) or "ascii"
    try:
        (GLYPH + RULE_CHAR).encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def status(stream: TextIO | None = None) -> str:
    """One-line form for a status bar or prompt, e.g. '\u259a SPEC-1'."""
    stream = stream or sys.stdout
    glyph = GLYPH if _can_draw(stream) else GLYPH_ASCII
    return f"{glyph} {NAME}"


def banner(stream: TextIO | None = None, width: int | None = None) -> str:
    """Boot banner, falling back to the status line when it won't fit."""
    stream = stream or sys.stdout
    if width is None:
        width = shutil.get_terminal_size((80, 24)).columns
    color = _use_color(stream)

    if width < BANNER_WIDTH:
        line = f"{status(stream)}  {SUBTITLE}"
        return f"{_BOLD}{line}{_RESET}" if color else line

    if _can_draw(stream):
        glyph, rule = GLYPH, RULE_CHAR * _RULE_WIDTH
    else:
        glyph, rule = GLYPH_ASCII, RULE_ASCII * _RULE_WIDTH
    head = f"{glyph}  [ {_SPACED} ]"
    if color:
        return (
            f"{_BOLD}{head}{_RESET}\n"
            f"   {_DIM}{rule}{_RESET}\n"
            f"   {_DIM}{SUBTITLE}{_RESET}"
        )
    return f"{head}\n   {rule}\n   {SUBTITLE}"


def print_banner(stream: TextIO | None = None) -> None:
    stream = stream or sys.stdout
    print(banner(stream), file=stream)


if __name__ == "__main__":
    print_banner()
    print()
    print(status())
