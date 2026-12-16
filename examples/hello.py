#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""py_vision_free hello: the classic tutorial shape.

A menu bar (File: Greeting..., New window, DOS Shell / Shell, System info..., Exit; Window: Tile, Cascade, Next,
Previous, Zoom, Resize/move, Close), a status line, a desktop that starts with
three small numbered windows (so Tile, Cascade, Next and Previous visibly do
something) and a Greeting dialog that says "Hello, World!".

Run it (from the repository):

    python examples/hello.py

Keys: F10 or Alt-F / Alt-W open the menus, arrows walk them, Enter chooses,
Esc closes. F4 opens another numbered window, F6 / Shift-F6 select the next /
previous one, Alt-1..9 a window by number, F5 zooms, Ctrl-F5 moves and resizes
with the arrows (Enter ends), Alt-F3 closes, Alt-X exits.

``build_hello(terminal)`` builds the application on any terminal, which is how
it can be driven headless; ``screen_snapshot()`` returns an 80x25 text
picture of it with the File menu dropped down.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from py_vision_free import CMD_USER, Application, Command, Event, Rect  # noqa: E402
from py_vision_free.app import shell_menu_label  # noqa: E402
from py_vision_free.color import detect_depth  # noqa: E402
from py_vision_free.events import key_event  # noqa: E402
from py_vision_free.keys import key_label, take_keys_arg  # noqa: E402
from py_vision_free.platform import open_terminal  # noqa: E402
from py_vision_free.platform.headless import HeadlessTerminal  # noqa: E402
from py_vision_free.widgets import (  # noqa: E402
    MenuBar,
    MenuItem,
    StaticText,
    StatusItem,
    StatusLine,
    SubMenu,
    message_box,
)
from py_vision_free.widgets.msgbox import OK_CANCEL  # noqa: E402
from py_vision_free.window import Window  # noqa: E402


def _load_sysinfo_view():
    """examples/tvdemo/sysinfo_view.py, loaded by path (the tvdemo package is not imported)."""
    import importlib.util

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tvdemo", "sysinfo_view.py")
    spec = importlib.util.spec_from_file_location("_hello_sysinfo_view", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

CM_GREETING = CMD_USER + 1
CM_NEW_WINDOW = CMD_USER + 2
CM_DOS_SHELL = CMD_USER + 3
CM_SYSINFO = CMD_USER + 4


def item(text: str, command: int, shortcut: str = "", width: int = 0) -> MenuItem:
    """A menu item with a right-aligned shortcut reminder (the menu does not
    bind the key). ``width`` is ignored; the box sizes itself."""
    return MenuItem(text, command, shortcut=shortcut)


def _window_text(n: int) -> str:
    """The text of window ``n``; it names the key that selects it when this terminal has one."""
    label = key_label(f"Alt+{n}") if n <= 9 else ""
    return f"Window number {n}.\n{label} selects it." if label else f"Window number {n}."


class HelloApp(Application):
    def setup(self) -> None:
        w, h = self.screen.width, self.screen.height
        self.set_menu_bar(MenuBar(Rect(0, 0, w, 1), [
            SubMenu("~F~ile", [
                item("~G~reeting...", CM_GREETING),
                item("~N~ew window", CM_NEW_WINDOW, "F4", 20),
                item(shell_menu_label(), CM_DOS_SHELL),
                item("S~y~stem info...", CM_SYSINFO),
                item("~K~eys...", Command.KEYS),
                MenuItem("-"),
                item("E~x~it", Command.QUIT, "Alt+X", 20),
            ]),
            SubMenu("~W~indow", [
                item("~T~ile", Command.TILE),
                item("C~a~scade", Command.CASCADE),
                item("~N~ext", Command.NEXT, "F6", 14),
                item("~P~revious", Command.PREV, "Shift+F6", 14),
                item("~Z~oom", Command.ZOOM, "F5", 14),
                item("~R~esize/move", Command.RESIZE, "Ctrl+F5", 14),
                item("~C~lose", Command.CLOSE, "Alt+F3", 14),
            ]),
        ]))
        self.set_status_line(StatusLine(Rect(0, h - 1, w, h), [
            StatusItem("Exit", "Alt+X", Command.QUIT),
            StatusItem("New", "F4", CM_NEW_WINDOW),
            StatusItem("Next", "F6", Command.NEXT),
            StatusItem("Close", "Alt+F3", Command.CLOSE),
            StatusItem("Menu", "F10", Command.MENU),
        ]))
        self.next_number = 1
        for _ in range(3):
            self.new_window()

    def open_window(self, title: str, text: str, rect: Rect | None = None) -> Window:
        win = Window(rect or Rect(28, 3, 72, 13), title)
        b = win.bounds
        win.insert(StaticText(Rect(2, 1, b.width - 2, b.height - 1), text, role="window"))
        self.desktop.insert(win)
        self.desktop.focus_child(win)
        self.screen.dirty = True
        return win

    def new_window(self) -> Window:
        """Open the next numbered window, a little below and right of the last one."""
        n = self.next_number
        self.next_number += 1
        dw, dh = self.desktop.bounds.width, self.desktop.bounds.height
        step = (n - 1) % 8
        x, y = min(2 + step * 6, max(0, dw - 34)), min(1 + step * 2, max(0, dh - 8))
        win = self.open_window(f"Window {n}",
                               _window_text(n),
                               Rect(x, y, x + 34, y + 8))
        if n <= 9:
            win.number = n
        return win

    def greet(self) -> None:
        message_box(self, "Hello, World!", "Greeting", OK_CANCEL)

    def show_sysinfo(self) -> None:
        """The System info dialog of tvdemo; an error box if its files are missing."""
        try:
            view = _load_sysinfo_view()
        except (OSError, ImportError, SyntaxError) as exc:
            reason = getattr(exc, "strerror", None) or exc
            message_box(self, f"Cannot load the demo module sysinfo_view.py:\n{reason}",
                        "System info")
            return
        view.show_sysinfo(self)

    def handle_own_command(self, ev: Event) -> None:
        if ev.command == CM_GREETING:
            ev.clear()
            self.greet()
        elif ev.command == CM_NEW_WINDOW:
            ev.clear()
            self.new_window()
        elif ev.command == CM_DOS_SHELL:
            ev.clear()
            self.run_shell(name="hello")
        elif ev.command == CM_SYSINFO:
            ev.clear()
            self.show_sysinfo()
        else:
            super().handle_own_command(ev)


def build_hello(terminal, theme: str = "classic") -> HelloApp:
    """Build the application on ``terminal`` (real or headless)."""
    return HelloApp(terminal, theme=theme)


def screen_snapshot(width: int = 80, height: int = 25) -> str:
    """A plain-text picture of the screen with the File menu dropped down."""
    app = build_hello(HeadlessTerminal(width, height))
    app.terminal.feed_events(key_event("F10"))
    while app.pump():
        pass
    app.redraw()
    return "\n".join(row.rstrip() for row in app.screen.back.snapshot())


def main() -> int:
    take_keys_arg(sys.argv)  # --keys NAME picks the key profile
    terminal = open_terminal()
    terminal.depth = detect_depth()
    build_hello(terminal).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
