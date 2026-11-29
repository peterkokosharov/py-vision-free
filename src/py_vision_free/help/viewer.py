# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The help views: a scrolling topic viewer and the window around it.

:class:`HelpViewer` draws the layout of a topic (see ``HelpTopic.layout``) and
handles the reading keys:

====================  ====================================================
Tab / Shift+Tab       next / previous cross reference (wraps, scrolls to it)
Enter                 follow the selected reference
mouse click           select and follow a reference (one click: the touch
                      profile has no double click, so Turbo Vision's double
                      click is a deliberate difference)
Alt+F1, Backspace,    back to the previous topic; Alt+F1 is Turbo Vision's
Alt+Left              key, but consoles and desktops swallow it, hence two more
Shift+F1              the generated index
arrows, PgUp/PgDn,    scroll (the base ``Scroller``); the wheel scrolls too
Home/End
====================  ====================================================

History keeps at most 64 entries (topic, scroll position, selected reference); there
is no "forward", as in Turbo Vision. :class:`HelpWindow` is a movable, resizable
dialog so that ``Program.exec_view`` can run it modally; Esc closes it.
"""

from __future__ import annotations

from collections.abc import Callable

from ..events import MB_LEFT, Event, EventKind, Mod
from ..geometry import Rect
from ..screen import DrawContext
from ..text import cut_to_width, str_width
from ..views import Grow, Option
from ..widgets.scrollbar import ScrollBar
from ..widgets.scroller import Scroller
from ..window import Dialog
from .model import HelpFile, HelpTopic

MAX_HISTORY = 64
WHEEL_STEP = 3
ROLE_SELECTED = "help.ref.selected"


class HelpViewer(Scroller):
    """Shows one help topic with its cross-reference links; Tab moves between links, Enter follows
    one."""

    def __init__(self, bounds: Rect, help_file: HelpFile, topic: HelpTopic,
                 h_bar: ScrollBar | None = None, v_bar: ScrollBar | None = None):
        super().__init__(bounds, h_bar, v_bar)
        self.options |= Option.FIRST_CLICK
        self.help_file = help_file
        self.topic = topic
        self.selected: int | None = None  # index into topic.refs
        self.history: list[tuple[HelpTopic, int, int, int | None]] = []
        self.on_topic: Callable[[HelpTopic], None] | None = None  # told after every change
        self.layout = topic.layout(bounds.width)
        self._apply_layout()

    # -- showing topics -----------------------------------------------------

    def _apply_layout(self) -> None:
        self.layout = self.topic.layout(self.bounds.width)
        self.set_limit(self.layout.max_width, len(self.layout.lines))

    def _notify(self) -> None:
        if self.on_topic is not None:
            self.on_topic(self.topic)
        self.draw_view()

    def show(self, topic: HelpTopic, *, push: bool = True) -> None:
        """Show ``topic`` from its top; ``push`` remembers the current one for Back."""
        if push:
            self.history.append((self.topic, self.delta.x, self.delta.y, self.selected))
            if len(self.history) > MAX_HISTORY:
                del self.history[0]
        self.topic = topic
        self.selected = None
        self._apply_layout()
        self.scroll_to(0, 0)
        self._notify()

    def show_index(self) -> None:
        """Show the help index topic."""
        self.show(self.help_file.index_topic())

    def follow(self) -> None:
        """Show the topic the selected reference points to."""
        if self.selected is None:
            return
        refs = self.topic.refs
        if self.selected >= len(refs):
            return
        target = self.help_file.topic(refs[self.selected].target)
        if target is not None:
            self.show(target)

    def back(self) -> None:
        """Return to the previous topic, with its scroll position and selection."""
        if not self.history:
            return
        topic, x, y, selected = self.history.pop()
        self.topic = topic
        self._apply_layout()
        self.selected = selected
        self.scroll_to(x, y)
        self._notify()

    # -- selection ----------------------------------------------------------

    def select_ref(self, index: int | None) -> None:
        """Select the cross-reference at ``index`` (None for none) and scroll it into view."""
        self.selected = index
        self._reveal()
        self.draw_view()

    def _reveal(self) -> None:
        """Scroll so that the selected reference is inside the view."""
        hit = None if self.selected is None else self.layout.hit_for(self.selected)
        if hit is None:
            return
        row, col, width, _index = hit
        x, y = self.delta.x, self.delta.y
        if row < y:
            y = row
        elif row >= y + self.bounds.height:
            y = row - self.bounds.height + 1
        if col < x:
            x = col
        elif col + width > x + self.bounds.width:
            x = col + width - self.bounds.width
        self.scroll_to(x, y)

    def _step(self, direction: int) -> None:
        count = len(self.topic.refs)
        if not count:
            return
        if self.selected is None:
            self.select_ref(0 if direction > 0 else count - 1)
        else:
            self.select_ref((self.selected + direction) % count)

    def change_bounds(self, new_bounds: Rect) -> None:
        """Resize the viewer and re-wrap the topic to the new width."""
        super().change_bounds(new_bounds)
        self._apply_layout()  # the wrapping depends on the width
        self._reveal()

    # -- drawing ------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        w, h = self.bounds.width, self.bounds.height
        ctx.fill(Rect(0, 0, w, h), " ", self.get_style("help.text"))
        for row in range(h):
            index = self.delta.y + row
            if index >= len(self.layout.lines):
                break
            col = -self.delta.x
            for text, role in self.layout.lines[index]:
                ctx.write_text(col, row, text, self.get_style(role))
                col += str_width(text)
        if self.selected is not None:
            hit = self.layout.hit_for(self.selected)
            if hit is not None and self.delta.y <= hit[0] < self.delta.y + h:
                refs = self.topic.refs
                text = cut_to_width(refs[self.selected].text, hit[2])
                ctx.write_text(hit[1] - self.delta.x, hit[0] - self.delta.y, text,
                               self.get_style(ROLE_SELECTED))

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.MOUSE_DOWN:
            self._click(ev)
        elif ev.kind == EventKind.MOUSE_WHEEL:
            self.scroll_to(self.delta.x, self.delta.y - ev.wheel * WHEEL_STEP)
            ev.clear()
        elif ev.kind == EventKind.KEY:
            self._key(ev)

    def _click(self, ev: Event) -> None:
        if not ev.buttons & MB_LEFT:
            return
        o = self.abs_origin()
        row = ev.mouse.y - o.y + self.delta.y
        col = ev.mouse.x - o.x + self.delta.x
        for hit_row, hit_col, width, index in self.layout.hits:
            if hit_row == row and hit_col <= col < hit_col + width:
                self.select_ref(index)
                self.follow()
                ev.clear()
                return

    def _key(self, ev: Event) -> None:
        key, mods = ev.key, ev.mods
        if key == "Tab" and mods in (Mod.NONE, Mod.SHIFT):
            self._step(-1 if mods == Mod.SHIFT else 1)
        elif key == "Enter" and mods == Mod.NONE:
            self.follow()
        elif ((key == "F1" and mods == Mod.ALT) or (key == "Left" and mods == Mod.ALT)
              or (key == "Backspace" and mods == Mod.NONE)):
            self.back()
        elif key == "F1" and mods == Mod.SHIFT:
            self.show_index()
        else:
            super().handle_event(ev)
            return
        ev.clear()


class HelpWindow(Dialog):
    """A help window: the viewer with two scroll bars, titled ``Help - <topic>``."""

    def __init__(self, bounds: Rect, help_file: HelpFile, topic: HelpTopic):
        super().__init__(bounds, "")
        self.resizable = True  # a dialog is neither by default; help is both
        self.zoomable = True
        self.default_command = None  # Enter belongs to the viewer
        w, h = bounds.width, bounds.height
        v_bar = ScrollBar(Rect(w - 1, 1, w, h - 2), ScrollBar.VERTICAL)
        h_bar = ScrollBar(Rect(1, h - 1, w - 1, h), ScrollBar.HORIZONTAL)
        self.viewer = HelpViewer(Rect(1, 1, w - 1, h - 1), help_file, topic, h_bar, v_bar)
        self.viewer.grow_mode = Grow.HI_X | Grow.HI_Y
        v_bar.grow_mode = Grow.LO_X | Grow.HI_X | Grow.HI_Y
        h_bar.grow_mode = Grow.LO_Y | Grow.HI_Y | Grow.HI_X
        for child in (v_bar, h_bar, self.viewer):
            self.insert(child)
        self.focus_child(self.viewer)
        self.viewer.on_topic = self._set_title
        self._set_title(topic)

    def _set_title(self, topic: HelpTopic) -> None:
        self.title = f"Help - {topic.title}"
        self.draw_view()

