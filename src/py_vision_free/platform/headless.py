# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""An in-memory terminal for tests and snapshots.

It never touches a real console: events are queued with :meth:`feed_events`
(or :meth:`feed_bytes`, decoded through the shared VT decoder), ``read``
returns and clears the queue without blocking, and ``write`` accumulates the
VT output so a round-trip test can replay it. ``read`` returns ``[]`` when the
queue is empty, which the application loop treats, in headless mode, as "no
more input" so a modal loop can never hang in a test.
"""

from __future__ import annotations

from ..events import Event, MouseAutoRepeat, resize_event
from .vtinput import VTInputDecoder


class HeadlessTerminal:
    """An in-memory terminal for tests: fed events, recorded output, never blocks (see the module)."""

    is_headless = True

    def __init__(self, width: int = 80, height: int = 25):
        self._width = width
        self._height = height
        self._queue: list[Event] = []
        self._script: list = []
        self.script_hold = False  # set by Program: events are waiting, release no script item
        self._decoder = VTInputDecoder()
        self.output: list[str] = []
        self.started = False
        self.stopped = False
        self.clipboard: str | None = None
        self.woken = 0
        self._auto = MouseAutoRepeat()
        self._auto_clock = 0.0

    # Terminal interface ----------------------------------------------------

    def start(self) -> None:
        """Mark the terminal as started; nothing else to set up."""
        self.started = True

    def stop(self) -> None:
        """Mark the terminal as stopped."""
        self.stopped = True

    def size(self) -> tuple[int, int]:
        """The simulated window size as ``(width, height)`` in cells."""
        return self._width, self._height

    def read(self, timeout: float | None) -> list[Event]:
        """Return the queued events (``timeout`` is ignored); scripted items go one per call."""
        evs = self._queue
        self._queue = []
        # Scripted items (see feed_script) are released only when nothing
        # else is waiting, one event per read, so they reach whatever modal
        # view is running at that moment. Not while the program still holds
        # posted or undispatched events (script_hold): the script item, a
        # callable that looks at the screen especially, comes after them.
        while self._script and not evs and not self.script_hold:
            item = self._script.pop(0)
            if callable(item):
                item()  # may feed events or look at the screen
                evs = self._queue
                self._queue = []
            else:
                self._auto.observe(item, self._auto_clock)
                evs = [item]
        return evs

    def write(self, text: str) -> None:
        """Record the VT string in ``output`` instead of showing it."""
        if text:
            self.output.append(text)

    def wake(self) -> None:
        """Count the wake-up in ``woken``; reads never block here."""
        self.woken += 1

    def set_clipboard(self, text: str) -> None:
        """Keep ``text`` in ``clipboard`` instead of the system clipboard."""
        self.clipboard = text

    # Test helpers ----------------------------------------------------------

    def feed_events(self, *events: Event) -> None:
        """Queue events for the next ``read``."""
        for ev in events:
            self._auto.observe(ev, self._auto_clock)
        self._queue.extend(events)

    def feed_script(self, items) -> None:
        """Queue a script: events (or callables) consumed ONE per read, i.e.
        one per pump cycle, and only when no other event is waiting. Unlike
        feed_events, the items are not all delivered to the first view that
        reads them: a dialog opened by an earlier event (exec_view) sees the
        later items. A callable runs when its turn comes (it may inspect the
        screen or feed more events); a turn that yields no event passes on to
        the next item, so the queue never looks drained while items remain."""
        self._script.extend(items)

    @property
    def script_pending(self) -> int:
        """The number of scripted items not yet consumed."""
        return len(self._script)

    def advance_auto_ticks(self, seconds: float) -> None:
        """Advance the virtual auto-repeat clock; queue MOUSE_AUTO events owed
        while a button is held. Never sleeps."""
        self._auto_clock += seconds
        self._queue.extend(self._auto.due(self._auto_clock))

    def feed_bytes(self, data: bytes) -> None:
        """Decode raw terminal input bytes and queue the resulting events."""
        for ev in self._decoder.feed(data):
            self._auto.observe(ev, self._auto_clock)
            self._queue.append(ev)

    def resize(self, width: int, height: int) -> None:
        """Set the simulated window size and queue a resize event."""
        self._width = width
        self._height = height
        self._queue.append(resize_event(width, height))

    def output_text(self) -> str:
        """Everything written so far, joined into one string."""
        return "".join(self.output)
