# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Base list viewer with Turbo Vision semantics (multi-column, focus, range).

Subclasses supply the item text through :meth:`ListViewer.get_text`. The viewer
tracks ``num_cols``, ``top_item``, ``focused`` and ``range``; it does not own
the items. Enter is not handled here (the owning dialog or a subclass does it);
Space selects the focused item by broadcasting ``Command.LIST_ITEM_SELECTED``
with the viewer as ``info``. ``v_bar`` (or ``h_bar``, for a multi-column list
that scrolls sideways) is the linked scroll bar that follows ``top_item``.
"""

from __future__ import annotations

from .._compat import UNSET, renamed_arg, renamed_attr
from ..events import Command, Event, EventKind, Mod, broadcast_event
from ..geometry import Rect
from ..screen import DrawContext
from ..text import cut_to_width
from ..views import Option, State, View
from .scrollbar import ScrollBar


class ListViewer(View):
    """A list of ``range`` items in ``num_cols`` columns with a focused item;
    subclasses provide :meth:`get_text`. ``scrollbar=`` is the deprecated name
    of ``v_bar``."""

    def __init__(self, bounds: Rect, num_cols: int = 1,
                 v_bar: ScrollBar | None = None, *, h_bar: ScrollBar | None = None,
                 scrollbar: object = UNSET):
        v_bar = renamed_arg(type(self).__name__, "scrollbar", "v_bar", scrollbar, v_bar)
        super().__init__(bounds)
        self.num_cols = max(1, num_cols)
        self.top_item = 0
        self.focused = 0
        self.range = 0
        self.v_bar = v_bar
        self.h_bar = h_bar
        self.options |= Option.SELECTABLE | Option.FIRST_CLICK

    # -- to be provided by subclasses ----------------------------------------

    def get_text(self, index: int, max_len: int) -> str:
        """Return the text of item ``index``, cut to ``max_len``; subclasses must override."""
        raise NotImplementedError("ListViewer subclasses must implement get_text")

    # -- geometry ------------------------------------------------------------

    @property
    def size_y(self) -> int:
        """The number of visible rows (at least 1)."""
        return max(1, self.bounds.height)

    def _col_width(self) -> int:
        return self.bounds.width // self.num_cols + 1

    # -- range and focus -----------------------------------------------------

    def set_range(self, new_range: int) -> None:
        """Set the number of items; reset focus if it fell outside, then redraw."""
        self.range = max(0, new_range)
        if self.focused >= self.range:
            self.focused = 0
            self._scroll_to(0)
        self._sync_scrollbar()
        self.draw_view()

    def focus_item(self, item: int) -> None:
        """Focus ``item`` (already valid) and scroll it into view."""
        self.focused = item
        self._scroll_to(item)
        self._sync_scrollbar()
        self.draw_view()

    def focus_item_num(self, item: int) -> None:
        """Clamp ``item`` into the range, then focus it."""
        if item < 0:
            item = 0
        elif item >= self.range and self.range > 0:
            item = self.range - 1
        if self.range > 0:
            self.focus_item(item)

    def _scroll_to(self, item: int) -> None:
        rows = self.size_y
        if item < self.top_item:
            self.top_item = item if self.num_cols == 1 else item - item % rows
        elif item >= self.top_item + rows * self.num_cols:
            if self.num_cols == 1:
                self.top_item = item - rows + 1
            else:
                self.top_item = item - item % rows - rows * (self.num_cols - 1)

    def select_item(self, item: int) -> None:
        """Announce that ``item`` was chosen (TV's cmListItemSelected)."""
        self.put_event(broadcast_event(Command.LIST_ITEM_SELECTED, self))

    scrollbar = renamed_attr("ListViewer", "scrollbar", "v_bar")

    def _bars(self) -> list[ScrollBar]:
        """The linked bars that follow ``top_item``."""
        return [bar for bar in (self.h_bar, self.v_bar) if bar is not None]

    def _sync_scrollbar(self) -> None:
        visible = self.size_y * self.num_cols
        for bar in self._bars():
            bar.set_params(self.top_item, max(0, self.range - visible), visible)

    # -- drawing -------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        has_focus = bool(self.state & State.FOCUSED)
        base = self.get_style("list")
        sel = self.get_style("list.focused" if has_focus else "list.selected")
        w, h = self.bounds.width, self.size_y
        ctx.fill(Rect(0, 0, w, h), " ", base)
        col_w = self._col_width()
        for col in range(self.num_cols):
            x0 = col * col_w
            for row in range(h):
                item = self.top_item + col * h + row
                if item >= self.range:
                    continue
                style = sel if item == self.focused else base
                if item == self.focused:
                    ctx.fill(Rect(x0, row, min(w, x0 + col_w - 1), row + 1), " ", style)
                text = cut_to_width(self.get_text(item, col_w - 1), col_w - 1)
                ctx.write_text(x0, row, text, style)
            if col < self.num_cols - 1:
                for row in range(h):
                    ctx.put(x0 + col_w - 1, row, "│", base)

    # -- events --------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            self._handle_key(ev)
        elif ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            origin = self.abs_origin()
            col = (ev.mouse.x - origin.x) // self._col_width()
            col = min(col, self.num_cols - 1)
            item = self.top_item + col * self.size_y + (ev.mouse.y - origin.y)
            self.focus_item_num(item)
            ev.clear()

    def _handle_key(self, ev: Event) -> None:
        key, mods = ev.key, ev.mods
        rows = self.size_y
        if mods == Mod.NONE:
            if key in ("Space", " "):
                self.select_item(self.focused)
                new = self.focused
            elif key == "Up":
                new = self.focused - 1
            elif key == "Down":
                new = self.focused + 1
            elif key == "Right" and self.num_cols > 1:
                new = self.focused + rows
            elif key == "Left" and self.num_cols > 1:
                new = self.focused - rows
            elif key == "PageDown":
                new = self.focused + rows
            elif key == "PageUp":
                new = self.focused - rows
            elif key == "Home":
                new = self.top_item
            elif key == "End":
                new = self.top_item + rows * self.num_cols - 1
            else:
                return
        elif mods == Mod.CTRL and key == "PageUp":
            new = 0
        elif mods == Mod.CTRL and key == "PageDown":
            new = self.range - 1
        else:
            return
        self.focus_item_num(new)
        ev.clear()
