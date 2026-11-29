# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The event viewer gadget: a window that logs every event the program routes.

``describe_event`` turns an event into one line of plain text (``key Ctrl+Shift+F5``,
``mouse down (3,4) buttons=1``, ``command CLOSE``). The text never holds a control
character or BiDi control, because a key name keeps only printable characters and a
typed key's text goes through ``repr``; so a pasted escape sequence
cannot reach the terminal through the log. ``EventViewer`` is a window around a
:class:`~py_vision_free.widgets.terminal.Terminal` that keeps the last ``MAX_LINES`` lines. The
demo program feeds it each event before it is dispatched. Space pauses and resumes the log
(the title says so); ``C`` clears it.
"""

from __future__ import annotations

from py_vision_free.events import Command, Event, EventKind, Mod
from py_vision_free.geometry import Rect
from py_vision_free.views import Grow
from py_vision_free.widgets import ScrollBar, Terminal
from py_vision_free.window import Window

_MOUSE_KINDS = {
    EventKind.MOUSE_DOWN: "down", EventKind.MOUSE_UP: "up", EventKind.MOUSE_MOVE: "move",
    EventKind.MOUSE_WHEEL: "wheel", EventKind.MOUSE_AUTO: "auto",
}


def _plain(text: str) -> str:
    if text == " ":
        return "Space"
    # isprintable() is False for C0/C1 controls, BiDi and other format characters,
    # line separators and lone surrogates: none of them may reach the screen.
    return "".join(ch if ch.isprintable() else "?" for ch in text)


def _mods(mods: Mod) -> str:
    names = [name for flag, name in ((Mod.CTRL, "Ctrl"), (Mod.SHIFT, "Shift"), (Mod.ALT, "Alt"))
             if mods & flag]
    return "".join(name + "+" for name in names)


def _command_name(number: int) -> str:
    try:
        return Command(number).name
    except ValueError:
        return str(number)


def describe_event(ev: Event) -> str:
    """One line describing ``ev``."""
    kind = ev.kind
    if kind == EventKind.KEY:
        line = f"key {_mods(ev.mods)}{_plain(ev.key)}"
        if ev.text and ev.text != ev.key:
            line += f" text={ev.text!r}"
        return line
    if kind in _MOUSE_KINDS:
        where = f"mouse {_MOUSE_KINDS[kind]} ({ev.mouse.x},{ev.mouse.y})"
        if kind == EventKind.MOUSE_WHEEL:
            return f"{where} wheel={ev.wheel}"
        return f"{where} buttons={ev.buttons}"
    if kind == EventKind.COMMAND:
        return f"command {_command_name(ev.command)}"
    if kind == EventKind.BROADCAST:
        return f"broadcast {_command_name(ev.command)}"
    if kind == EventKind.PASTE:
        return f"paste {len(ev.text)} characters"
    if kind == EventKind.RESIZE and isinstance(ev.info, tuple):
        return f"resize {ev.info[0]}x{ev.info[1]}"
    return f"event {int(kind)}"


class EventViewer(Window):
    TITLE = "Event Viewer"
    MAX_LINES = 500

    def __init__(self, bounds: Rect):
        super().__init__(bounds, self.TITLE)
        self.paused = False
        w, h = bounds.width, bounds.height
        bar = ScrollBar(Rect(w - 2, 1, w - 1, h - 1), ScrollBar.VERTICAL)
        bar.grow_mode = Grow.LO_X | Grow.HI_X | Grow.HI_Y
        self.terminal = Terminal(Rect(1, 1, w - 2, h - 1), v_bar=bar, max_lines=self.MAX_LINES)
        self.terminal.grow_mode = Grow.HI_X | Grow.HI_Y
        self.insert(bar)
        self.insert(self.terminal)
        self.focus_child(self.terminal)

    @property
    def lines(self) -> list[str]:
        """The logged lines (the terminal's unfinished last line is left out)."""
        return self.terminal.lines[:-1]

    def log(self, ev: Event) -> None:
        if not self.paused:
            self.terminal.write(describe_event(ev) + "\n")

    def clear(self) -> None:
        self.terminal.clear()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.title = self.TITLE + (" (paused)" if paused else "")
        self.draw_view()

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE and self._grab is None:
            if ev.key in ("Space", " ") or ev.text == " ":
                self.set_paused(not self.paused)
                ev.clear()
                return
            if (ev.text or ev.key) in ("c", "C"):
                self.clear()
                ev.clear()
                return
        super().handle_event(ev)
