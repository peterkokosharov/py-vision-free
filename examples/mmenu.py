#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""py_vision_free mmenu: a menu bar that swaps itself for another complete menu bar.

Three bars share the same first entries: "Next menu" (a command entry on the
bar itself) and "Menu One / Two / Three" (a drop-down whose items switch to
that bar), followed by one bar-specific menu: File, Edit or Compile. The File
menu also holds a nested "Recent" submenu.

Run it (from the repository):

    python examples/mmenu.py

Keys: Alt-N (or F10, Enter) cycles the bars, Alt-M opens the menu list, Alt-F /
Alt-E / Alt-C open the bar-specific menu, Alt-X exits.

``build_mmenu(terminal)`` builds the application on any terminal, which is how
it can be driven headless; ``screen_snapshot()`` returns an 80x25 text
picture with File > Recent open.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from py_vision_free import CMD_USER, Application, Command, Event, Rect  # noqa: E402
from py_vision_free.color import detect_depth  # noqa: E402
from py_vision_free.events import EventKind, Mod, broadcast_event, key_event  # noqa: E402
from py_vision_free.keys import take_keys_arg  # noqa: E402
from py_vision_free.platform import open_terminal  # noqa: E402
from py_vision_free.platform.headless import HeadlessTerminal  # noqa: E402
from py_vision_free.widgets import (  # noqa: E402
    MenuBar,
    MenuItem,
    StaticText,
    StatusItem,
    StatusLine,
    SubMenu,
)
from py_vision_free.window import Window  # noqa: E402

# Commands: One, Two and Three pick a bar; Cycle moves to the next bar.
CM_ONE = CMD_USER + 100
CM_TWO = CMD_USER + 101
CM_THREE = CMD_USER + 102
CM_CYCLE = CMD_USER + 110
CM_NOTHING = CMD_USER + 111
CM_RECENT_1 = CMD_USER + 120
CM_RECENT_2 = CMD_USER + 121
CM_RECENT_3 = CMD_USER + 122
CM_MM_CHANGE_MENU = CMD_USER + 130  # broadcast to the bar; ``info`` is the bar number

NUMBERS = ("One", "Two", "Three")


class MultiMenuBar(MenuBar):
    """A menu bar holding several complete menus and showing one at a time.

    A ``CM_MM_CHANGE_MENU`` broadcast with an index in ``info`` swaps the shown
    entries (closing any open menu); an index out of range is ignored.
    """

    def __init__(self, bounds: Rect, menus: list[list[SubMenu | MenuItem]]):
        super().__init__(bounds, menus[0])
        self.menus = menus
        self.current_menu = 0

    def switch_to(self, index: int) -> None:
        if not 0 <= index < len(self.menus) or index == self.current_menu:
            return
        if self.active:
            self.close()
        self.current_menu = index
        self.submenus = self.menus[index]
        self.draw_view()

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.BROADCAST and ev.command == CM_MM_CHANGE_MENU:
            self.switch_to(ev.info)
            ev.clear()
            return
        super().handle_event(ev)


def build_bar(width: int) -> MultiMenuBar:
    def common(number: int) -> list:
        return [
            MenuItem("~N~ext menu", CM_CYCLE),
            SubMenu(f"~M~enu {NUMBERS[number]}", [
                MenuItem("~O~ne", CM_ONE),
                MenuItem("~T~wo", CM_TWO),
                MenuItem("T~h~ree", CM_THREE),
            ]),
        ]

    file_menu = SubMenu("~F~ile", [
        MenuItem("~N~ew", CM_NOTHING),
        MenuItem("~O~pen", CM_NOTHING),
        MenuItem("~S~ave", CM_NOTHING),
        MenuItem("S~a~ve all", CM_NOTHING),
        MenuItem("-"),
        MenuItem("~R~ecent", submenu=[
            MenuItem("~1~ recent1.txt", CM_RECENT_1),
            MenuItem("~2~ recent2.txt", CM_RECENT_2),
            MenuItem("~3~ recent3.txt", CM_RECENT_3),
        ]),
    ])
    edit_menu = SubMenu("~E~dit", [
        MenuItem("Cu~t~", CM_NOTHING),
        MenuItem("~C~opy", CM_NOTHING),
        MenuItem("~P~aste", CM_NOTHING),
    ])
    compile_menu = SubMenu("~C~ompile", [
        MenuItem("~C~ompile", CM_NOTHING),
        MenuItem("~M~ake", CM_NOTHING),
        MenuItem("~L~ink", CM_NOTHING),
        MenuItem("~B~uild All", CM_NOTHING),
    ])
    return MultiMenuBar(Rect(0, 0, width, 1), [
        common(0) + [file_menu],
        common(1) + [edit_menu],
        common(2) + [compile_menu],
    ])


class MMenuApp(Application):
    def setup(self) -> None:
        w, h = self.screen.width, self.screen.height
        self.chosen: list[int] = []  # recent-file commands picked so far
        self.set_menu_bar(build_bar(w))
        self.set_status_line(StatusLine(Rect(0, h - 1, w, h), [
            StatusItem("Next menu", "Alt+N", CM_CYCLE),
            StatusItem("Exit", "Alt+X", Command.QUIT),
            StatusItem("Menu", "F10", Command.MENU),
        ]))
        self.note = StaticText(Rect(2, 1, 40, 5), self._note_text(), role="window")
        win = Window(Rect(20, 4, 62, 12), "Multiple menus")
        win.insert(self.note)
        self.desktop.insert(win)
        self.desktop.focus_child(win)

    def _note_text(self) -> str:
        n = self.menubar.current_menu if self.menubar is not None else 0
        return f"Menu bar {NUMBERS[n]} is showing.\n\nAlt-N shows the next one."

    def show_bar(self, index: int) -> None:
        """Ask the bar to switch, the way an application would: by broadcast."""
        self.put_event(broadcast_event(CM_MM_CHANGE_MENU, index))

    def handle_own_command(self, ev: Event) -> None:
        if ev.kind == EventKind.COMMAND and not self.command_enabled(ev.command):
            return
        if CM_ONE <= ev.command <= CM_THREE and ev.kind == EventKind.COMMAND:
            self.show_bar(ev.command - CM_ONE)
            ev.clear()
        elif ev.command == CM_CYCLE and ev.kind == EventKind.COMMAND:
            self.show_bar((self.menubar.current_menu + 1) % len(self.menubar.menus))
            ev.clear()
        elif ev.command == CM_NOTHING and ev.kind == EventKind.COMMAND:
            ev.clear()  # the File/Edit/Compile items do nothing in this demo
        elif ev.kind == EventKind.COMMAND and CM_RECENT_1 <= ev.command <= CM_RECENT_3:
            self.chosen.append(ev.command)
            ev.clear()
        else:
            super().handle_own_command(ev)

    def handle_event(self, ev: Event) -> None:
        super().handle_event(ev)
        if self.note.text != self._note_text():
            self.note.text = self._note_text()
            self.screen.dirty = True


def build_mmenu(terminal, theme: str = "classic") -> MMenuApp:
    """Build the application on ``terminal`` (real or headless)."""
    return MMenuApp(terminal, theme=theme)


def screen_snapshot(width: int = 80, height: int = 25) -> str:
    """A plain-text picture of the screen with File > Recent open."""
    app = build_mmenu(HeadlessTerminal(width, height))
    app.terminal.feed_events(key_event("F", Mod.ALT), key_event("R"))
    while app.pump():
        pass
    app.redraw()
    return "\n".join(row.rstrip() for row in app.screen.back.snapshot())


def main() -> int:
    take_keys_arg(sys.argv)  # --keys NAME picks the key profile
    terminal = open_terminal()
    terminal.depth = detect_depth()
    build_mmenu(terminal).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
