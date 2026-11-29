# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""List box with a focused item, scrolling and an optional linked scroll bar."""

from __future__ import annotations

from .._compat import UNSET, renamed_arg, renamed_attr
from ..events import Command, Event, EventKind, Mod
from ..geometry import Rect
from ..screen import DrawContext
from ..text import cut_to_width
from ..views import Option, State, View
from .scrollbar import ScrollBar


class ListBox(View):
    """A list of strings with a focused row (``focused_index``), the first shown
    row (``top``) and an optional vertical scroll bar ``v_bar`` (``scrollbar=``
    is its deprecated name). Enter emits ``Command.OK``."""

    def __init__(self, bounds: Rect, items: list[str] | None = None,
                 v_bar: ScrollBar | None = None, *, scrollbar: object = UNSET):
        v_bar = renamed_arg(type(self).__name__, "scrollbar", "v_bar", scrollbar, v_bar)
        super().__init__(bounds)
        self.items: list[str] = list(items) if items else []
        self.focused_index = 0
        self.top = 0
        self.v_bar = v_bar
        self.options |= Option.SELECTABLE | Option.FIRST_CLICK
        self._sync_scrollbar()

    def set_items(self, items: list[str], focus: int | None = None) -> None:
        """Show ``items``. The focused row stays where it was (clamped to the new
        length) and is scrolled into view, so a refresh after an edit does not
        jump to the top; ``focus`` (e.g. ``0`` for a new folder) sets it instead."""
        self.items = list(items)
        index = self.focused_index if focus is None else focus
        self.focused_index = max(0, min(index, len(self.items) - 1))
        if focus is not None:
            self.top = 0
        self._scroll_into_view()
        self.draw_view()

    @property
    def visible_rows(self) -> int:
        """The number of rows visible at once (at least 1)."""
        return max(1, self.bounds.height)

    def focused_item(self) -> str | None:
        """The focused item's text, or None if there is none."""
        if 0 <= self.focused_index < len(self.items):
            return self.items[self.focused_index]
        return None

    scrollbar = renamed_attr("ListBox", "scrollbar", "v_bar")

    def _sync_scrollbar(self) -> None:
        if self.v_bar is not None:
            self.v_bar.set_params(self.top, max(0, len(self.items) - self.visible_rows),
                                      self.visible_rows)

    def _scroll_into_view(self) -> None:
        if self.focused_index < self.top:
            self.top = self.focused_index
        elif self.focused_index >= self.top + self.visible_rows:
            self.top = self.focused_index - self.visible_rows + 1
        self.top = max(0, min(self.top, max(0, len(self.items) - self.visible_rows)))
        self._sync_scrollbar()

    def draw_item(self, ctx: DrawContext, row: int, index: int, text: str, style) -> None:
        """Override to colour items; default writes the padded text."""
        ctx.write_text(0, row, cut_to_width(text, self.bounds.width), style)

    def draw(self, ctx: DrawContext) -> None:
        focused_widget = bool(self.state & State.FOCUSED)
        base = self.get_style("list")
        sel = self.get_style("list.focused" if focused_widget else "list.selected")
        w, h = self.bounds.width, self.bounds.height
        ctx.fill(Rect(0, 0, w, h), " ", base)
        for row in range(h):
            index = self.top + row
            if index >= len(self.items):
                break
            style = sel if index == self.focused_index else base
            if index == self.focused_index:
                ctx.fill(Rect(0, row, w, row + 1), " ", style)
            self.draw_item(ctx, row, index, self.items[index], style)

    def _move(self, new_index: int) -> None:
        if not self.items:
            return
        self.focused_index = max(0, min(len(self.items) - 1, new_index))
        self._scroll_into_view()
        self.draw_view()

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE:
            key = ev.key
            if key == "Up":
                self._move(self.focused_index - 1)
            elif key == "Down":
                self._move(self.focused_index + 1)
            elif key == "PageUp":
                self._move(self.focused_index - self.visible_rows)
            elif key == "PageDown":
                self._move(self.focused_index + self.visible_rows)
            elif key == "Home":
                self._move(0)
            elif key == "End":
                self._move(len(self.items) - 1)
            elif key == "Enter":
                self.emit_command(Command.OK)
            else:
                return
            ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            oy = self.abs_origin().y
            self._move(self.top + (ev.mouse.y - oy))
            ev.clear()
        elif ev.kind == EventKind.MOUSE_WHEEL and self.abs_bounds().contains(ev.mouse):
            self._move(self.focused_index + (-1 if ev.wheel > 0 else 1))
            ev.clear()


class SortedListBox(ListBox):
    """A list box with type-ahead search over its (sorted) items.

    Each printable character extends a search prefix and focuses the first item
    that starts with it (case-insensitive). Backspace shortens the prefix. Any
    other key or a mouse click resets the search.
    """

    def __init__(self, bounds: Rect, items: list[str] | None = None,
                 v_bar: ScrollBar | None = None, *, scrollbar: object = UNSET):
        v_bar = renamed_arg(type(self).__name__, "scrollbar", "v_bar", scrollbar, v_bar)
        super().__init__(bounds, items, v_bar)
        self.search = ""

    def set_items(self, items: list[str], focus: int | None = None) -> None:
        """Show ``items`` (see :meth:`ListBox.set_items`) and drop the search prefix."""
        self.search = ""
        super().set_items(items, focus)

    def _find_prefix(self, prefix: str) -> int:
        low = prefix.lower()
        for i, item in enumerate(self.items):
            if item.lower().startswith(low):
                return i
        return -1

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            printable = (len(ev.text) == 1 and ev.text >= " "
                         and not ev.mods & (Mod.CTRL | Mod.ALT))
            if printable:
                new = self.search + ev.text
                index = self._find_prefix(new)
                if index >= 0:
                    self.search = new
                    self._move(index)
                ev.clear()
                return
            if ev.key == "Backspace" and ev.mods == Mod.NONE:
                if self.search:
                    self.search = self.search[:-1]
                    if self.search:
                        index = self._find_prefix(self.search)
                        if index >= 0:
                            self._move(index)
                    ev.clear()
                return
            self.search = ""
        elif ev.kind in (EventKind.MOUSE_DOWN, EventKind.MOUSE_WHEEL):
            self.search = ""
        super().handle_event(ev)
