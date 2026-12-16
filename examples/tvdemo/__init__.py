# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""py_vision_free tvdemo: a Turbo-Vision-style demo, menus and gadgets.

The frame is complete (system menu, File, Edit, Search, Windows, Options, Help and
a status line). An item whose feature is not part of this demo is present but
DISABLED through the program's command set: it is greyed and cannot be chosen by
key, hot key or mouse.

Enabled:
  system menu  About..., Puzzle, Calendar, Ascii Table, Calculator, Event Viewer
               (Alt-0); each gadget is a window of its own module in this package
  File         Open... (F3: type a file name, a read-only viewer opens),
               Change Dir... (type a folder), DOS Shell on Windows / Shell (bash,
               zsh, sh) elsewhere (the user's shell in this console until EXIT,
               ``Program.run_shell``), Exit (Alt-X)
  Windows      Resize/move (Ctrl-F5), Zoom (F5), Next (F6), Previous (Shift-F6),
               Close (Alt-F3), Tile, Cascade  -- greyed while the desktop is empty;
               the demo starts with three gadget windows (calculator, calendar,
               puzzle)
  Options      Mouse... (swap the buttons, double-click speed)
  menu bar     a memory count and a clock at its right end
  Help         Contents, Index, Previous topic; F1 on any window, dialog or menu
               item opens the help topic of that context (tvdemo.en.help.txt);
               System info... (OS, CPU, memory, user, folder, PATH and the other
               environment variables, secrets masked: sysinfo.py, sysinfo_view.py)
  About        also shows the user name and the operating system

Disabled:
  Edit         Undo, Cut, Copy, Paste, Clear (no editor window in this demo)
  Search       Find..., Replace..., Search again (the same)
  Options      Colors..., Background..., Desktop > Save and Retrieve desktop

Run it (from the repository):

    python examples/tvdemo            # or: python -m tvdemo  (from examples/)

``build_tvdemo(terminal, now=...)`` builds the application on any terminal, which is how
it can be driven headless (the clock is injected); ``screen_snapshot()`` returns an
80x25 text picture with two windows open and the Windows menu dropped down.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from py_vision_free import CMD_USER, Application, Command, Event, Rect  # noqa: E402
from py_vision_free.app import shell_menu_label  # noqa: E402
from py_vision_free.color import detect_depth  # noqa: E402
from py_vision_free.events import EventKind, Mod, key_event  # noqa: E402
from py_vision_free.fspolicy import safe_display_name  # noqa: E402
from py_vision_free.help import HelpParseError, help_path_for, install_help, load, show_help  # noqa: E402
from py_vision_free.keys import take_keys_arg  # noqa: E402
from py_vision_free.platform import open_terminal  # noqa: E402
from py_vision_free.platform.headless import HeadlessTerminal  # noqa: E402
from py_vision_free.views import Grow  # noqa: E402
from py_vision_free.widgets import (
    MenuBar,
    MenuItem,
    StaticText,
    StatusItem,
    StatusLine,
    SubMenu,
    input_box,
    message_box,
)
from py_vision_free.widgets.msgbox import OK  # noqa: E402
from py_vision_free.window import Window  # noqa: E402

from .asciitable import AsciiWindow  # noqa: E402
from .calc import CalcWindow  # noqa: E402
from .eventview import EventViewer  # noqa: E402
from .fileview import FileWindow, load_lines  # noqa: E402
from .gadgets import ClockView, MemoryView  # noqa: E402
from .monthcal import CalendarWindow  # noqa: E402
from .mousedlg import MouseSettings, ask_mouse_settings, swap_buttons  # noqa: E402
from .puzzle import PuzzleWindow  # noqa: E402
from .sysinfo_view import about_line, show_sysinfo  # noqa: E402

# Application commands (the demo's own ids).
CM_ABOUT = CMD_USER + 1
CM_PUZZLE = CMD_USER + 2
CM_CALENDAR = CMD_USER + 3
CM_ASCII = CMD_USER + 4
CM_CALC = CMD_USER + 5
CM_EVENT_VIEW = CMD_USER + 6
CM_OPEN = CMD_USER + 7
CM_CHDIR = CMD_USER + 8
CM_DOS_SHELL = CMD_USER + 9
CM_UNDO = CMD_USER + 10
CM_CUT = CMD_USER + 11
CM_COPY = CMD_USER + 12
CM_PASTE = CMD_USER + 13
CM_CLEAR = CMD_USER + 14
CM_FIND = CMD_USER + 15
CM_REPLACE = CMD_USER + 16
CM_SEARCH_AGAIN = CMD_USER + 17
CM_MOUSE = CMD_USER + 18
CM_COLORS = CMD_USER + 19
CM_BACKGROUND = CMD_USER + 20
CM_SAVE_DESKTOP = CMD_USER + 21
CM_RESTORE_DESKTOP = CMD_USER + 22
CM_HELP_CONTENTS = CMD_USER + 23
CM_HELP_INDEX = CMD_USER + 24
CM_HELP_PREVIOUS = CMD_USER + 25
CM_SYSINFO = CMD_USER + 26

# Help context ids: the numbers written in tvdemo.en.help.txt.
HC_CONTENTS = 1
HC_KEYS = 2
HC_SYSTEM = 3
HC_FILE = 4
HC_OPEN = 5
HC_EDIT = 6
HC_WINDOWS = 7
HC_OPTIONS = 8
HC_MOUSE = 9
HC_COLORS = 10
HC_CALC = 11
HC_CALENDAR = 12
HC_ASCII = 13
HC_PUZZLE = 14
HC_EVENTS = 15
HC_HELP = 16
GADGET_HELP = {CM_CALC: HC_CALC, CM_CALENDAR: HC_CALENDAR, CM_ASCII: HC_ASCII,
               CM_PUZZLE: HC_PUZZLE, CM_EVENT_VIEW: HC_EVENTS}

# Features that are not part of this demo: disabled at start-up (see the module docs).
LATER_STEP_COMMANDS = (
    CM_UNDO, CM_CUT, CM_COPY, CM_PASTE, CM_CLEAR, CM_FIND, CM_REPLACE,
    CM_SEARCH_AGAIN, CM_COLORS, CM_BACKGROUND, CM_SAVE_DESKTOP, CM_RESTORE_DESKTOP,
)
# Window commands: only meaningful while the desktop holds a window.
WINDOW_COMMANDS = (Command.RESIZE, Command.ZOOM, Command.NEXT, Command.PREV, Command.CLOSE,
                   Command.TILE, Command.CASCADE)


def item(text: str, command: int, shortcut: str = "", width: int = 0,
         help_ctx: int = 0) -> MenuItem:
    """A menu item with a right-aligned shortcut reminder (the menu does not
    bind the key) and the help context F1 uses on it. ``width`` is ignored; the
    box sizes itself."""
    return MenuItem(text, command, shortcut=shortcut, help_ctx=help_ctx)


def build_menu_bar(width: int) -> MenuBar:
    return MenuBar(Rect(0, 0, width, 1), [
        SubMenu("≡", [  # the system menu
            item("~A~bout...", CM_ABOUT, help_ctx=HC_SYSTEM),
            MenuItem("-"),
            item("~P~uzzle", CM_PUZZLE, help_ctx=HC_PUZZLE),
            item("Ca~l~endar", CM_CALENDAR, help_ctx=HC_CALENDAR),
            item("Ascii ~T~able", CM_ASCII, help_ctx=HC_ASCII),
            item("~C~alculator", CM_CALC, help_ctx=HC_CALC),
            item("~E~vent Viewer", CM_EVENT_VIEW, "Alt+0", 24, HC_EVENTS),
        ]),
        SubMenu("~F~ile", [
            item("~O~pen...", CM_OPEN, "F3", 22, HC_OPEN),
            item("~C~hange Dir...", CM_CHDIR, help_ctx=HC_FILE),
            MenuItem("-"),
            item(shell_menu_label(), CM_DOS_SHELL, help_ctx=HC_FILE),
            item("E~x~it", Command.QUIT, "Alt+X", 22, HC_FILE),
        ]),
        SubMenu("~E~dit", [
            item("~U~ndo", CM_UNDO, help_ctx=HC_EDIT),
            MenuItem("-"),
            item("Cu~t~", CM_CUT, "Shift+Del", 22, HC_EDIT),
            item("~C~opy", CM_COPY, "Ctrl+Ins", 22, HC_EDIT),
            item("~P~aste", CM_PASTE, "Shift+Ins", 22, HC_EDIT),
            item("C~l~ear", CM_CLEAR, "Ctrl+Del", 22, HC_EDIT),
        ]),
        SubMenu("~S~earch", [
            item("{search} ~F~ind...", CM_FIND, help_ctx=HC_EDIT),
            item("{edit} ~R~eplace...", CM_REPLACE, help_ctx=HC_EDIT),
            item("{next} ~S~earch again", CM_SEARCH_AGAIN, help_ctx=HC_EDIT),
        ]),
        SubMenu("~W~indows", [
            item("~R~esize/move", Command.RESIZE, "Ctrl+F5", 22, HC_WINDOWS),
            item("~Z~oom", Command.ZOOM, "F5", 22, HC_WINDOWS),
            item("~N~ext", Command.NEXT, "F6", 22, HC_WINDOWS),
            item("~P~revious", Command.PREV, "Shift+F6", 22, HC_WINDOWS),
            item("~C~lose", Command.CLOSE, "Alt+F3", 22, HC_WINDOWS),
            item("~T~ile", Command.TILE, help_ctx=HC_WINDOWS),
            item("C~a~scade", Command.CASCADE, help_ctx=HC_WINDOWS),
        ]),
        SubMenu("~O~ptions", [
            item("~M~ouse...", CM_MOUSE, help_ctx=HC_MOUSE),
            item("~C~olors...", CM_COLORS, help_ctx=HC_COLORS),
            item("~B~ackground...", CM_BACKGROUND, help_ctx=HC_OPTIONS),
            MenuItem("-"),
            MenuItem("~D~esktop", help_ctx=HC_OPTIONS, submenu=[
                item("~S~ave desktop", CM_SAVE_DESKTOP, help_ctx=HC_OPTIONS),
                item("~R~etrieve desktop", CM_RESTORE_DESKTOP, help_ctx=HC_OPTIONS),
            ]),
        ]),
        SubMenu("~H~elp", [
            item("~C~ontents", CM_HELP_CONTENTS, help_ctx=HC_HELP),
            item("~I~ndex", CM_HELP_INDEX, "Shift+F1", 22, HC_HELP),
            item("~P~revious topic", CM_HELP_PREVIOUS, help_ctx=HC_HELP),
            MenuItem("-"),
            item("~K~eys...", Command.KEYS, help_ctx=HC_HELP),
            item("~S~ystem info...", CM_SYSINFO, help_ctx=HC_HELP),
        ]),
    ])


MOUSE_KINDS = (EventKind.MOUSE_DOWN, EventKind.MOUSE_UP, EventKind.MOUSE_MOVE,
               EventKind.MOUSE_WHEEL, EventKind.MOUSE_AUTO)
# Where each gadget window opens (x, y), on the 80 x 23 desktop of a standard screen.
GADGET_ORIGIN = {
    CM_CALC: (1, 1), CM_CALENDAR: (30, 1), CM_ASCII: (45, 2), CM_PUZZLE: (1, 10),
}
EVENT_VIEWER_SIZE = (58, 10)
START_GADGETS = (CM_CALC, CM_CALENDAR, CM_PUZZLE)


class TVDemoApp(Application):
    def __init__(self, terminal, theme: str = "classic",
                 now: Callable[[], datetime] = datetime.now,
                 memory: Callable[[], int] | None = None):
        self.now = now
        self.memory = memory
        self.mouse_settings = MouseSettings()
        super().__init__(terminal, theme=theme)

    def setup(self) -> None:
        w, h = self.screen.width, self.screen.height
        self.install_demo_help()
        self.set_menu_bar(build_menu_bar(w))
        self.set_status_line(StatusLine(Rect(0, h - 1, w, h), [
            StatusItem("Help", "F1", Command.HELP),
            StatusItem("Open", "F3", CM_OPEN),
            StatusItem("Exit", "Alt+X", Command.QUIT),
            StatusItem("Zoom", "F5", Command.ZOOM),
            StatusItem("Close", "Alt+F3", Command.CLOSE),
            StatusItem("Menu", "F10", Command.MENU),
        ]))
        # The clock and memory gadgets sit on top of the menu bar, at its right end.
        self.clock_view = ClockView(Rect(max(0, w - 10), 0, w, 1), self.now)
        self.clock_view.grow_mode = Grow.LO_X | Grow.HI_X
        self.insert(self.clock_view)
        self.memory_view = MemoryView(Rect(max(0, w - 20), 0, max(0, w - 10), 1),
                                      self.memory or sys.getallocatedblocks)
        self.memory_view.grow_mode = Grow.LO_X | Grow.HI_X
        self.insert(self.memory_view)
        self.disable_commands(LATER_STEP_COMMANDS)
        if self.help_file is None:  # no readable help file: the Help items stay grey
            self.disable_commands((Command.HELP, *HELP_COMMANDS))
        self.idle_handlers.append(self.update_window_commands)
        self.idle_handlers.append(self.clock_view.tick)
        self.idle_handlers.append(self.memory_view.tick)
        # Start with three gadget windows, so Tile, Cascade, Next and Previous show at once.
        for command in START_GADGETS:
            self.open_gadget(command)
        self.update_window_commands()

    def install_demo_help(self) -> None:
        """Load the help file that sits next to this module (best language for the
        environment, else English) and turn F1 into context help. A file that is
        missing or does not parse leaves the demo without help instead of failing."""
        self.help_ctx = HC_CONTENTS  # F1 where nothing is more specific
        path = help_path_for(Path(__file__).parent, "tvdemo")
        if path is None:
            return
        try:
            install_help(self, load(path))
        except (OSError, HelpParseError):
            self.help_file = None

    def update_window_commands(self) -> None:
        """Grey the window commands while the desktop has no window."""
        if self.desktop.windows():
            self.enable_commands(WINDOW_COMMANDS)
        else:
            self.disable_commands(WINDOW_COMMANDS)

    def open_window(self, title: str, rect: Rect, text: str = "") -> Window:
        win = Window(rect, title)
        if text:
            win.insert(StaticText(Rect(2, 1, rect.width - 2, rect.height - 2), text,
                                  role="window"))
        self.desktop.insert(win)
        self.desktop.focus_child(win)
        self.screen.dirty = True
        return win

    # -- gadgets -----------------------------------------------------------------

    def _fit(self, win: Window) -> None:
        """Move ``win`` so that it lies inside the desktop (a small screen)."""
        dw, dh = self.desktop.bounds.width, self.desktop.bounds.height
        b = win.bounds
        x = max(0, min(b.x1, dw - b.width))
        y = max(0, min(b.y1, dh - b.height))
        if (x, y) != (b.x1, b.y1):
            win.change_bounds(Rect(x, y, x + b.width, y + b.height))

    def _make_gadget(self, command: int) -> Window:
        if command == CM_EVENT_VIEW:
            ew, eh = EVENT_VIEWER_SIZE
            return EventViewer(Rect(20, 12, 20 + ew, 12 + eh))
        x, y = GADGET_ORIGIN[command]
        if command == CM_CALC:
            return CalcWindow(x, y)
        if command == CM_CALENDAR:
            return CalendarWindow(x, y, self.now)
        if command == CM_ASCII:
            return AsciiWindow(x, y)
        return PuzzleWindow(x, y)

    def open_gadget(self, command: int) -> Window:
        """Open the gadget window for ``command``; one that is open comes to the front."""
        kind = {CM_CALC: CalcWindow, CM_CALENDAR: CalendarWindow, CM_ASCII: AsciiWindow,
                CM_PUZZLE: PuzzleWindow, CM_EVENT_VIEW: EventViewer}[command]
        for win in self.desktop.windows():
            if type(win) is kind:
                self.desktop.focus_child(win)
                return win
        win = self._make_gadget(command)
        win.help_ctx = GADGET_HELP[command]
        self._fit(win)
        self.desktop.insert(win)
        self.desktop.focus_child(win)
        self.screen.dirty = True
        return win

    def open_file(self, path: Path) -> FileWindow | None:
        """Open a read-only viewer on ``path``; a message box says why if that fails."""
        name = safe_display_name(path.name)
        try:
            lines = load_lines(path)
        except (OSError, ValueError) as exc:
            reason = safe_display_name(getattr(exc, "strerror", None) or str(exc))
            message_box(self, f"Cannot open {name}:\n{reason}", "Open", OK)
            return None
        dw, dh = self.desktop.bounds.width, self.desktop.bounds.height
        step = len(self.desktop.windows()) % 5
        win = FileWindow(Rect(step * 2, step, min(dw, step * 2 + 70), min(dh, step + 20)),
                         path, lines)
        win.help_ctx = HC_OPEN
        self.desktop.insert(win)
        self.desktop.focus_child(win)
        self.screen.dirty = True
        return win

    def apply_mouse_settings(self, settings: MouseSettings) -> None:
        self.mouse_settings = settings
        self.DOUBLE_CLICK_TIME = settings.double_click_ms / 1000

    def _log_event(self, ev: Event) -> None:
        """Hand the event to the open event viewer (broadcasts are internal chatter)."""
        if ev.kind in (EventKind.NOTHING, EventKind.BROADCAST):
            return
        for win in self.desktop.windows():
            if isinstance(win, EventViewer):
                win.log(ev)

    # -- events ------------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        # Keep the window commands in step before every event, so a menu opened
        # by the next key already shows the right items.
        self.update_window_commands()
        self._log_event(ev)
        if self.mouse_settings.reverse and ev.kind in MOUSE_KINDS:
            ev.buttons = swap_buttons(ev.buttons)
        if (ev.kind == EventKind.KEY and ev.key == "0" and ev.mods == Mod.ALT
                and not self._modal_stack):
            ev.clear()
            self.open_gadget(CM_EVENT_VIEW)
            return
        super().handle_event(ev)

    def handle_own_command(self, ev: Event) -> None:
        if ev.kind == EventKind.COMMAND and ev.command in GADGET_COMMANDS | USER_COMMANDS:
            ev.clear()
            if not self._modal_stack:
                self._run_command(ev.command)
        elif ev.kind == EventKind.COMMAND and ev.command == CM_ABOUT:
            ev.clear()
            message_box(self, "py_vision_free demo\nMenus and gadgets\n\n"
                        f"{about_line()}\n\nMIT, Peter Kokosharov", "About", OK)
        else:
            super().handle_own_command(ev)

    def _run_command(self, command: int) -> None:
        if command in GADGET_COMMANDS:
            self.open_gadget(command)
        elif command == CM_OPEN:
            name = input_box(self, "Open file", "~N~ame", "", 255)
            if name and name.strip():
                self.open_file(Path.cwd() / name.strip())
        elif command == CM_CHDIR:
            folder = input_box(self, "Change directory", "~F~older", str(Path.cwd()), 255)
            if folder and folder.strip():
                try:
                    os.chdir(folder.strip())
                except OSError as exc:
                    message_box(self, f"Cannot change directory:\n{exc.strerror or exc}",
                                "Change Dir", OK)
        elif command == CM_DOS_SHELL:
            self.run_shell(name="the demo")
        elif command == CM_SYSINFO:
            show_sysinfo(self)
        elif command == CM_HELP_CONTENTS:
            show_help(self, topic="Contents")
        elif command == CM_HELP_INDEX:
            show_help(self, topic="Index")
        elif command == CM_HELP_PREVIOUS:
            show_help(self, topic=self.help_last or "Contents")
        elif command == CM_MOUSE:
            chosen_settings = ask_mouse_settings(self, self.mouse_settings)
            if chosen_settings is not None:
                self.apply_mouse_settings(chosen_settings)


GADGET_COMMANDS = frozenset({CM_CALC, CM_CALENDAR, CM_ASCII, CM_PUZZLE, CM_EVENT_VIEW})
HELP_COMMANDS = (CM_HELP_CONTENTS, CM_HELP_INDEX, CM_HELP_PREVIOUS)
USER_COMMANDS = frozenset({CM_OPEN, CM_CHDIR, CM_DOS_SHELL, CM_MOUSE, CM_SYSINFO,
                           *HELP_COMMANDS})


def build_tvdemo(terminal, theme: str = "classic",
                 now: Callable[[], datetime] = datetime.now,
                 memory: Callable[[], int] | None = None) -> TVDemoApp:
    """Build the application on ``terminal`` (real or headless). ``now`` and
    ``memory`` replace the clock and the memory count, for tests and snapshots."""
    return TVDemoApp(terminal, theme=theme, now=now, memory=memory)


SNAPSHOT_TIME = datetime(2026, 1, 1, 12, 0, 0)


def screen_snapshot(width: int = 80, height: int = 25) -> str:
    """A plain-text picture of the screen: two windows open and the Windows
    menu dropped down (a fixed time and memory count, so the picture is stable)."""
    app = build_tvdemo(HeadlessTerminal(width, height), now=lambda: SNAPSHOT_TIME,
                       memory=lambda: 12345)
    app.open_window("Notes", Rect(3, 2, 42, 13), "A window on the desktop.")
    app.open_window("Report", Rect(24, 6, 70, 18), "Another window, in front.")
    app.terminal.feed_events(key_event("W", Mod.ALT))
    while app.pump():
        pass
    app.redraw()
    return "\n".join(row.rstrip() for row in app.screen.back.snapshot())


def main() -> int:
    take_keys_arg(sys.argv)  # --keys NAME picks the key profile
    terminal = open_terminal()
    terminal.depth = detect_depth()
    build_tvdemo(terminal).run()
    return 0
