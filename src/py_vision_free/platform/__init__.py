# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""Platform backends and the common Terminal interface.

A ``Terminal`` hides the console differences behind a small surface:

    start()                 enter raw mode, alt screen, mouse on, hide cursor
    stop()                  restore exactly what start() changed
    size() -> (w, h)        current window size in cells
    read(timeout) -> list   pending events, waiting at most ``timeout`` seconds
    write(text)             send a VT string for one frame
    wake()                  break a blocked read() from another thread
    set_clipboard(text)     best-effort system clipboard
    is_headless             True for the in-memory test terminal
"""

from __future__ import annotations

import sys
from typing import Protocol

from ..events import Event


class Terminal(Protocol):
    """What the program needs from a terminal backend (Windows console, POSIX tty, headless)."""

    is_headless: bool

    def start(self) -> None:
        """Enter raw mode, switch to the alternate screen, enable the mouse and hide the cursor."""
    def stop(self) -> None:
        """Restore exactly what ``start`` changed. Safe to call more than once."""
    def size(self) -> tuple[int, int]:
        """The current window size as ``(width, height)`` in cells."""
    def read(self, timeout: float | None) -> list[Event]:
        """Return the pending events, waiting at most ``timeout`` seconds (None waits forever)."""
    def write(self, text: str) -> None:
        """Send a VT string (one frame) to the terminal."""
    def wake(self) -> None:
        """Break a blocked ``read`` from another thread."""
    def set_clipboard(self, text: str) -> None:
        """Put ``text`` on the system clipboard, best effort."""


def open_terminal() -> Terminal:
    """Pick the right real backend for this OS.

    Tests use :class:`py_vision_free.platform.headless.HeadlessTerminal` directly
    instead of calling this.
    """
    if sys.platform == "win32":
        from .win32 import Win32Terminal

        return Win32Terminal()
    from .posix import PosixTerminal

    return PosixTerminal()
