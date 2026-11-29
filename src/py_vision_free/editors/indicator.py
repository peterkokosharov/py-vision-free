# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Indicator: the caret position and the modified mark of an editor.

Drawn as ``"* 12:5"`` (line 12, column 5, text changed since it was loaded or
saved) or ``"  12:5"`` (unchanged). Lines and columns count from 1; the column
is the screen column, so a tab or a wide character counts for the cells it
fills. An :class:`~py_vision_free.editors.editor.Editor` given an indicator calls
:meth:`set_value` after every change of text, caret or modified flag.
"""

from __future__ import annotations

from ..geometry import Rect
from ..screen import DrawContext
from ..views import View


class Indicator(View):
    """Shows an editor's caret position as ``line:column`` and a mark when the text changed."""

    def __init__(self, bounds: Rect):
        super().__init__(bounds)
        self.line = 1
        self.column = 1
        self.modified = False

    @property
    def text(self) -> str:
        """The indicator text: a modified mark, then ``line:column``."""
        return f"{'*' if self.modified else ' '} {self.line}:{self.column}"

    def set_value(self, line: int, column: int, modified: bool) -> None:
        """Update the line, column and modified mark; redraw only if one changed."""
        if (line, column, modified) != (self.line, self.column, self.modified):
            self.line, self.column, self.modified = line, column, modified
            self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style("status")
        w = max(1, self.bounds.width)
        ctx.fill(Rect(0, 0, w, max(1, self.bounds.height)), " ", style)
        ctx.write_text(0, 0, self.text[:w], style)
