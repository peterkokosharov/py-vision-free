# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Events, keys, modifiers and commands.

Keys are carried by *name* (``"Enter"``, ``"F1"``, ``"A"``, ``"Up"``) plus a
modifier bitmask, never as packed scan codes, so tables read naturally and
Alt-letter works regardless of keyboard layout. Commands are integers; the
standard set is an ``IntEnum`` and applications add their own at
``CMD_USER`` (1000) and above.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag
from typing import Any

from .geometry import Point


class Mod(IntFlag):
    """Modifier keys held with a key or mouse event (bit flags)."""

    NONE = 0
    SHIFT = 1
    CTRL = 2
    ALT = 4


class EventKind(IntEnum):
    """What an :class:`Event` carries: a key, mouse action, command, broadcast, paste or resize."""

    NOTHING = 0
    KEY = 1
    MOUSE_DOWN = 2
    MOUSE_UP = 3
    MOUSE_MOVE = 4
    MOUSE_WHEEL = 5
    COMMAND = 6
    BROADCAST = 7
    PASTE = 8
    RESIZE = 9
    MOUSE_AUTO = 10  # synthesized while a button stays held (TV's evMouseAuto)


# Mouse button bits.
MB_LEFT = 1
MB_RIGHT = 2
MB_MIDDLE = 4


class Command(IntEnum):
    """Standard command numbers (OK, CANCEL, QUIT, ...); applications number their own from
    ``CMD_USER``."""

    NONE = 0
    OK = 1
    CANCEL = 2
    QUIT = 3
    YES = 4
    NO = 5
    MENU = 6
    CLOSE = 7
    NEXT = 8
    PREV = 9
    LIST_ITEM_SELECTED = 10  # broadcast by a list viewer; info is the viewer
    HELP = 11
    COMMAND_SET_CHANGED = 12  # broadcast once at idle after enable/disable_commands
    TILE = 13  # desktop: tile the tileable windows
    CASCADE = 14  # desktop: cascade the tileable windows
    ZOOM = 15  # program: zoom or restore the front window
    RESIZE = 16  # program: start the keyboard move/resize mode on the front window
    TIMER_EXPIRED = 17  # broadcast when a one-shot timer fires; info is the timer id
    RELEASED_FOCUS = 18  # broadcast by an InputLine that lost the focus; info is the line
    RECORD_HISTORY = 19  # broadcast by a dialog accepted with OK/Yes: History views record
    CUT = 20  # editing commands: the focused Editor answers them (11a)
    COPY = 21
    PASTE = 22
    UNDO = 23
    CLEAR = 24  # delete the selection without touching the clipboard
    FIND = 25  # editor dialogs (11b): the focused Editor answers them
    REPLACE = 26
    SEARCH_AGAIN = 27  # repeat the last find or replace from the caret
    GOTO_LINE = 28
    ALL = 29  # the "All" answer of a confirm box (replace this and every other match)
    SAVE = 30  # file commands (11c): the focused EditWindow answers them
    SAVE_AS = 31
    FILE_OPEN = 32  # file dialog buttons (12): Open, Replace and Clear end the dialog with these
    FILE_REPLACE = 33
    FILE_CLEAR = 34
    KEYS = 35  # show the read-only Keys screen (active profile, every command with its key)
    KEYS_CHANGED = 36  # broadcast when the key profile, key availability or key names changed


CMD_USER = 1000  # application commands start here


@dataclass
class Event:
    kind: EventKind = EventKind.NOTHING
    key: str = ""
    mods: Mod = Mod.NONE
    text: str = ""
    mouse: Point = field(default_factory=Point)
    buttons: int = 0
    wheel: int = 0  # +1 up, -1 down
    command: int = 0
    info: Any = None
    double_click: bool = False  # MOUSE_DOWN only: second press of a double click
    _handled: bool = False

    def clear(self) -> None:
        """Mark the event handled (routing stops bubbling it)."""
        self._handled = True
        self.kind = EventKind.NOTHING

    @property
    def handled(self) -> bool:
        """True once the event has been consumed (or if it is an empty event)."""
        return self._handled or self.kind == EventKind.NOTHING

    # Convenience predicates ------------------------------------------------

    def is_key(self, name: str, mods: Mod = Mod.NONE) -> bool:
        """True if this is a key event for exactly this key name and modifiers."""
        return self.kind == EventKind.KEY and self.key == name and self.mods == mods

    def is_command(self, cmd: int) -> bool:
        """True if this is a command or broadcast event for ``cmd``."""
        return self.kind in (EventKind.COMMAND, EventKind.BROADCAST) and self.command == cmd


# --- Constructors ----------------------------------------------------------

def key_event(name: str, mods: Mod = Mod.NONE, text: str = "") -> Event:
    """A key event: ``name`` as in ``"Enter"`` or ``"A"``, ``mods``, and the typed ``text``."""
    return Event(kind=EventKind.KEY, key=name, mods=mods, text=text)


def command_event(cmd: int, info: Any = None) -> Event:
    """A command event for ``cmd`` with an optional ``info`` payload."""
    return Event(kind=EventKind.COMMAND, command=cmd, info=info)


def broadcast_event(cmd: int, info: Any = None) -> Event:
    """A broadcast event (sent to every view) for ``cmd`` with an optional ``info``."""
    return Event(kind=EventKind.BROADCAST, command=cmd, info=info)


def mouse_event(kind: EventKind, x: int, y: int, buttons: int = 0, wheel: int = 0,
                mods: Mod = Mod.NONE) -> Event:
    """A mouse event of ``kind`` at screen cell ``(x, y)``."""
    return Event(kind=kind, mouse=Point(x, y), buttons=buttons, wheel=wheel, mods=mods)


def paste_event(text: str) -> Event:
    """A bracketed-paste event carrying ``text``."""
    return Event(kind=EventKind.PASTE, text=text)


def resize_event(width: int, height: int) -> Event:
    """A terminal resize event to ``width`` x ``height`` cells."""
    return Event(kind=EventKind.RESIZE, info=(width, height))


# --- Mouse auto-repeat -----------------------------------------------------

class MouseAutoRepeat:
    """Generates MOUSE_AUTO events while a mouse button stays down.

    Feed every raw mouse event to :meth:`observe`; call :meth:`due` with the
    current time to collect the auto events that are owed. The first one comes
    after ``DELAY`` seconds, then one every ``INTERVAL`` seconds (Turbo Vision:
    8 ticks, then every tick, at 18.2 Hz). The clock is passed in so tests can
    drive it without sleeping.
    """

    DELAY = 0.44
    INTERVAL = 0.055

    def __init__(self) -> None:
        self._held: Event | None = None
        self._next = 0.0

    def observe(self, ev: Event, now: float) -> None:
        """Track a mouse event: start, update or stop auto-repeat for a held button."""
        if ev.kind == EventKind.MOUSE_DOWN and ev.buttons:
            self._held = Event(kind=EventKind.MOUSE_DOWN, mouse=ev.mouse,
                               buttons=ev.buttons, mods=ev.mods)
            self._next = now + self.DELAY
        elif ev.kind == EventKind.MOUSE_UP or (
                ev.kind == EventKind.MOUSE_MOVE and not ev.buttons):
            self._held = None
        elif ev.kind == EventKind.MOUSE_MOVE and self._held is not None:
            self._held.mouse = ev.mouse  # auto events follow the pointer

    def due(self, now: float) -> list[Event]:
        """At most one auto event per poll; the next one is owed INTERVAL later
        (a stalled loop never replays a burst)."""
        if self._held is None or now < self._next:
            return []
        self._next = now + self.INTERVAL
        return [Event(kind=EventKind.MOUSE_AUTO, mouse=self._held.mouse,
                      buttons=self._held.buttons, mods=self._held.mods)]

    def timeout(self, now: float) -> float | None:
        """Seconds until the next auto event is owed, or None if idle."""
        if self._held is None:
            return None
        return max(0.0, self._next - now)


# --- Key-name parsing helper ----------------------------------------------

def key_spec(spec: str) -> tuple[str, Mod]:
    """Parse ``"Alt+Q"`` / ``"Ctrl+Enter"`` into ``(name, mods)``."""
    parts = spec.split("+")
    if spec.endswith("+") and len(parts) >= 2:
        parts = [*parts[:-2], "+"]  # "Ctrl++": the key is the plus sign
    name = parts[-1]
    if len(name) == 1 and name.isalpha():
        name = name.upper()  # the decoders name letter keys in upper case
    mods = Mod.NONE
    for p in parts[:-1]:
        pl = p.strip().lower()
        if pl == "alt":
            mods |= Mod.ALT
        elif pl == "ctrl":
            mods |= Mod.CTRL
        elif pl == "shift":
            mods |= Mod.SHIFT
    return name, mods


# --- Thread-safe post queue ------------------------------------------------

class PostQueue:
    """A queue a worker thread uses to hand work to the UI thread.

    Items are either ready-made ``Event`` objects or zero-argument callables
    (run on the UI thread). ``wake`` is invoked after every put so the
    platform loop can break out of its wait.
    """

    def __init__(self, wake: Callable[[], None] | None = None):
        self._q: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._wake = wake
        self._lock = threading.Lock()

    def set_wake(self, wake: Callable[[], None]) -> None:
        """Set the callback that is called after each post to wake the main loop."""
        with self._lock:
            self._wake = wake

    def post(self, item: Event | Callable[[], None]) -> None:
        """Queue an event or callable (any thread) and wake the main loop."""
        self._q.put(item)
        with self._lock:
            wake = self._wake
        if wake is not None:
            wake()

    def drain(self) -> list[Any]:
        """Remove and return everything queued so far, oldest first."""
        out: list[Any] = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                break
        return out

    def empty(self) -> bool:
        """True if nothing is queued."""
        return self._q.empty()
