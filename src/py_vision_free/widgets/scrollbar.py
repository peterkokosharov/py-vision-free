# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Scroll bar, usually linked to a list view."""

from __future__ import annotations

from collections.abc import Callable

from ..events import Event, EventKind
from ..geometry import Rect
from ..screen import DrawContext
from ..text import ARROW_DOWN, ARROW_LEFT, ARROW_RIGHT, ARROW_UP, SHADE_LIGHT, SHADE_MEDIUM
from ..views import View


class ScrollBar(View):
    """A vertical or horizontal scroll bar; ``set_params`` sets value, range and page,
    ``on_change`` reports moves."""

    VERTICAL = "v"
    HORIZONTAL = "h"

    def __init__(self, bounds: Rect, orientation: str = VERTICAL):
        super().__init__(bounds)
        self.orientation = orientation
        self.value = 0
        self.max_value = 0
        self.page_step = 1
        # Called as on_change(new_value) when the value actually changes
        # (the Python shape of Turbo Vision's cmScrollBarChanged broadcast).
        self.on_change: Callable[[int], None] | None = None
        self._press_part: str | None = None  # part under the held button
        self._dragging = False

    def set_params(self, value: int, max_value: int, page_step: int = 1) -> None:
        """Set value, maximum and page step (clamped); call on_change if the value moved."""
        old = self.value
        self.max_value = max(0, max_value)
        self.value = max(0, min(value, self.max_value))
        self.page_step = max(1, page_step)
        self.draw_view()
        if self.value != old and self.on_change is not None:
            self.on_change(self.value)

    def _thumb_pos(self, track_len: int) -> int:
        if self.max_value <= 0 or track_len <= 0:
            return 0
        return round(self.value / self.max_value * (track_len - 1))

    def draw(self, ctx: DrawContext) -> None:
        track = self.get_style("scrollbar")
        arrow = self.get_style("scrollbar.arrow")
        if self.orientation == self.VERTICAL:
            h = self.bounds.height
            ctx.put(0, 0, ARROW_UP, arrow)
            ctx.put(0, h - 1, ARROW_DOWN, arrow)
            track_len = h - 2
            for i in range(track_len):
                ctx.put(0, 1 + i, SHADE_LIGHT, track)
            if track_len > 0:
                ctx.put(0, 1 + self._thumb_pos(track_len), SHADE_MEDIUM, arrow)
        else:
            w = self.bounds.width
            ctx.put(0, 0, ARROW_LEFT, arrow)
            ctx.put(w - 1, 0, ARROW_RIGHT, arrow)
            track_len = w - 2
            for i in range(track_len):
                ctx.put(1 + i, 0, SHADE_LIGHT, track)
            if track_len > 0:
                ctx.put(1 + self._thumb_pos(track_len), 0, SHADE_MEDIUM, arrow)

    # -- mouse --------------------------------------------------------------

    def _length(self) -> int:
        """Size along the scroll axis, arrows included."""
        b = self.bounds
        return b.height if self.orientation == self.VERTICAL else b.width

    def _local_pos(self, ev: Event) -> int:
        """Mouse position along the scroll axis, relative to the bar."""
        o = self.abs_origin()
        if self.orientation == self.VERTICAL:
            return ev.mouse.y - o.y
        return ev.mouse.x - o.x

    def _part_at(self, pos: int) -> str:
        n = self._length()
        if pos <= 0:
            return "arrow-"
        if pos >= n - 1:
            return "arrow+"
        thumb = 1 + self._thumb_pos(n - 2)
        if pos < thumb:
            return "page-"
        if pos > thumb:
            return "page+"
        return "thumb"

    def _step(self, part: str) -> None:
        delta = {"arrow-": -1, "arrow+": 1,
                 "page-": -self.page_step, "page+": self.page_step}[part]
        self.set_params(self.value + delta, self.max_value, self.page_step)

    def _drag_to(self, pos: int) -> None:
        """Move the thumb under the mouse (TV: p clamped between the arrows)."""
        n = self._length()
        span = n - 3  # thumb travel in cells, same scale as _thumb_pos
        if span <= 0:
            return
        p = max(1, min(pos, n - 2))
        value = round((p - 1) * self.max_value / span)
        self.set_params(value, self.max_value, self.page_step)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.MOUSE_DOWN:
            # A new press starts clean (a lost UP must not leave stale state).
            self._dragging = False
            self._press_part = None
        if ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            part = self._part_at(self._local_pos(ev))
            if part == "thumb":
                self._dragging = True
            else:
                self._press_part = part
                self._step(part)
            ev.clear()
        elif ev.kind == EventKind.MOUSE_MOVE and self._dragging:
            if ev.buttons:
                self._drag_to(self._local_pos(ev))
            else:
                self._dragging = False
            ev.clear()
        elif ev.kind == EventKind.MOUSE_AUTO and self._press_part is not None:
            # Keep repeating only while the pointer stays on the pressed part.
            if self._part_at(self._local_pos(ev)) == self._press_part:
                self._step(self._press_part)
            ev.clear()
        elif ev.kind == EventKind.MOUSE_UP:
            held = self._dragging or self._press_part is not None
            self._dragging = False
            self._press_part = None
            if held:
                ev.clear()
