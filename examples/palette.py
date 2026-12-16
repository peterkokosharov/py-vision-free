#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""py_vision_free palette: where a view's colours come from.

A view never owns colours; it asks for a named role ("button", "list.focused",
...) and the theme of the program it lives in answers. The Palette window shows
six roles with the foreground and background the current theme gives them, and
a seventh line that skips the theme and always draws purple on black. The menu
bar is made of command entries: About, Palette, Theme (switches to the next
built-in theme, so you see every line change at once except the last) and Exit.

Run it (from the repository):

    python examples/palette.py

Keys: Alt-P opens the window, Alt-T next theme, Alt-A about, Alt-X exits.

``build_palette(terminal)`` builds the application on any terminal, which is how
it can be driven headless; ``screen_snapshot()`` returns an 80x25 text
picture with the window open.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from py_vision_free import CMD_USER, Application, Command, Event, Rect  # noqa: E402
from py_vision_free.color import detect_depth  # noqa: E402
from py_vision_free.events import EventKind, Mod, key_event  # noqa: E402
from py_vision_free.keys import take_keys_arg  # noqa: E402
from py_vision_free.platform import open_terminal  # noqa: E402
from py_vision_free.platform.headless import HeadlessTerminal  # noqa: E402
from py_vision_free.screen import DrawContext  # noqa: E402
from py_vision_free.theme import THEMES, Style, get_theme  # noqa: E402
from py_vision_free.views import View  # noqa: E402
from py_vision_free.widgets import MenuBar, MenuItem, StatusItem, StatusLine, message_box  # noqa: E402
from py_vision_free.widgets.msgbox import OK  # noqa: E402
from py_vision_free.window import Window  # noqa: E402

CM_ABOUT = CMD_USER + 1
CM_PALETTE = CMD_USER + 2
CM_THEME = CMD_USER + 3

# The six roles shown, in order.
ROLES = ("window", "label.hotkey", "button", "button.focused", "list.focused",
         "input.selected")
# The last line ignores the theme: purple on black whatever the theme says.
BYPASS_STYLE = Style(0xAA00AA, 0x000000)

TEST_WIDTH = 46
TEST_HEIGHT = 11


class PaletteView(View):
    """Six lines coloured by theme roles and one that is not."""

    def draw(self, ctx: DrawContext) -> None:
        w = self.bounds.width
        for i, role in enumerate(ROLES):
            style = self.get_style(role)  # asked of the theme, every time
            text = f" role {role:<15} fg {style.fg:06X} bg {style.bg:06X} "
            ctx.fill(Rect(0, i, w, i + 1), " ", style)
            ctx.write_text(0, i, text[:w], style)
        text = " Fixed colour here, not from the theme"
        ctx.fill(Rect(0, len(ROLES), w, len(ROLES) + 1), " ", BYPASS_STYLE)
        ctx.write_text(0, len(ROLES), text[:w], BYPASS_STYLE)


class PaletteWindow(Window):
    """A small movable window, centred on the desktop, holding the view."""

    def __init__(self, desktop_width: int, desktop_height: int):
        x = max(0, (desktop_width - TEST_WIDTH) // 2)
        y = max(0, (desktop_height - TEST_HEIGHT) // 2)
        super().__init__(Rect(x, y, x + TEST_WIDTH, y + TEST_HEIGHT), "Palette",
                         zoomable=False, resizable=False)
        self.view = PaletteView(Rect(2, 2, TEST_WIDTH - 2, 3 + len(ROLES)))
        self.insert(self.view)


class PaletteApp(Application):
    def setup(self) -> None:
        w, h = self.screen.width, self.screen.height
        self.palette_view: PaletteView | None = None
        self.set_menu_bar(MenuBar(Rect(0, 0, w, 1), [
            MenuItem("~A~bout...", CM_ABOUT),
            MenuItem("~P~alette", CM_PALETTE),
            MenuItem("~T~heme", CM_THEME),
            MenuItem("E~x~it", Command.QUIT),
        ]))
        self.set_status_line(StatusLine(Rect(0, h - 1, w, h), [
            StatusItem("Palette", "Alt+P", CM_PALETTE),
            StatusItem("Theme", "Alt+T", CM_THEME),
            StatusItem("Exit", "Alt+X", Command.QUIT),
        ]))

    def open_palette(self) -> None:
        old = self.palette_view
        if old is not None and old.owner is not None and old.owner.owner is self.desktop:
            self.desktop.focus_child(old.owner)  # already open: bring it forward
            return
        win = PaletteWindow(self.desktop.bounds.width, self.desktop.bounds.height)
        self.palette_view = win.view
        self.desktop.insert(win)
        self.desktop.focus_child(win)
        self.screen.dirty = True

    def next_theme(self) -> None:
        names = list(THEMES)
        i = names.index(self.the_theme.name) if self.the_theme.name in names else -1
        self.the_theme = get_theme(names[(i + 1) % len(names)])
        self.screen.default_style = self.the_theme.style("desktop")
        self.screen.dirty = True

    def handle_own_command(self, ev: Event) -> None:
        if ev.kind != EventKind.COMMAND or not self.command_enabled(ev.command):
            super().handle_own_command(ev)
            return
        if ev.command == CM_ABOUT:
            ev.clear()
            message_box(self, "Palette demo\n\nA py_vision_free demo\nMIT, Peter Kokosharov",
                        "About", OK)
        elif ev.command == CM_PALETTE:
            ev.clear()
            self.open_palette()
        elif ev.command == CM_THEME:
            ev.clear()
            self.next_theme()
        else:
            super().handle_own_command(ev)


def build_palette(terminal, theme: str = "classic") -> PaletteApp:
    """Build the application on ``terminal`` (real or headless)."""
    return PaletteApp(terminal, theme=theme)


def screen_snapshot(width: int = 80, height: int = 25) -> str:
    """A plain-text picture of the screen with the Palette window open."""
    app = build_palette(HeadlessTerminal(width, height))
    app.terminal.feed_events(key_event("P", Mod.ALT))
    while app.pump():
        pass
    app.redraw()
    return "\n".join(row.rstrip() for row in app.screen.back.snapshot())


def main() -> int:
    take_keys_arg(sys.argv)  # --keys NAME picks the key profile
    terminal = open_terminal()
    terminal.depth = detect_depth()
    build_palette(terminal).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
