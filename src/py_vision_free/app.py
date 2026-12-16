# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Program, Desktop, the main loop, modal exec_view, idle and resize.

The program is the root group: a menu/info bar on top, a desktop in the
middle and a status line at the bottom. ``run`` drives the real terminal;
``exec_view`` runs a nested modal loop until the inserted view calls
``end_modal``. Tests build a program on a :class:`HeadlessTerminal`, drive it
with ``put_event`` / ``pump`` and snapshot the screen buffer.

Worker threads never touch views. They hand work to the UI thread with
``post``; ``ask_from_thread`` goes one step further and blocks the worker
until the user has answered a modal dialog that the UI thread builds and runs
(or a cancel, a timeout or the end of the loop answered a default for them).
A dialog may also ask for an input grace window (``input_grace_ms``): while it
runs, keys and clicks are dropped, and type-ahead waiting when it opened is
discarded, so a key meant for another view cannot answer it by accident.

``run_shell`` is the "DOS Shell" of Turbo Vision: it hands the console to the
user's shell (``default_shell()``) until the user types EXIT, then takes the
terminal back and repaints everything.
"""

from __future__ import annotations

import contextlib
import logging
import math
import sys
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import keys as _keys
from .events import (
    Command,
    Event,
    EventKind,
    Mod,
    MouseAutoRepeat,
    PostQueue,
    broadcast_event,
    command_event,
)
from .geometry import Point, Rect
from .platform.keytranslate import KeyTranslator
from .screen import DrawContext, Screen, cast_shadow
from .theme import Theme, get_theme
from .views import Group, Grow, Option, State, View
from .window import Window

if TYPE_CHECKING:
    from .help.model import HelpFile, HelpTopic
    from .widgets.menu import MenuBox, _MenuChain


_log = logging.getLogger("py_vision_free")


SHELL_OVERRIDE = "PY_VISION_SHELL"  # environment variable: the shell run_shell starts


def default_shell(platform: str | None = None, environ=None, which=None) -> list[str]:
    """The command shell ``run_shell`` starts, as an argument list.

    ``PY_VISION_SHELL`` overrides everything. Otherwise: Windows ``%COMSPEC%`` (else
    ``cmd.exe``, never PowerShell); macOS ``zsh``; Linux ``bash``; the BSDs and any other
    POSIX system ``sh``. A preferred shell that is not on ``PATH`` falls back to
    ``$SHELL``, then ``/bin/sh``. The arguments are injectable for tests."""
    import os
    import shutil

    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    which = shutil.which if which is None else which
    override = environ.get(SHELL_OVERRIDE, "").strip()
    if override:
        return [override]
    if platform == "win32":
        return [environ.get("COMSPEC") or "cmd.exe"]
    preferred = {"darwin": "zsh"}.get(platform, "bash" if platform.startswith("linux") else "sh")
    found = which(preferred)
    if found:
        return [found]
    return [environ.get("SHELL") or "/bin/sh"]


def shell_menu_label(platform: str | None = None, environ=None, which=None) -> str:
    """The menu text for the shell escape: ``~D~OS Shell`` on Windows (cmd.exe), else
    ``~S~hell (<name>)`` with the name of the shell ``default_shell`` picks (bash, zsh,
    sh, or the basename of a ``PY_VISION_SHELL`` override, also on Windows)."""
    import os
    import re

    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    if platform == "win32" and not environ.get(SHELL_OVERRIDE, "").strip():
        return "~D~OS Shell"
    path = default_shell(platform, environ, which)[0]
    name = re.split(r"[\\/]", path)[-1]
    if name.lower().endswith((".exe", ".com", ".bat", ".cmd")):
        name = name[:-4]
    return f"~S~hell ({name})"


def shell_banner(name: str, platform: str | None = None) -> str:
    """The line ``run_shell`` prints before the shell starts; POSIX also names Ctrl-D."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return f"Type EXIT to return to {name}."
    return f"Type EXIT (or press Ctrl-D) to return to {name}."


# Exit status of a Windows process ended by Ctrl-C / Ctrl-Break (STATUS_CONTROL_C_EXIT,
# 0xC000013A, as the signed int that os._exit takes).
_CTRL_BREAK_EXIT = 0xC000013A - (1 << 32)

# Signals held off while the shell escape runs: Ctrl-C, Ctrl-Break (Windows) and
# Ctrl-\ (POSIX). They are meant for the shell and its programs, not for us.
_SHELL_SIGNALS = ("SIGINT", "SIGBREAK", "SIGQUIT")


def _ignore_signal(signum, frame) -> None:
    """A handler that does nothing. Unlike ``SIG_IGN`` it is not inherited: ``exec``
    resets a caught signal to its default, so the shell's programs still get Ctrl-C."""


def _hold_shell_signals(signal_mod=None) -> dict:
    """Catch the :data:`_SHELL_SIGNALS` that exist with a do-nothing handler; return the
    previous handlers for :func:`_release_shell_signals`. Off the main thread nothing is
    changed."""
    import signal as _signal

    signal_mod = signal_mod or _signal
    previous: dict = {}
    for name in _SHELL_SIGNALS:
        sig = getattr(signal_mod, name, None)
        if sig is None:
            continue
        try:
            if signal_mod.getsignal(sig) is None:
                continue  # installed from C: could not be put back afterwards
            previous[sig] = signal_mod.signal(sig, _ignore_signal)
        except (ValueError, OSError):
            pass  # only the main thread may
    return previous


def _release_shell_signals(previous: dict, signal_mod=None) -> None:
    """Put back the handlers :func:`_hold_shell_signals` replaced."""
    import signal as _signal

    signal_mod = signal_mod or _signal
    for sig, handler in previous.items():
        if handler is None:
            continue  # installed from C: cannot be put back from Python
        with contextlib.suppress(ValueError, OSError, TypeError):
            signal_mod.signal(sig, handler)


class ExecDrained(RuntimeError):
    """A modal view was still open when a headless terminal ran out of input
    (raised by :meth:`Program.exec_view` only when ``strict_drain`` is set)."""


class _TerminalGuards:
    """Handles that restore the terminal if the process is killed or crashes.

    Registered by :func:`install_terminal_guards`; the owner calls
    :meth:`uninstall` from its normal ``finally`` once a clean ``stop`` has run.
    """

    __slots__ = ("restore", "uninstall", "handler", "signals")

    def __init__(self, restore, uninstall, handler, signals):
        self.restore = restore
        self.uninstall = uninstall
        self.handler = handler
        self.signals = signals


def _restore_errors() -> tuple[type[BaseException], ...]:
    """Exceptions a terminal restore may raise once the tty is gone (EIO on
    SIGHUP): ``OSError`` plus ``termios.error``, which is not an OSError."""
    errors: list[type[BaseException]] = [OSError]
    if sys.platform != "win32":  # Windows has no termios
        try:
            import termios
        except ImportError:  # a Python built without termios: only OSError then
            pass
        else:
            errors.append(termios.error)
    return tuple(errors)


def _guard_handler(restore, previous: dict, signal_mod, os_mod):
    """The fatal-signal handler of :func:`install_terminal_guards`: restore, then pass
    the signal on (the previous Python handler, else the default action)."""

    def handler(signum, frame=None) -> None:
        restore()
        prev = previous.get(signum, signal_mod.SIG_DFL)
        if callable(prev) and prev not in (signal_mod.SIG_DFL, signal_mod.SIG_IGN):
            prev(signum, frame)  # the application's own handler decides
            return
        if signum == getattr(signal_mod, "SIGBREAK", None):
            os_mod._exit(_CTRL_BREAK_EXIT)
            return  # only reached with a test double for os
        # Re-raise with the default action so we do not swallow the signal.
        with contextlib.suppress(ValueError, OSError):
            signal_mod.signal(signum, signal_mod.SIG_DFL)
        os_mod.kill(os_mod.getpid(), signum)

    return handler


def _install_guard_handlers(signal_mod, handler, previous: dict) -> list:
    """Install ``handler`` for the fatal signals that exist and are not ignored; record
    the replaced handlers in ``previous``; return the signals now guarded."""
    signals: list = []
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        sig = getattr(signal_mod, name, None)
        if sig is None:
            continue  # e.g. SIGHUP does not exist on Windows, SIGBREAK only there
        try:
            current = signal_mod.getsignal(sig)
        except (ValueError, OSError):
            continue
        if current is None or current == signal_mod.SIG_IGN:
            continue  # handled from C, or deliberately ignored (nohup): keep it
        try:
            previous[sig] = signal_mod.signal(sig, handler)
            signals.append(sig)
        except (ValueError, OSError):
            pass  # not in the main thread, or unsupported
    return signals


def install_terminal_guards(terminal, *, atexit_mod=None, signal_mod=None,
                            os_mod=None) -> _TerminalGuards:
    """Guarantee the terminal is restored on ``atexit`` and on fatal signals.

    A killed or crashing process must not leave the tty in raw/alt-screen mode
    with the cursor hidden. We register an ``atexit`` handler plus a handler for
    ``SIGTERM``, ``SIGHUP`` and ``SIGBREAK`` (Ctrl-Break on Windows), each where
    it exists, that restores cooked mode, the main screen and the cursor by
    calling ``terminal.stop()`` -- which is idempotent.

    After restoring, the signal is passed on: if the previous disposition was a
    Python callable it is called (chaining), otherwise the default disposition
    is put back and the signal re-raised so the exit status is still correct.
    ``SIGBREAK`` cannot be re-raised to this process alone (Windows would send
    it to every process in the console), so it ends the process with the exit
    status of an unhandled Ctrl-Break instead.
    A signal that is ignored (``SIG_IGN``, e.g. under ``nohup``) or handled
    from C (``getsignal`` returns ``None``) is left alone. A restore that fails
    because the tty is already gone is swallowed so it can neither mask the
    signal nor crash ``atexit``.

    The module dependencies are injectable so the registration is unit-testable
    without a real terminal or actually killing the process.
    """
    import atexit as _atexit
    import os as _os
    import signal as _signal

    atexit_mod = atexit_mod or _atexit
    signal_mod = signal_mod or _signal
    os_mod = os_mod or _os
    restore_errors = _restore_errors()

    def restore(*_a) -> None:
        try:  # noqa: SIM105 (the except clause carries the reason)
            terminal.stop()  # idempotent: safe after a clean stop or a second call
        except restore_errors:
            pass  # the tty is gone (EIO after SIGHUP); nothing left to restore

    atexit_mod.register(restore)

    previous: dict = {}
    handler = _guard_handler(restore, previous, signal_mod, os_mod)
    signals = _install_guard_handlers(signal_mod, handler, previous)

    def uninstall() -> None:
        with contextlib.suppress(Exception):
            atexit_mod.unregister(restore)
        for sig in signals:
            prev = previous.get(sig, signal_mod.SIG_DFL)
            if prev is None:
                continue  # cannot be re-installed from Python
            with contextlib.suppress(ValueError, OSError, TypeError):
                signal_mod.signal(sig, prev)

    return _TerminalGuards(restore, uninstall, handler, signals)


class Background(View):
    """The desktop backdrop: one pattern character repeated over the view."""

    def __init__(self, bounds: Rect, pattern: str = "░"):
        super().__init__(bounds)
        self._pattern = pattern
        self.grow_mode = Grow.HI_X | Grow.HI_Y

    @property
    def pattern(self) -> str:
        """The fill character (or short pattern) painted across the desktop background."""
        return self._pattern

    @pattern.setter
    def pattern(self, value: str) -> None:
        self._pattern = value
        self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), self._pattern,
                 self.get_style("desktop"))


def _most_equal_divisors(n: int, more_rows: bool) -> tuple[int, int]:
    """Columns and rows for tiling ``n`` windows: the factor pair closest to a
    square, or, when ``n`` has none, a near-square grid whose last column is
    allowed one extra row. ``more_rows`` puts the larger factor on the rows."""
    i = math.isqrt(n)
    if n % i != 0 and n % (i + 1) == 0:
        i += 1
    if i < n // i:
        i = n // i
    return (n // i, i) if more_rows else (i, n // i)


class Desktop(Group):
    """The area between menu and status line: a background and the windows.

    ``tile_columns_first`` makes tiling prefer extra columns over extra rows.
    The ``Command.TILE`` and ``Command.CASCADE`` commands arrange the visible
    windows that have :data:`Option.TILEABLE`.
    """

    def __init__(self, bounds: Rect, pattern: str = "░"):
        super().__init__(bounds)
        self.grow_mode = Grow.HI_X | Grow.HI_Y
        self.tile_columns_first = False
        self.background = Background(Rect(0, 0, bounds.width, bounds.height), pattern)
        self.insert(self.background)  # first insert: stays at the very back

    # -- windows: z-order, activation, numbers, cycling ---------------------

    def windows(self) -> list[Window]:
        """The visible windows, front first."""
        return [c for c in self.children
                if isinstance(c, Window) and c.state & State.VISIBLE]

    def focus_child(self, child: View) -> None:
        """Focusing a window also brings it to the front and makes it the one
        active window; a window that loses focus ends a keyboard move mode."""
        if isinstance(child, Window) and child in self.children and self.children[0] is not child:
            self.children.remove(child)
            self.children.insert(0, child)
            self.draw_view()
        super().focus_child(child)
        self._sync_active()

    def remove(self, view: View) -> None:
        """Remove a view and, if it had focus, hand focus to the window now in front."""
        was_current = view is self.current
        super().remove(view)
        if was_current:
            # The next window to take focus is the one now in front.
            for c in self.children:
                if c.is_selectable():
                    self.focus_child(c)
                    break
        self._sync_active()

    def _sync_active(self) -> None:
        for c in self.children:
            if isinstance(c, Window):
                on = c is self.current
                if bool(c.state & State.ACTIVE) != on:
                    c.set_state(State.ACTIVE, on)
                if not on:
                    c.end_grab(accept=True)

    def keyboard_mode_active(self) -> bool:
        """True while any window is in keyboard move/resize mode."""
        return any(w.in_keyboard_mode() for w in self.windows())

    def change_bounds(self, new_bounds: Rect) -> None:
        """Resize, then bring back every window the new size left (partly) outside:
        it is moved in, and shrunk only if it is larger than the desktop. A zoomed
        window takes the new full size and stays zoomed."""
        super().change_bounds(new_bounds)
        w, h = new_bounds.width, new_bounds.height
        for win in [c for c in self.children if isinstance(c, Window)]:
            b = win.bounds
            if win.zoomed:
                if b != Rect(0, 0, w, h):
                    win.change_bounds(Rect(0, 0, w, h))
            elif b.x1 < 0 or b.y1 < 0 or b.x2 > w or b.y2 > h:
                win.locate(b)

    def select_window_number(self, number: int) -> bool:
        """Focus the window with this number; return False if there is none."""
        for w in self.windows():
            if w.number == number:
                self.focus_child(w)
                return True
        return False

    def select_next_window(self) -> None:
        """The window at the back comes to the front."""
        wins = self.windows()
        if len(wins) > 1:
            self.focus_child(wins[-1])

    def select_previous_window(self) -> None:
        """The front window goes to the back; the one behind it comes up."""
        wins = self.windows()
        if len(wins) > 1:
            front = wins[0]
            self.children.remove(front)
            last = max(i for i, c in enumerate(self.children) if c in wins)
            self.children.insert(last + 1, front)
            self.focus_child(self.windows()[0])

    def handle_window_key(self, ev: Event) -> bool:
        """Alt-1..9 select a numbered window, F6 / Shift-F6 cycle. True if used."""
        if ev.kind != EventKind.KEY:
            return False
        if ev.mods == Mod.ALT and len(ev.key) == 1 and ev.key in "123456789":
            if self.select_window_number(int(ev.key)):
                ev.clear()
                return True
        elif ev.key == "F6" and ev.mods in (Mod.NONE, Mod.SHIFT) and self.windows():
            if ev.mods == Mod.NONE:
                self.select_next_window()
            else:
                self.select_previous_window()
            ev.clear()
            return True
        return False

    # -- tile and cascade ---------------------------------------------------

    def _tileable(self) -> list[Window]:
        """Visible tileable windows, front first."""
        return [w for w in self.windows() if w.options & Option.TILEABLE]

    def _extent(self) -> Rect:
        return Rect(0, 0, self.bounds.width, self.bounds.height)

    def tile(self, rect: Rect | None = None) -> None:
        """Arrange the tileable windows in a grid over ``rect`` (default: the
        whole desktop). The front window takes the first cell, filling a column
        top to bottom before the next; with an odd count the last column(s) get
        one row more. Nothing happens when a cell would be empty."""
        wins = self._tileable()
        n = len(wins)
        if n == 0:
            return
        r = rect if rect is not None else self._extent()
        cols, rows = _most_equal_divisors(n, more_rows=not self.tile_columns_first)
        if r.width // cols == 0 or r.height // rows == 0:
            return
        short = n % cols  # columns that hold one row more
        full = (cols - short) * rows  # windows placed in the regular columns

        def divide(lo: int, hi: int, parts: int, k: int) -> int:
            return (hi - lo) * k // parts + lo

        for pos, win in enumerate(wins):
            if pos < full:
                col, row = divmod(pos, rows)
                parts = rows
            else:
                col, row = divmod(pos - full, rows + 1)
                col += cols - short
                parts = rows + 1
            win.locate(Rect(divide(r.x1, r.x2, cols, col), divide(r.y1, r.y2, parts, row),
                            divide(r.x1, r.x2, cols, col + 1),
                            divide(r.y1, r.y2, parts, row + 1)))
        self.draw_view()

    def cascade(self, rect: Rect | None = None) -> None:
        """Stack the tileable windows diagonally over ``rect``: the front
        window gets the biggest offset (the smallest rectangle) and the back
        window starts at the corner of ``rect``, so the title bars of the
        windows behind show as a staircase. Nothing happens when the windows
        would fall below their minimum size."""
        wins = self._tileable()
        n = len(wins)
        if n == 0:
            return
        r = rect if rect is not None else self._extent()
        if (r.width - n < wins[0].MIN_WIDTH) or (r.height - n < wins[0].MIN_HEIGHT):
            return
        for i, win in enumerate(wins):
            off = n - 1 - i
            win.locate(Rect(r.x1 + off, r.y1 + off, r.x2, r.y2))
        self.draw_view()

    def handle_own_command(self, ev: Event) -> None:
        if ev.command == Command.TILE:
            self.tile()
            ev.clear()
        elif ev.command == Command.CASCADE:
            self.cascade()
            ev.clear()

    # -- drawing: windows cast a shadow on what is below them ---------------

    def draw(self, ctx: DrawContext) -> None:
        self.draw_background(ctx)
        for child in reversed(self.children):  # back to front
            if not (child.state & State.VISIBLE):
                continue
            corigin = Point(ctx.origin.x + child.bounds.x1, ctx.origin.y + child.bounds.y1)
            cbounds = Rect(corigin.x, corigin.y,
                           corigin.x + child.bounds.width, corigin.y + child.bounds.height)
            if getattr(child, "shadow", False):
                self._draw_shadow(ctx, child.bounds)
            cclip = cbounds.intersect(ctx.clip)
            if cclip.is_empty():
                continue
            child.draw(DrawContext(ctx.buffer, corigin, cclip))

    def _draw_shadow(self, ctx: DrawContext, b: Rect) -> None:
        """Darken the strip a window casts (see :func:`cast_shadow`), clipped
        to the desktop and the screen."""
        o = ctx.origin
        cast_shadow(ctx.buffer, ctx.clip, Rect(o.x + b.x1, o.y + b.y1, o.x + b.x2, o.y + b.y2),
                    self.get_style("shadow"))


class _ThreadAsk:
    """One question a worker thread asked through :meth:`Program.ask_from_thread`.

    The first answer wins (the dialog's result, or the default after a cancel,
    a timeout or the end of the loop); ``done`` releases the waiting worker.
    ``dialog`` is touched on the UI thread only.
    """

    def __init__(self, build: Callable[[], View], default: int):
        self.build = build
        self.default = default
        self.result: int | None = None
        self.done = threading.Event()
        self.dialog: View | None = None
        self._lock = threading.Lock()

    def answer(self, value: int) -> bool:
        """Record ``value`` unless an answer is already there; True if it was taken."""
        with self._lock:
            if self.result is not None:
                return False
            self.result = value
        self.done.set()
        return True


class Program(Group):
    """The application root: owns the terminal, the screen, the desktop, the menu bar and status
    line, and runs the event loop (``run``, ``pump``, ``exec_view``)."""

    def __init__(self, terminal, theme: str | Theme = "classic", *, keys: str | None = None,
                 esc_prefix_ms: int | None = None, default_keys: bool = True):
        """``keys`` names the key profile (or a keys.ini path; default: detected, see
        :mod:`py_vision_free.keys`); ``esc_prefix_ms`` is how long a lone Esc waits for a digit or
        letter (Esc 1 = F1, Esc x = Alt+X; default 200, 0..2000, 0 off, headless off); ``default_keys=False``
        drops the library's Alt+X (quit) and Alt+F3 (close)."""
        self.terminal = terminal
        w, h = terminal.size()
        super().__init__(Rect(0, 0, w, h))
        self.default_keys = default_keys
        self._setup_keys(keys, esc_prefix_ms)
        self.the_theme: Theme = theme if isinstance(theme, Theme) else get_theme(theme)
        self.screen = Screen(w, h, depth=getattr(terminal, "depth", 0x1000000),
                             profile=getattr(terminal, "profile", None),
                             default_style=self.the_theme.style("desktop"))
        self.running = False
        # Root box of the open menu (the program draws its chain).
        self.menu_popup: MenuBox | None = None
        # The menu bar or popup that owns keys and clicks now.
        self.menu_controller: _MenuChain | None = None
        self.clock: Callable[[], float] = time.monotonic  # injectable for tests
        self._oneshots: list[tuple[float, int]] = []  # (due time, id), see set_timer
        self._next_timer_id = 1
        self._last_click: tuple[float, int, int, int] | None = None
        self.post_queue = PostQueue(wake=getattr(terminal, "wake", None))
        self._pushback: list = []  # events a turn did not dispatch (see pump)
        self._puts = 0  # events raised with put_event so far (see _order_changed)
        self._clipboard = ""
        self._disabled: set[int] = set()  # every command is enabled unless listed here
        self._commands_dirty = False  # set on a change; idle broadcasts it once
        self._mouse_capture: View | None = None  # view that got MOUSE_DOWN
        self._modal_stack: list[View] = []  # running modal views, innermost last
        self.exec_drained = False
        # True: a headless exec_view that runs out of input raises ExecDrained
        # instead of returning CANCEL (for tests that must not pass by accident).
        self.strict_drain = False
        self._running_cbs: set[int] = set()  # idle/timer callables now running
        self.idle_handlers: list[Callable[[], None]] = []
        self._timers: list[list] = []  # [interval, next_time, fn]
        self._mouse_auto = MouseAutoRepeat()  # real terminals only; headless has its own
        self.ui_thread = threading.get_ident()  # views belong to this thread (run() resets it)
        self._asks: set[_ThreadAsk] = set()  # questions from workers not yet answered
        self._asks_lock = threading.Lock()
        self._asks_closed = False  # the loop has ended: new questions get their default
        self._once_keys: set = set()  # keys of post_once calls not yet run
        self._once_lock = threading.Lock()

        # Help (py_vision_free.help): F1 opens it only while help_file is set.
        self.help_file: HelpFile | None = None
        self.help_in_use = False  # the help window is open: F1 is ignored
        self.help_window: View | None = None  # the most recent help window
        self.help_last: HelpTopic | None = None  # the topic shown when it last closed

        self.menubar: View | None = None
        self.status_line: View | None = None
        self.desktop = Desktop(Rect(0, 1, w, h - 1))
        self.insert(self.desktop)
        self.state |= State.FOCUSED | State.ACTIVE
        self.focus_child(self.desktop)

    def _setup_keys(self, keys: str | None, esc_prefix_ms: int | None) -> None:
        headless = bool(getattr(self.terminal, "is_headless", False))
        if esc_prefix_ms is None:
            esc_prefix_ms = _keys.env_esc_prefix_ms()
        if esc_prefix_ms is None:
            esc_prefix_ms = 0 if headless else _keys.DEFAULT_ESC_PREFIX_MS
        esc_prefix_ms = _keys.clamp_esc_prefix(esc_prefix_ms)
        _keys.configure(keys, headless=headless, esc_prefix_ms=esc_prefix_ms)
        self._keytrans = KeyTranslator(esc_prefix_ms, _keys.active_profile())
        _keys.add_listener(self._keys_changed)

    def _keys_changed(self) -> None:
        """The key profile or a label changed: refresh the translator and redraw everything."""
        self._keytrans.set_profile(_keys.active_profile())
        self.screen.dirty = True
        self.post(lambda: Group._route_broadcast(self, broadcast_event(Command.KEYS_CHANGED)))

    # -- composition --------------------------------------------------------

    def set_menu_bar(self, bar: View) -> None:
        """Install ``bar`` as the menu bar, pinned to the top and stretched with the width."""
        bar.grow_mode = Grow.HI_X
        self.menubar = bar
        self.insert(bar)

    def set_status_line(self, line: View) -> None:
        """Install ``line`` as the status line, pinned to the bottom, stretched with the width."""
        line.grow_mode = Grow.LO_Y | Grow.HI_Y | Grow.HI_X
        self.status_line = line
        self.insert(line)

    def draw_background(self, ctx: DrawContext) -> None:
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ",
                 self.get_style("desktop"))

    def get_help_ctx(self) -> int:
        """The context F1 asks about: the highlighted item of an open menu, else the
        focused chain."""
        box = self.menu_popup
        while box is not None and getattr(box, "sub", None) is not None:
            box = box.sub
        if box is not None and box.get_help_ctx():
            return box.get_help_ctx()
        return super().get_help_ctx()

    def draw(self, ctx: DrawContext) -> None:
        super().draw(ctx)
        box = self.menu_popup
        while box is not None:  # the open menu box, then each nested one on top
            cast_shadow(ctx.buffer, ctx.clip, box.abs_bounds(), self.get_style("shadow"))
            corigin = Point(ctx.origin.x + box.bounds.x1, ctx.origin.y + box.bounds.y1)
            cclip = box.abs_bounds().intersect(ctx.clip)
            if not cclip.is_empty():
                box.draw(DrawContext(ctx.buffer, corigin, cclip))
            box = getattr(box, "sub", None)

    # -- event entry points -------------------------------------------------

    _GUARDED = (EventKind.KEY, EventKind.MOUSE_DOWN, EventKind.MOUSE_UP,
                EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO)

    def handle_event(self, ev: Event) -> None:
        if ev.kind in self._GUARDED and self._in_input_grace():
            # Before any routing (status line and F1 too): the top dialog has
            # just opened, so this input was meant for something else.
            ev.clear()
            return
        if (ev.kind == EventKind.KEY and ev.key == "F1" and ev.mods == Mod.NONE
                and self.help_file is not None):
            # F1 means help before any routing: it works inside a modal dialog and
            # over an open menu too (see py_vision_free.help.context).
            ev.clear()
            self.handle_own_command(command_event(Command.HELP))
            return
        if self.menu_controller is not None and ev.kind in (
            EventKind.KEY, EventKind.MOUSE_DOWN, EventKind.MOUSE_UP, EventKind.MOUSE_MOVE,
            EventKind.MOUSE_WHEEL, EventKind.MOUSE_AUTO,
        ):
            # An open menu (bar or popup) owns keys and clicks, even above a modal view.
            self.menu_controller.handle_event(ev)
            if ev.handled:
                return
        if self._modal_stack:
            self._handle_modal_event(ev)
            return
        if ev.kind == EventKind.KEY and not self.desktop.keyboard_mode_active():
            # Screen keys (F-keys, Esc-to-main) and window keys (Alt-1..9, F6)
            # fire only when no modal runs and no window is being moved by key.
            for view in self._global_key_views():
                view.handle_global_key(ev)
                if ev.handled:
                    return
            if self.desktop.handle_window_key(ev):
                return
        super().handle_event(ev)
        if (self.default_keys and not ev.handled and ev.kind == EventKind.KEY
                and not self._modal_stack):
            cmd = _keys.default_command_for(ev.key, ev.mods)  # Alt+X quits, Alt+F3 closes
            if cmd:
                ev.clear()
                self.put_event(command_event(cmd))  # a normal command: overrides see it

    def _global_key_views(self) -> list:
        """Desktop children that want keys whatever has the focus (the
        :class:`~py_vision_free.screens.ScreenSwitcher`)."""
        return [v for v in self.desktop.children if getattr(v, "wants_global_keys", False)]

    def _in_input_grace(self) -> bool:
        """True while the innermost modal view is inside its input grace window."""
        if not self._modal_stack:
            return False
        until = getattr(self._modal_stack[-1], "_grace_until", None)
        return until is not None and self.clock() < until

    def _start_input_grace(self, view: View) -> None:
        """Begin the grace window of ``view`` and drop the type-ahead: keys and
        mouse input already read but not dispatched, and what the terminal has
        ready now. Everything else (a resize) is kept for the next turn."""
        grace = getattr(view, "input_grace_ms", 0)
        if grace <= 0:
            return
        view._grace_until = self.clock() + grace / 1000.0  # type: ignore[attr-defined]
        self._keytrans.clear_hold()
        if self.terminal.is_headless:
            self.terminal.script_hold = True  # script items are typed later, not ahead
        waiting = self._pushback + self.terminal.read(0)
        self._pushback = [ev for ev in waiting
                          if callable(ev) or ev.kind not in self._GUARDED]

    _POSITIONAL = (EventKind.MOUSE_DOWN, EventKind.MOUSE_UP, EventKind.MOUSE_MOVE,
                   EventKind.MOUSE_WHEEL, EventKind.MOUSE_AUTO)

    def _handle_modal_event(self, ev: Event) -> None:
        """True modality: only the innermost modal view sees the event. The
        status line is the one exception: it gets every key (and a mouse press
        on it) first, as Turbo Vision's TProgram::getEvent does."""
        top = self._modal_stack[-1]
        line = self.status_line
        if line is not None and (ev.kind == EventKind.KEY or (
                ev.kind == EventKind.MOUSE_DOWN and line.abs_bounds().contains(ev.mouse))):
            line.handle_event(ev)
            if ev.handled:
                return
        if ev.kind in self._POSITIONAL and not top.abs_bounds().contains(ev.mouse):
            return  # outside the modal: dropped
        top.handle_event(ev)
        if not ev.handled and ev.kind == EventKind.COMMAND:
            self.handle_own_command(ev)

    def handle_own_command(self, ev: Event) -> None:
        if ev.kind == EventKind.COMMAND and not self.command_enabled(ev.command):
            return  # a disabled command does nothing, whatever sent it
        if ev.command == Command.QUIT:
            self.running = False
            ev.clear()
            return
        if ev.command == Command.KEYS:
            ev.clear()
            from .widgets.keysview import show_keys  # late: the widgets import this module

            show_keys(self)
            return
        if ev.command == Command.HELP and self.help_file is not None:
            ev.clear()
            if not self.help_in_use:
                from .help.context import show_help  # late: the help package imports this one

                show_help(self, self.get_help_ctx())
            return
        if self._modal_stack and ev.command in (Command.MENU, Command.NEXT, Command.PREV,
                                                Command.ZOOM, Command.RESIZE):
            ev.clear()  # a running modal owns the screen: no menu, no window cycling
            return
        if ev.command == Command.MENU:
            if self.menu_controller is None and self.menubar is not None and hasattr(self.menubar, "open"):
                self.menubar.open(0)
            ev.clear()
            return
        # Window commands act on the front window of the desktop.
        front = self.desktop.current
        win = front if isinstance(front, Window) else None
        if ev.command == Command.NEXT:
            self.desktop.select_next_window()
            ev.clear()
        elif ev.command == Command.PREV:
            self.desktop.select_previous_window()
            ev.clear()
        elif ev.command == Command.CLOSE:
            if win is not None and win.closeable:
                win._on_close()
            ev.clear()
        elif ev.command == Command.ZOOM:
            if win is not None:
                win.zoom()
            ev.clear()
        elif ev.command == Command.RESIZE:
            if win is not None:
                win.start_keyboard_mode()
            ev.clear()

    def put_event(self, ev: Event) -> None:
        self._puts += 1
        if self._modal_stack and ev.kind == EventKind.BROADCAST:
            # A broadcast raised while a modal runs belongs to that modal; it
            # is dropped if the modal has closed by the time it is delivered.
            top = self._modal_stack[-1]

            def deliver() -> None:
                if top in self._modal_stack:
                    top.handle_event(ev)

            self.post_queue.post(deliver)
            return
        self.post_queue.post(ev)

    def post(self, item) -> None:
        """Thread-safe: hand an event or callable to the UI thread."""
        self.post_queue.post(item)

    def post_once(self, key: object, fn: Callable[[], None]) -> bool:
        """Thread-safe: like ``post(fn)``, but while a post with the same
        ``key`` is still waiting nothing is queued and False is returned. The
        key is free again just before ``fn`` runs, so a post made while it runs
        queues again. The pattern: a worker adds tokens to a buffer and calls
        ``post_once("flush", flush)``; the UI thread drains the buffer once per
        turn however many tokens arrived."""
        with self._once_lock:
            if key in self._once_keys:
                return False
            self._once_keys.add(key)

        def run() -> None:
            with self._once_lock:
                self._once_keys.discard(key)
            fn()

        self.post(run)
        return True

    # -- questions from worker threads --------------------------------------

    ASK_POLL = 0.05  # seconds between two looks at cancel and timeout

    def ask_from_thread(self, build: Callable[[], View], *,
                        cancel: threading.Event | None = None,
                        timeout: float | None = None,
                        default: int = Command.CANCEL) -> int:
        """From a worker thread: have the UI thread run a modal dialog and wait
        for its result.

        ``build`` runs on the UI thread and returns the dialog; the worker never
        touches a view. The call blocks until the dialog ends (its command is
        returned), ``cancel`` is set or ``timeout`` seconds pass (``default`` is
        returned at once, and the dialog is closed with it or never opens), or
        the program loop ends (``default``). On the UI thread it raises
        ``RuntimeError``: that thread would wait for itself.
        """
        if threading.get_ident() == self.ui_thread:
            raise RuntimeError("ask_from_thread called on the UI thread; use exec_view there")
        ask = _ThreadAsk(build, int(default))
        with self._asks_lock:
            if self._asks_closed:
                return ask.default  # nobody is left to show the dialog
            self._asks.add(ask)
        self.post(lambda: self._open_ask(ask))
        deadline = None if timeout is None else time.monotonic() + timeout
        while not ask.done.wait(self.ASK_POLL):
            stop = cancel is not None and cancel.is_set()
            if stop or (deadline is not None and time.monotonic() >= deadline):
                if ask.answer(ask.default):
                    self.post(lambda: self._abort_ask(ask))
        with self._asks_lock:
            self._asks.discard(ask)
        return ask.result if ask.result is not None else ask.default

    def _open_ask(self, ask: _ThreadAsk) -> None:
        """UI thread: build and run the dialog of a question not yet answered.
        An error in the builder answers the default, then propagates."""
        if ask.done.is_set():
            return  # cancelled or timed out before its turn came
        try:
            ask.dialog = ask.build()
            ask.answer(self.exec_view(ask.dialog))
        finally:
            ask.dialog = None
            ask.answer(ask.default)  # no-op when the dialog already answered

    def _abort_ask(self, ask: _ThreadAsk) -> None:
        """UI thread: close the dialog of a question answered by cancel or timeout."""
        dialog = ask.dialog
        if dialog is not None and dialog in self._modal_stack:
            dialog.end_modal(ask.default)  # type: ignore[attr-defined]

    def _release_asks(self) -> None:
        """The loop is over: answer every waiting worker with its default."""
        with self._asks_lock:
            self._asks_closed = True
            asks, self._asks = list(self._asks), set()
        for ask in asks:
            ask.answer(ask.default)

    # -- clipboard ----------------------------------------------------------

    def set_clipboard(self, text: str) -> None:
        """Store text in the program clipboard and pass it to the terminal if it supports that."""
        self._clipboard = text
        setter = getattr(self.terminal, "set_clipboard", None)
        if setter is not None:
            setter(text)

    def get_clipboard(self) -> str:
        """Return the text last stored in the program clipboard."""
        return self._clipboard

    # -- timers / idle ------------------------------------------------------

    def every(self, interval: float, fn: Callable[[], None]) -> list:
        """Call ``fn`` every ``interval`` seconds (program clock) from the idle
        step of the loop. Returns a handle for :meth:`cancel_every`."""
        timer = [interval, self.clock() + interval, fn]
        self._timers.append(timer)
        return timer

    def cancel_every(self, handle: list) -> bool:
        """Stop a repeating timer started with :meth:`every`. False if the
        handle is unknown (already cancelled)."""
        for i, timer in enumerate(self._timers):
            if timer is handle:
                del self._timers[i]
                return True
        return False

    def set_timer(self, ms: int | float) -> int:
        """Start a one-shot timer. After ``ms`` milliseconds a
        ``Command.TIMER_EXPIRED`` broadcast carrying the returned id is
        delivered once (to the running modal view, if there is one). Returns
        the id, to be given to :meth:`kill_timer`."""
        if ms < 0:
            raise ValueError("a timer delay cannot be negative")
        tid = self._next_timer_id
        self._next_timer_id += 1
        self._oneshots.append((self.clock() + ms / 1000.0, tid))
        return tid

    def kill_timer(self, timer_id: int) -> bool:
        """Cancel a timer that has not fired yet. False if the id is unknown
        or the timer already fired."""
        for entry in self._oneshots:
            if entry[1] == timer_id:
                self._oneshots.remove(entry)
                return True
        return False

    def _fire_timers(self, now: float) -> None:
        due = sorted(t for t in self._oneshots if t[0] <= now)
        for entry in due:
            self._oneshots.remove(entry)
            self.put_event(broadcast_event(Command.TIMER_EXPIRED, entry[1]))

    # -- command set --------------------------------------------------------
    # A general set with no size cap: all commands start enabled and only the
    # disabled ones are stored.

    def command_enabled(self, command: int) -> bool:
        return int(command) not in self._disabled

    def enable_commands(self, commands) -> None:
        """Enable the given commands; marks the command set as changed if any were disabled."""
        changed = self._disabled & {int(c) for c in commands}
        if changed:
            self._disabled -= changed
            self._commands_dirty = True

    def disable_commands(self, commands) -> None:
        """Disable the given commands; marks the command set as changed if any were enabled."""
        changed = {int(c) for c in commands} - self._disabled
        if changed:
            self._disabled |= changed
            self._commands_dirty = True

    def get_commands(self) -> set[int]:
        """A snapshot of the command set (the disabled commands), for
        :meth:`set_commands`; use :meth:`command_enabled` to query one."""
        return set(self._disabled)

    def set_commands(self, commands) -> None:
        """Restore a snapshot taken by :meth:`get_commands`."""
        new = set(commands)
        if new != self._disabled:
            self._disabled = new
            self._commands_dirty = True

    def _broadcast_command_set_changed(self) -> None:
        """Tell every view, also those under a modal one, once per change."""
        self._commands_dirty = False
        self.screen.dirty = True
        Group._route_broadcast(self, broadcast_event(Command.COMMAND_SET_CHANGED))

    def _update_status_line(self) -> None:
        update = getattr(self.status_line, "update", None)
        if update is not None:
            update()

    def idle(self) -> None:
        """Run idle work: command-set broadcast, status line update, idle handlers, due timers."""
        if self._commands_dirty:
            self._broadcast_command_set_changed()
        self._update_status_line()
        for fn in list(self.idle_handlers):
            self._call_once(fn)
        now = self.clock()
        self._fire_timers(now)
        for timer in self._timers:
            if now >= timer[1]:
                timer[1] = now + timer[0]
                self._call_once(timer[2])

    def _call_once(self, fn: Callable[[], None]) -> None:
        """Run an idle/timer callable unless it is already running (a callback
        that opens a modal loop must not be re-entered from that loop)."""
        key = id(fn)
        if key in self._running_cbs:
            return
        self._running_cbs.add(key)
        try:
            fn()
        finally:
            self._running_cbs.discard(key)

    # -- drawing / cursor ---------------------------------------------------

    def focused_leaf(self) -> View:
        """Return the deepest focused view, following ``current`` down through the groups."""
        node: View = self
        while isinstance(node, Group) and node.current is not None:
            node = node.current
        return node

    def _update_cursor(self) -> None:
        leaf = self.focused_leaf()
        cur = getattr(leaf, "cursor", None)
        if cur is not None and (leaf.state & State.VISIBLE):
            o = leaf.abs_origin()
            self.screen.cursor = Point(o.x + cur.x, o.y + cur.y)
        else:
            self.screen.cursor = None

    def redraw(self) -> None:
        """Draw the view tree, place the cursor and write the changed cells to the terminal."""
        self.draw(self.screen.context())
        self._update_cursor()
        out = self.screen.flush()
        cursor = self.screen.cursor
        tail = ""
        if cursor is not None:
            tail = f"\x1b[{cursor.y + 1};{cursor.x + 1}H\x1b[?25h"
        elif out:
            tail = "\x1b[?25l"
        if out or tail:
            self.terminal.write(out + tail)

    # -- loop ---------------------------------------------------------------

    def _next_timeout(self) -> float | None:
        now = self.clock()
        waits = [t[1] - now for t in self._timers]
        waits += [t[0] - now for t in self._oneshots]
        auto = self._mouse_auto.timeout(now)
        if auto is not None:
            waits.append(auto)
        hold = self._keytrans.timeout(now)  # a lone Esc waits for its digit or letter
        if hold is not None:
            waits.append(hold)
        if waits:
            return max(0.0, min(waits))
        if self.idle_handlers:
            return 0.05
        return None

    def pump(self, timeout: float | None = 0.0) -> bool:
        """Run one turn: redraw, read and dispatch a batch. Returns False when
        no events were available (the caller may stop in headless mode)."""
        if self.screen.dirty:
            self.redraw()
        batch = self._collect(timeout)
        if not batch:
            self.idle()
            # An idle handler may have queued events (e.g. after a nested modal).
            batch = self._collect(0.0)
            if not batch:
                return False
        was_running = self.running
        for n, item in enumerate(batch):
            before = self._modal_state()
            if callable(item):
                item()
            else:
                self._dispatch(item)
            if was_running and not self.running:
                break  # quit requested: later queued events have no effect
            if self._order_changed(before) or self._pushback:
                # Next turn routes the rest to the new current view. A nested
                # modal that closed may have left events of its own in
                # _pushback; they are newer than the rest of this batch.
                self._pushback = batch[n + 1:] + self._pushback
                break
        self._update_status_line()
        return True

    def _modal_state(self) -> tuple:
        """What an event can change about who receives the next one: the modal
        stack, whether its top view has been told to close, and the count of
        events raised with ``put_event``."""
        top = self._modal_stack[-1] if self._modal_stack else None
        return (tuple(self._modal_stack), getattr(top, "_modal_result", None), self._puts)

    def _order_changed(self, before: tuple) -> bool:
        """True when the event just dispatched ended or opened a modal, or raised
        a command. The rest of the batch must then wait for the next
        turn: it was typed for whichever view is current AFTER this event, and a
        posted command has to run before it (a button press posts its command, so
        a key typed right after Enter must not reach the dialog that is closing)."""
        return self._modal_state() != before

    def _collect(self, timeout: float | None) -> list:
        # Order: what the last turn posted, the events it left undispatched,
        # then new terminal input.
        posted = self.post_queue.drain()
        held, self._pushback = self._pushback, []
        if self.terminal.is_headless:
            self.terminal.script_hold = bool(posted or held)  # see HeadlessTerminal.read
        self._keytrans.modal = bool(self._modal_stack)
        events = self._keytrans.read(self.terminal.read, 0 if posted or held else timeout,
                                     self.clock)
        batch = posted + held + events
        if not self.terminal.is_headless:
            now = self.clock()
            for item in batch:
                if not callable(item):
                    self._mouse_auto.observe(item, now)
            batch = batch + self._mouse_auto.due(now)
        return batch

    def _dispatch(self, ev: Event) -> None:
        if ev.kind == EventKind.RESIZE and ev.info:
            w, h = ev.info
            self.resize(w, h)
            return
        if ev.kind == EventKind.MOUSE_DOWN:
            self._mark_double_click(ev)
        if self._dispatch_captured(ev):
            return
        was_down = ev.kind == EventKind.MOUSE_DOWN  # clear() rewrites the kind
        pos = ev.mouse
        self.handle_event(ev)
        if was_down and ev.handled and self.menu_controller is None:
            self._mouse_capture = self._hit_leaf(pos)

    DOUBLE_CLICK_TIME = 0.44  # seconds between the two presses of a double click

    def _mark_double_click(self, ev: Event) -> None:
        """Set ``ev.double_click`` when this press follows one on the same cell
        and button within :data:`DOUBLE_CLICK_TIME`; the press after a double
        click starts a new count."""
        if not ev.buttons:
            return
        now = self.clock()
        last = self._last_click
        if (last is not None and now - last[0] <= self.DOUBLE_CLICK_TIME
                and last[1:] == (ev.mouse.x, ev.mouse.y, ev.buttons)):
            ev.double_click = True
            self._last_click = None
        else:
            self._last_click = (now, ev.mouse.x, ev.mouse.y, ev.buttons)

    def _hit_leaf(self, pos: Point) -> View | None:
        """The deepest enabled view under the pointer, or None."""
        top = self._modal_stack[-1] if self._modal_stack else None
        if top is not None and not top.abs_bounds().contains(pos):
            return None
        node: View = top if top is not None else self
        while isinstance(node, Group):
            child = node._child_at(pos)
            if child is None:
                break
            if child.state & State.DISABLED:
                return None
            node = child
        return None if node is self or node is self.menubar else node

    def _in_tree(self, view: View) -> bool:
        node: View | None = view
        while node is not None:
            if node is self:
                return True
            node = node.owner
        return False

    def _dispatch_captured(self, ev: Event) -> bool:
        """Mouse capture: after MOUSE_DOWN, the view that took it gets MOVE,
        AUTO and UP directly (wherever the pointer is) until UP. Returns True
        when the event was delivered that way."""
        cap = self._mouse_capture
        if cap is None or ev.kind not in (
                EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO, EventKind.MOUSE_UP,
                EventKind.MOUSE_DOWN):
            return False
        if (ev.kind == EventKind.MOUSE_DOWN or self.menu_controller is not None
                or not self._in_tree(cap)
                or (ev.kind == EventKind.MOUSE_MOVE and not ev.buttons)):
            self._mouse_capture = None  # stale (lost UP, closed view, new press)
            return False
        if ev.kind == EventKind.MOUSE_UP:
            self._mouse_capture = None
        cap.handle_event(ev)
        return True

    def resize(self, width: int, height: int) -> None:
        """Resize the screen and program bounds to ``width`` x ``height``; force a repaint."""
        self.screen.resize(width, height)
        self.change_bounds(Rect(0, 0, width, height))
        self.screen.dirty = True

    def run(self) -> None:
        """Run the main loop until ``running`` is cleared, restoring the terminal on exit."""
        # Guard first: if start() or the loop dies, atexit/SIGTERM still restore
        # the terminal. Restore is idempotent, so the finally below and the
        # atexit handler calling it twice is harmless.
        guards = install_terminal_guards(self.terminal)
        self.ui_thread = threading.get_ident()
        with self._asks_lock:
            self._asks_closed = False  # a program may run again after it stopped
        try:
            # Inside the try: if start() raises, stop() still undoes whatever
            # part of it ran and the guards are uninstalled.
            self.terminal.start()
            self.running = True
            self.screen.dirty = True
            while self.running:
                self.pump(self._next_timeout())
        finally:
            self._release_asks()
            self.terminal.stop()
            close = getattr(self.terminal, "close", None)
            if close is not None:
                close()  # frees what the backend holds (Windows: the private buffer)
            guards.uninstall()

    # -- shell escape -------------------------------------------------------

    def run_shell(self, command: list[str] | None = None, *, name: str = "the program") -> int:
        """Suspend the UI and run ``command`` (default: ``default_shell()``) in this console.

        The terminal goes back to normal mode (main screen, cooked input, cursor on)
        and ``shell_banner(name)`` is printed as plain text; the
        child process inherits the console and is waited for. Ctrl-C, Ctrl-Break and
        Ctrl-\\ meant for the child do not stop this program, while the child and its
        programs keep the default reaction to them. Then the terminal is started
        again, the screen size read anew and every cell repainted. Returns the
        child's exit code, or -1 when it could not be started (the reason is logged).

        Not protected against (see the user guide): programs the shell leaves running
        in the background, a hard kill of this program, and on Windows a ``cmd`` left
        reading the console after such a kill. Called off the main thread, the signal
        handlers cannot be changed (Python allows that only in the main thread): Ctrl-C
        and Ctrl-Break then reach this program as they would without the shell, and on
        POSIX the terminal is still taken back (SIGTTOU is blocked per thread)."""
        import subprocess

        argv = list(command) if command else default_shell()
        self._mouse_capture = None
        self.terminal.stop()
        held: dict = {}
        try:
            held = _hold_shell_signals()
            # Plain text: the original console mode may not interpret escape sequences.
            self.terminal.write(f"{shell_banner(name)}\r\n")
            try:
                code = subprocess.run(argv, check=False).returncode
            except OSError as exc:
                _log.warning("cannot start the shell %r: %s", argv, exc)
                code = -1
        finally:
            _release_shell_signals(held)
            self.terminal.start()
            self.resize(*self.terminal.size())
            self.redraw()
        return code

    # -- popup menu ---------------------------------------------------------

    def popup_menu(self, at, items) -> int | None:
        """Show a menu box at ``at`` (a ``Point`` or ``(x, y)``, moved to fit
        the screen) and run it until the user chooses or cancels. Returns the
        chosen command, or None (Esc, a click outside, or nothing left to read
        in a headless run). Submenus work; disabled commands never act. It
        works over a running modal view too: while it is open it takes all keys
        and clicks first."""
        from .widgets.menu import MenuPopup

        items = list(items)
        if not items:
            return None
        popup = MenuPopup(self, at, items)
        saved = (self.menu_controller, self.menu_popup)
        self.menu_controller = popup
        popup.start()
        self.screen.dirty = True
        try:
            while not popup.done:
                had = self.pump(self._next_timeout() if not self.terminal.is_headless else 0.0)
                if not had and self.terminal.is_headless:
                    break  # queue truly empty: nothing more can choose
                if not self.running and not self.terminal.is_headless:
                    break
        finally:
            self.menu_controller, self.menu_popup = saved
            self.screen.dirty = True
        return popup.result

    # -- modal --------------------------------------------------------------

    def exec_view(self, view) -> int:
        """Run ``view`` modally and return its result. Nesting is allowed (e.g.
        from an idle handler): the current view and command set are saved and
        restored, and the view is removed from the desktop on exit.

        Headless: the loop cannot wait for keys, so when the input queue (and
        the feed_script) runs out while the view is still open it ends and
        returns ``Command.CANCEL``, sets ``exec_drained`` to True (it always
        describes the run that just returned, never a nested one) and logs it at
        INFO on the ``py_vision_free`` logger. With ``strict_drain = True`` it
        raises :class:`ExecDrained` instead (the view is taken down first), so
        a test that forgot the key closing the dialog fails loudly rather than
        passing on a cancel. A real terminal never drains: it waits."""
        save_current = self.desktop.current
        save_commands = self.get_commands()
        view._modal_result = None  # a reused view must not carry an old result
        cap, self._mouse_capture = self._mouse_capture, None
        if cap is not None and self._in_tree(cap):
            # A capture never leaks into a nested modal: tell the captured view
            # the button is "released" so it drops its drag/press state.
            cap.handle_event(Event(kind=EventKind.MOUSE_UP, mouse=cap.abs_origin()))
        self.desktop.insert(view)
        view.set_state(State.ACTIVE, True)
        self.desktop.focus_child(view)
        self.screen.dirty = True
        self._modal_stack.append(view)
        self._start_input_grace(view)
        drained = False  # this run ended on an empty headless queue (a nested run has its own)
        result: int | None = None
        try:
            while True:
                r = getattr(view, "_modal_result", None)
                if r is not None:
                    result = r
                    break
                had = self.pump(self._next_timeout() if not self.terminal.is_headless else 0.0)
                if not had and self.terminal.is_headless:
                    drained = True  # not closed by a key or command
                    _log.info("exec_view: headless input drained, %s returns CANCEL",
                              type(view).__name__)
                    break  # queue truly empty (idle handlers ran); avoid hanging
                if not self.running and not self.terminal.is_headless:
                    break
        finally:
            if view in self._modal_stack:
                self._modal_stack.remove(view)
            self._mouse_capture = None
            self.desktop.remove(view)
            view.set_state(State.ACTIVE, False)
            if save_current is not None and save_current in self.desktop.children:
                self.desktop.focus_child(save_current)
            self.set_commands(save_commands)
            self.screen.dirty = True
            self.exec_drained = drained  # describes the run that just returned, nothing nested
        if result is None and drained and self.strict_drain:
            raise ExecDrained(f"{type(view).__name__} still open when the headless input ran out")
        return result if result is not None else Command.CANCEL


class Application(Program):
    """Convenience base class; subclass and build the UI in ``setup``."""

    def __init__(self, terminal, theme: str | Theme = "classic", **options):
        super().__init__(terminal, theme, **options)  # keys=, esc_prefix_ms=, default_keys=
        self.setup()

    def setup(self) -> None:  # pragma: no cover - overridden by apps
        """Hook for subclasses: build the menu bar, status line and windows here."""
        pass
