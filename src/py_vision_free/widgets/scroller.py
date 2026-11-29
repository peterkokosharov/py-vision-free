# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Scroller: a view onto a larger area, kept in step with scroll bars.

The scroller shows a window of ``bounds.width`` x ``bounds.height`` cells onto
an area of ``limit`` cells; ``delta`` is the top-left corner of the visible
part. Up to two :class:`~py_vision_free.widgets.scrollbar.ScrollBar` views are
linked (horizontal and vertical). Subclasses draw their content from
``self.delta``; this base class draws nothing.

The two directions of the link never loop: a bar changing calls the scroller
(``on_change``), which only updates ``delta``; ``scroll_to`` writes the new
value into the bars once and the bars' answer finds ``delta`` already current.

Keys when focused: arrows scroll by one, PageUp/PageDown by a view height minus
one, Home goes to the top-left corner and End to the bottom-right corner.
Deliberate differences from Turbo Vision: the base scroller handles keys (TV
leaves that to subclasses), and the bars stay visible whatever the focus.
"""

from __future__ import annotations

from ..events import Event, EventKind, Mod
from ..geometry import Point, Rect
from ..views import Option, View
from .scrollbar import ScrollBar


class Scroller(View):
    """Base of views that show a larger area: ``delta`` (scroll offset), ``limit`` (size) and the
    linked ``h_bar`` / ``v_bar``."""

    def __init__(self, bounds: Rect, h_bar: ScrollBar | None = None,
                 v_bar: ScrollBar | None = None):
        super().__init__(bounds)
        self.options |= Option.SELECTABLE
        self.delta = Point(0, 0)
        self.limit = Point(0, 0)
        self.h_bar = h_bar
        self.v_bar = v_bar
        for bar in (h_bar, v_bar):
            if bar is None:
                continue
            if bar.on_change is not None and getattr(bar.on_change, "__self__", None) is not self:
                raise ValueError("scroll bar is already linked to another view")
            bar.on_change = self._bar_changed

    # -- geometry -----------------------------------------------------------

    def _max_delta(self) -> Point:
        """The largest delta: the limit less the visible size, never negative."""
        return Point(max(0, self.limit.x - self.bounds.width),
                     max(0, self.limit.y - self.bounds.height))

    def set_limit(self, x: int, y: int) -> None:
        """Set the size of the whole area. The bars get their new range (the
        delta is clamped into it)."""
        self.limit = Point(max(0, x), max(0, y))
        top = self._max_delta()
        page_x = max(1, self.bounds.width - 1)
        page_y = max(1, self.bounds.height - 1)
        # No bar: clamp the delta by hand. With bars: set_params clamps their
        # value and tells us through on_change.
        if self.h_bar is None:
            self.delta = Point(min(self.delta.x, top.x), self.delta.y)
        else:
            self.h_bar.set_params(self.h_bar.value, top.x, page_x)
        if self.v_bar is None:
            self.delta = Point(self.delta.x, min(self.delta.y, top.y))
        else:
            self.v_bar.set_params(self.v_bar.value, top.y, page_y)
        self.draw_view()

    def change_bounds(self, new_bounds: Rect) -> None:
        """Move/resize the view and re-clamp the scroll limit."""
        super().change_bounds(new_bounds)
        self.set_limit(self.limit.x, self.limit.y)

    def scroll_to(self, x: int, y: int) -> None:
        """Move the visible part to ``(x, y)``, clamped to ``0 .. limit - size``.
        The linked bars follow."""
        top = self._max_delta()
        x = max(0, min(x, top.x))
        y = max(0, min(y, top.y))
        if self.h_bar is not None:
            self.h_bar.set_params(x, self.h_bar.max_value, self.h_bar.page_step)
        else:
            self.delta = Point(x, self.delta.y)
        if self.v_bar is not None:
            self.v_bar.set_params(y, self.v_bar.max_value, self.v_bar.page_step)
        else:
            self.delta = Point(self.delta.x, y)
        self.draw_view()

    def _bar_changed(self, _value: int) -> None:
        """A linked bar moved: take both values as the new delta."""
        x = self.h_bar.value if self.h_bar is not None else self.delta.x
        y = self.v_bar.value if self.v_bar is not None else self.delta.y
        if (x, y) != (self.delta.x, self.delta.y):
            self.delta = Point(x, y)
            self.draw_view()

    # -- keys ---------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind != EventKind.KEY or ev.mods != Mod.NONE:
            return
        d, top = self.delta, self._max_delta()
        page = max(1, self.bounds.height - 1)
        target = {
            "Left": (d.x - 1, d.y), "Right": (d.x + 1, d.y),
            "Up": (d.x, d.y - 1), "Down": (d.x, d.y + 1),
            "PageUp": (d.x, d.y - page), "PgUp": (d.x, d.y - page),
            "PageDown": (d.x, d.y + page), "PgDn": (d.x, d.y + page),
            "Home": (0, 0), "End": (top.x, top.y),
        }.get(ev.key)
        if target is not None:
            self.scroll_to(*target)
            ev.clear()
