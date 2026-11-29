# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The ASCII table gadget: 256 character codes in a 16 x 16 grid.

``AsciiView`` shows the codes 0-255 as the characters U+0000 to U+00FF; control
characters are drawn as a dot, never raw, so a terminal can not be driven by the table.
Arrow keys, Home and End, or a mouse click select a code; the line under the grid says
which one: decimal, hexadecimal and the character (``describe``).
"""

from __future__ import annotations

from collections.abc import Callable

from py_vision_free.events import Event, EventKind, Mod
from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.views import Option, View
from py_vision_free.window import Window

COLUMNS = 16
CODES = 256
CELL = 2
SHOWN_WIDTH = COLUMNS * CELL
GRID_HEIGHT = CODES // COLUMNS


def printable(code: int) -> str:
    """The character for ``code``, or a dot for a control character."""
    return "·" if code < 32 or 0x7F <= code <= 0x9F else chr(code)


class AsciiView(View):
    def __init__(self, bounds: Rect, on_select: Callable[[int], None] | None = None):
        super().__init__(bounds)
        self.options |= Option.SELECTABLE
        self.selected = 0
        self.on_select = on_select

    def describe(self) -> str:
        return f"{self.selected}  0x{self.selected:02X}  {printable(self.selected)}"

    def select(self, code: int) -> None:
        code = max(0, min(CODES - 1, code))
        if code != self.selected:
            self.selected = code
            if self.on_select is not None:
                self.on_select(code)
        self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        base = self.get_style("window")
        marked = self.get_style("list.focused")
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", base)
        for code in range(CODES):
            col, row = code % COLUMNS, code // COLUMNS
            style = marked if code == self.selected else base
            ctx.write_text(col * CELL, row, printable(code), style)
        ctx.write_text(0, GRID_HEIGHT, self.describe(), base)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE:
            target = {
                "Left": self.selected - 1, "Right": self.selected + 1,
                "Up": self.selected - COLUMNS, "Down": self.selected + COLUMNS,
                "Home": 0, "End": CODES - 1,
            }.get(ev.key)
            if target is not None:
                # An arrow at the edge of the grid stays put (no wrap to the next row).
                column = self.selected % COLUMNS
                if (ev.key == "Left" and column == 0) or (ev.key == "Right" and column == 15):
                    target = self.selected
                self.select(target)
                ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN:
            origin = self.abs_origin()
            col, row = (ev.mouse.x - origin.x) // CELL, ev.mouse.y - origin.y
            if 0 <= col < COLUMNS and 0 <= row < GRID_HEIGHT and ev.mouse.x >= origin.x:
                self.select(row * COLUMNS + col)
                ev.clear()


class AsciiWindow(Window):
    TITLE = "Ascii Table"

    def __init__(self, x: int, y: int):
        super().__init__(Rect(x, y, x + SHOWN_WIDTH + 2, y + GRID_HEIGHT + 4), self.TITLE,
                         zoomable=False, resizable=False)
        self.view = AsciiView(Rect(1, 1, 1 + SHOWN_WIDTH, 2 + GRID_HEIGHT))
        self.insert(self.view)
        self.focus_child(self.view)
