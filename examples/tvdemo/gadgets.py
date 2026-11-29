# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The clock and memory gadgets: one-line views that live in the menu bar and the status line.

``ClockView`` shows the time as ``HH:MM:SS``; ``MemoryView`` shows how many memory blocks the
Python interpreter holds (``sys.getallocatedblocks``, which every CPython has; it is a
cheap count, not a byte size). Both are refreshed by ``tick()`` from the program's idle
handler and redraw only when the text changed. The time and the count come from injected
callables, so tests do not depend on the real clock or heap.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import datetime

from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.text import cut_to_width
from py_vision_free.views import View


def format_clock(moment: datetime) -> str:
    return moment.strftime("%H:%M:%S")


def format_count(count: int) -> str:
    """A short count: exact below 10,000, then ``12k``, ``12M``."""
    if count < 10_000:
        return str(count)
    if count < 10_000_000:
        return f"{count // 1000}k"
    return f"{count // 1_000_000}M"


class _TextGadget(View):
    """A right-aligned one-line text that refreshes itself on ``tick``."""

    ROLE = "menu"

    def __init__(self, bounds: Rect):
        super().__init__(bounds)
        self.text = self.current()

    def current(self) -> str:
        raise NotImplementedError

    def tick(self) -> None:
        text = self.current()
        if text != self.text:
            self.text = text
            self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style(self.ROLE)
        width = self.bounds.width
        ctx.fill(Rect(0, 0, width, 1), " ", style)
        shown = cut_to_width(self.text, width)
        ctx.write_text(max(0, width - len(shown) - 1), 0, shown, style)


class ClockView(_TextGadget):
    def __init__(self, bounds: Rect, now: Callable[[], datetime] = datetime.now):
        self._now = now
        super().__init__(bounds)

    def current(self) -> str:
        return format_clock(self._now())


class MemoryView(_TextGadget):
    ROLE = "status"

    def __init__(self, bounds: Rect, source: Callable[[], int] = sys.getallocatedblocks):
        self._source = source
        super().__init__(bounds)

    def current(self) -> str:
        return "Mem " + format_count(self._source())
