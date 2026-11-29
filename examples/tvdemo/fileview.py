# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The file viewer gadget: a read-only text window on a Scroller.

``load_lines`` reads a file for display: the path must pass ``fspolicy.check_open`` (a
regular file, no device or pipe), the file may hold at most ``MAX_BYTES``, bytes that are
not UTF-8 show as U+FFFD, tabs become spaces up to the next multiple of 8, and a control
character, a BiDi control or a line/paragraph separator is replaced by a dot, so a file can
not send escape sequences to the terminal nor reorder the text on screen.
``FileViewer`` draws the lines and scrolls with the keys of its Scroller base; nothing can
be typed into it. It scrolls by screen columns, so wide characters stay aligned.
``FileWindow`` adds the frame (titled with the file name made safe) and two scroll bars.
"""

from __future__ import annotations

import re
from pathlib import Path

from py_vision_free.fspolicy import check_open, safe_display_name
from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.text import char_width, cut_to_width, str_width
from py_vision_free.views import Grow
from py_vision_free.widgets import ScrollBar, Scroller
from py_vision_free.window import Window

MAX_BYTES = 4 * 1024 * 1024
TAB = 8
_LINE_BREAK = re.compile(r"\r\n|\r|\n")  # not str.splitlines: it also splits on U+0085 and others


# BiDi embeddings, overrides, isolates and marks, and the Unicode line/paragraph separators.
_HIDDEN = set("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
              "\u2066\u2067\u2068\u2069\u2028\u2029")


def _clean(line: str) -> str:
    out = []
    for ch in line.expandtabs(TAB):
        unsafe = ch < " " or "\x7f" <= ch <= "\x9f" or ch in _HIDDEN
        out.append("·" if unsafe else ch)
    return "".join(out)


def _skip_columns(line: str, columns: int) -> str:
    """``line`` without its first ``columns`` screen columns (a cut wide character goes too)."""
    used = 0
    for index, ch in enumerate(line):
        if used >= columns:
            return line[index:]
        used += char_width(ch)
    return ""


def load_lines(path: Path) -> list[str]:
    """The lines of ``path`` ready to draw. ``OSError`` if it cannot be read,
    ``ValueError`` if it is refused or too big."""
    problem = check_open(path)
    if problem:
        raise ValueError(problem)
    with open(path, "rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name} is too large to view")
    text = data.decode("utf-8", errors="replace")
    lines = _LINE_BREAK.split(text)
    if lines and lines[-1] == "":
        lines.pop()  # the newline that ends the last line
    return [_clean(line) for line in lines]


class FileViewer(Scroller):
    def __init__(self, bounds: Rect, lines: list[str], h_bar: ScrollBar | None = None,
                 v_bar: ScrollBar | None = None):
        super().__init__(bounds, h_bar, v_bar)
        self.lines = lines
        self.set_limit(max((str_width(line) for line in lines), default=0), len(lines))

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style("window")
        w, h = self.bounds.width, self.bounds.height
        ctx.fill(Rect(0, 0, w, h), " ", style)
        for row in range(h):
            index = self.delta.y + row
            if index >= len(self.lines):
                break
            shown = _skip_columns(self.lines[index], self.delta.x)
            ctx.write_text(0, row, cut_to_width(shown, w), style)


class FileWindow(Window):
    def __init__(self, bounds: Rect, path: Path, lines: list[str]):
        super().__init__(bounds, safe_display_name(path.name))
        self.path = path
        w, h = bounds.width, bounds.height
        v_bar = ScrollBar(Rect(w - 1, 1, w, h - 2), ScrollBar.VERTICAL)
        h_bar = ScrollBar(Rect(1, h - 1, w - 1, h), ScrollBar.HORIZONTAL)
        self.viewer = FileViewer(Rect(1, 1, w - 1, h - 1), lines, h_bar, v_bar)
        self.viewer.grow_mode = Grow.HI_X | Grow.HI_Y
        v_bar.grow_mode = Grow.LO_X | Grow.HI_X | Grow.HI_Y
        h_bar.grow_mode = Grow.LO_Y | Grow.HI_Y | Grow.HI_X
        for child in (v_bar, h_bar, self.viewer):
            self.insert(child)
        self.focus_child(self.viewer)
