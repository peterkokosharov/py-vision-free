# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""POSIX terminal backend (termios + select).

Raw mode on ``/dev/tty`` (or stdin), the alternate screen, SGR mouse and
bracketed paste; input bytes go through the shared :class:`VTInputDecoder`.
A ``SIGWINCH`` self-pipe turns resizes into events and ``wake()`` writes the
same pipe so a worker thread can break a blocked ``select``. A lone ESC is
promoted to an ``Esc`` key only once a fixed deadline (50 ms after the last
byte of the pending sequence) has passed; a wake or a short app timer only
shortens one wait and never flushes a sequence early. ``SIGCONT`` (after
``kill -STOP`` and ``fg``) uses the same pipe: raw mode and the alternate screen
are set again and the screen is repainted. The tty attributes the program found
are read once, at the first ``start``, and put back at every ``stop``.

Parts follow ideas in magiblot/tvision's ``termio.cpp``/``sigwinch.cpp``
(Copyright 2019-2025 magiblot, MIT); no code is translated.
"""

from __future__ import annotations

import contextlib
import os
import sys
import time
from collections.abc import Callable
from typing import Any

from ..events import Event, resize_event
from .termprofile import TermProfile
from .vtinput import VTInputDecoder

_ESC_TIMEOUT = 0.05  # seconds to wait before a lone ESC becomes an Esc key


def resolve_pending_escape(decoder: VTInputDecoder,
                           read_more: Callable[[], bytes]) -> list[Event]:
    """Decide a buffered lone ``ESC`` versus a continuing CSI/SS3/Alt sequence.

    ``decoder`` must have a pending escape (see
    :meth:`VTInputDecoder.pending_escape`). ``read_more`` is called exactly once
    and returns whatever continuation bytes arrived within the escape timeout,
    or ``b""`` on timeout. With bytes we feed them (completing the sequence or
    forming ``Alt+key``); on timeout we flush the pending ESC to an ``Esc`` key.

    The decision is pure with respect to ``read_more``, so tests drive it with a
    fake instead of a real ``select``. :meth:`PosixTerminal.read` itself uses
    the deadline logic (``_escape_wait``/``_flush_if_due``) instead, because a
    ``select`` that returns without tty bytes is not proof the timeout passed.
    """
    data = read_more()
    if data:
        return decoder.feed(data)
    return decoder.flush()


@contextlib.contextmanager
def _sigttou_blocked():
    """Block SIGTTOU in the calling thread (any thread may): a terminal call from a
    background process group then goes through instead of stopping the process."""
    if sys.platform == "win32":
        yield
        return
    import signal

    if not hasattr(signal, "pthread_sigmask"):  # a POSIX without it: nothing to block
        yield
        return
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTTOU})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


class PosixTerminal:
    """The terminal backend for Linux and macOS: raw tty mode through termios, VT output, SIGWINCH
    resize."""

    is_headless = False
    profile: TermProfile | None = None  # set by __init__

    # Set in __init__. Declared here so the type checker knows them on Windows too,
    # where __init__ refuses to run and its body is not analyzed.
    _select: Any  # the select, termios and tty modules (seams for tests)
    _termios: Any
    _tty: Any
    _fd: int
    _own_fd: bool
    _wake_r: int
    _wake_w: int
    _decoder: VTInputDecoder
    _old_attrs: list[Any] | None
    _started: bool
    _saved = False  # the original tty attributes have been read (once)
    _dirty = False  # start() changed the tty; stop() has something to undo

    def __init__(self) -> None:
        if sys.platform == "win32":
            raise RuntimeError("PosixTerminal is not available on Windows")
        import select
        import termios
        import tty

        self._select = select
        self._termios = termios
        self._tty = tty
        try:
            self._fd = os.open("/dev/tty", os.O_RDWR)
            self._own_fd = True
        except OSError:
            self._fd = sys.stdin.fileno()
            self._own_fd = False
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_r, False)
        self.profile = TermProfile.from_env(dict(os.environ), sys.platform)
        self._decoder = VTInputDecoder(self.profile)
        self._clock: Callable[[], float] = time.monotonic  # injectable for tests
        self._esc_deadline: float | None = None
        self._old_attrs = None
        self._started = False
        self.depth = self.profile.colour_depth

    def _mouse_on(self) -> bool:
        return self.profile is None or self.profile.mouse_enabled

    def start(self) -> None:
        """Enter raw mode, switch to the alternate screen, enable mouse and paste reports.

        The tty settings the program found are read only at the first start; after a
        shell escape the terminal is first taken back into our process group."""
        if sys.platform == "win32":
            raise RuntimeError("PosixTerminal is not available on Windows")
        import signal

        if self._saved:
            self._reclaim_foreground()
        else:
            self._old_attrs = self._termios.tcgetattr(self._fd)
            self._saved = True
        self._dirty = True
        self._tty.setraw(self._fd)
        self.write(self._enter_sequence())
        for name, handler in (("SIGWINCH", self._on_winch), ("SIGCONT", self._on_cont)):
            try:  # noqa: SIM105 (the except clause carries the reason)
                signal.signal(getattr(signal, name), handler)
            except (ValueError, OSError, AttributeError):
                pass  # not in the main thread
        self._started = True

    def _enter_sequence(self) -> str:
        mouse = "\x1b[?1000h\x1b[?1002h\x1b[?1006h" if self._mouse_on() else ""
        return "\x1b[?1049h\x1b[?25l" + mouse + "\x1b[?2004h"

    def _in_foreground(self) -> bool:
        if sys.platform == "win32":
            return True
        try:
            return os.tcgetpgrp(self._fd) == os.getpgrp()
        except OSError:
            return True  # no controlling tty: nothing to take back

    def _reclaim_foreground(self) -> None:
        """Make our process group the terminal's foreground group again.

        An interactive shell that put itself in the foreground and then died hard
        (``kill -9 $$``) cannot hand the terminal back; ``tcsetattr`` from a
        background group would stop us with SIGTTOU. ``tcsetpgrp`` with SIGTTOU
        blocked in this thread takes the terminal back."""
        if sys.platform == "win32" or self._in_foreground():
            return
        with _sigttou_blocked(), contextlib.suppress(OSError):
            os.tcsetpgrp(self._fd, os.getpgrp())

    def _on_winch(self, *_a) -> None:
        with contextlib.suppress(OSError):
            os.write(self._wake_w, b"W")

    def _on_cont(self, *_a) -> None:
        with contextlib.suppress(OSError):
            os.write(self._wake_w, b"C")

    def _resume(self) -> bool:
        """After SIGCONT (``kill -STOP`` then ``fg``): raw mode and the alternate screen
        again, since the parent shell had the terminal in the meantime. In the
        background nothing is touched (``fg`` sends SIGCONT once more). Returns True
        when it resumed (the caller then repaints)."""
        if not self._started or not self._in_foreground():
            return False
        errors = (OSError, getattr(self._termios, "error", OSError))
        with _sigttou_blocked(), contextlib.suppress(*errors):
            self._tty.setraw(self._fd)
        self.write(self._enter_sequence())
        return True

    def stop(self) -> None:
        """Restore the screen and the original tty settings. Safe to call more than once."""
        if self._started:
            mouse = "\x1b[?1006l\x1b[?1002l\x1b[?1000l" if self._mouse_on() else ""
            self.write("\x1b[0m\x1b[?2004l" + mouse + "\x1b[?25h\x1b[?1049l")
            self._drain_input()
        changed = self._started or self._dirty
        self._started = self._dirty = False
        if changed and self._old_attrs is not None:
            # TCSAFLUSH: wait for our reset sequences to go out and drop unread
            # input, so in-flight mouse reports / typed-ahead keys are not
            # echoed into the shell as garbage in front of its prompt. The saved
            # attributes stay for the next start (the shell may change the tty).
            self._termios.tcsetattr(self._fd, self._termios.TCSAFLUSH, self._old_attrs)

    def _drain_input(self) -> None:
        """Swallow input still in flight after mouse reporting was switched off
        (the release of the click that chose Quit, for one), while the tty is
        still raw. Bounded: a few short polls, never a wait on a quiet tty."""
        for _ in range(8):
            try:
                ready, _, _ = self._select.select([self._fd], [], [], 0.02)
                if not ready or not os.read(self._fd, 4096):
                    return
            except (OSError, ValueError):
                return

    def size(self) -> tuple[int, int]:
        """The tty size as ``(width, height)`` in cells; 80x25 when it cannot be read."""
        try:
            sz = os.get_terminal_size(self._fd)
            return max(1, sz.columns), max(1, sz.lines)
        except OSError:
            return 80, 25

    def _escape_wait(self, timeout: float | None) -> float | None:
        """Bound ``timeout`` by the pending-escape deadline, if any.

        When an ``ESC``-prefixed sequence is buffered, its deadline is set the
        first time we see it (``now + _ESC_TIMEOUT``); later waits only use what
        is left of it. With nothing pending the deadline is cleared and the
        caller's timeout is returned unchanged.
        """
        if not self._decoder.pending_escape():
            self._esc_deadline = None
            return timeout
        now = self._clock()
        if self._esc_deadline is None:
            self._esc_deadline = now + _ESC_TIMEOUT
        remaining = max(0.0, self._esc_deadline - now)
        return remaining if timeout is None else min(timeout, remaining)

    def _feed(self, data: bytes) -> list[Event]:
        """Feed tty bytes; new bytes restart the deadline of a pending escape."""
        events = self._decoder.feed(data)
        if self._decoder.pending_escape():
            self._esc_deadline = self._clock() + _ESC_TIMEOUT
        else:
            self._esc_deadline = None
        return events

    def _flush_if_due(self) -> list[Event]:
        """Turn a still-pending escape into ``Esc`` once its deadline passed.

        This is the only place a partial sequence is flushed. A ``select`` that
        returned early (wake pipe, SIGWINCH, a short app timer) leaves the
        buffered bytes alone, so a sequence split across such a wake-up still
        decodes correctly when its tail arrives.
        """
        if self._esc_deadline is None or not self._decoder.pending_escape():
            self._esc_deadline = None
            return []
        if self._clock() < self._esc_deadline:
            return []
        self._esc_deadline = None
        return self._decoder.flush()

    def read(self, timeout: float | None) -> list[Event]:
        """Wait up to ``timeout`` seconds for input and return the decoded events."""
        # A dangling ESC must resolve on its own schedule, not when the next,
        # unrelated key finally arrives (that would misread it as Alt+key), and
        # not merely because select() returned early for another reason.
        timeout = self._escape_wait(timeout)
        rlist, _, _ = self._select.select([self._fd, self._wake_r], [], [], timeout)
        events: list[Event] = []
        resized = False
        if self._wake_r in rlist:
            try:
                data = os.read(self._wake_r, 4096)
            except OSError:
                data = b""
            resumed = b"C" in data and self._resume()
            resized = b"W" in data or resumed  # a resize event repaints everything
        if self._fd in rlist:
            try:
                data = os.read(self._fd, 4096)
            except OSError:
                data = b""
            if not data:
                # End of file or hang-up: select() would report the fd readable
                # again at once and the main loop would spin at full CPU.
                raise EOFError("terminal input closed")
            events.extend(self._feed(data))
        events.extend(self._flush_if_due())
        if resized:
            w, h = self.size()
            events.append(resize_event(w, h))
        return events

    def write(self, text: str) -> None:
        """Write the VT string to the tty, encoded as UTF-8."""
        data = memoryview(text.encode("utf-8", "replace"))
        while data:
            data = data[os.write(self._fd, data):]  # os.write may be partial

    def wake(self) -> None:
        """Break a blocked ``read`` by writing to the wake pipe."""
        with contextlib.suppress(OSError):
            os.write(self._wake_w, b".")

    def set_clipboard(self, text: str) -> None:
        """Put ``text`` on the clipboard through the OSC 52 escape sequence."""
        import base64

        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.write(f"\x1b]52;c;{b64}\x07")
