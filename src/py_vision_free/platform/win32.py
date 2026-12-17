# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""Windows console backend (ctypes), plus a pure key-record decoder.

The decoder, :func:`decode_key_record`, is a pure function of the fields of a
``KEY_EVENT_RECORD`` and therefore runs and is tested on every OS; only the
reader that pulls real ``INPUT_RECORD``s off the console needs Windows. VT
output is enabled with ``ENABLE_VIRTUAL_TERMINAL_PROCESSING``; if that cannot
be turned on we refuse (a legacy console is an explicit non-goal).

The UI is drawn in a private console screen buffer, not in the buffer the
program was started in: the shell escape, the end of the program and even a
hard kill (when the console drops the buffer with its last handle) show the
user's original buffer again, and background writers that inherited the startup
buffer cannot scribble over the UI. The original console modes, code pages and
text attribute are read once, at the first ``start``, and put back at every
``stop``.

Parts of the console-mode handling follow ideas in magiblot/tvision's
``win32con.cpp`` and ``conctl.cpp`` (Copyright 2019-2025 magiblot, MIT); no
code is translated.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from typing import Any

from ..color import detect_depth
from ..events import (
    MB_LEFT,
    MB_MIDDLE,
    MB_RIGHT,
    Event,
    EventKind,
    Mod,
    key_event,
    mouse_event,
    resize_event,
)
from .vtinput import CTRL_PUNCT  # 0x1C..0x1F -> Ctrl+\\ ] ^ _, the same names as the VT decoder

# dwControlKeyState bits.
RIGHT_ALT_PRESSED = 0x0001
LEFT_ALT_PRESSED = 0x0002
RIGHT_CTRL_PRESSED = 0x0004
LEFT_CTRL_PRESSED = 0x0008
SHIFT_PRESSED = 0x0010

# Console modes set by start(): window, mouse and extended-flag input; processed VT output.
_IN_MODE = 0x0008 | 0x0010 | 0x0080
_OUT_MODE = 0x0001 | 0x0004 | 0x0008
# Mouse reports on, cursor hidden; the leave string resets colours first (SGR 0).
_ENTER = "\x1b[?25l\x1b[?1000h\x1b[?1006h"
_LEAVE = "\x1b[0m\x1b[?1006l\x1b[?1000l\x1b[?25h"
_ALT_ON, _ALT_OFF = "\x1b[?1049h", "\x1b[?1049l"  # only without a private buffer


class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _SMALL_RECT(ctypes.Structure):
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]


class _CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [("dwSize", _COORD), ("dwCursorPosition", _COORD),
                ("wAttributes", ctypes.c_ushort), ("srWindow", _SMALL_RECT),
                ("dwMaximumWindowSize", _COORD)]


def _buffer_info(k32, handle) -> _CONSOLE_SCREEN_BUFFER_INFO | None:
    """``GetConsoleScreenBufferInfo`` of ``handle``, or None when it fails."""
    info = _CONSOLE_SCREEN_BUFFER_INFO()
    return info if k32.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)) else None


def _screen_buffer_factory() -> Callable[[], Any]:
    """A function that creates a private text-mode screen buffer (None on failure).

    ``CreateConsoleScreenBuffer`` returns a pointer-sized handle; a prototype of our
    own keeps the shared ``windll.kernel32`` untouched and the handle untruncated."""
    if sys.platform != "win32":
        return lambda: None
    generic_rw = 0x80000000 | 0x40000000  # GENERIC_READ | GENERIC_WRITE
    share_rw = 0x1 | 0x2  # FILE_SHARE_READ | FILE_SHARE_WRITE
    textmode = 1  # CONSOLE_TEXTMODE_BUFFER
    proto = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                               ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p)
    create = proto(("CreateConsoleScreenBuffer", ctypes.windll.kernel32))
    invalid = ctypes.c_void_p(-1).value

    def make() -> Any:
        handle = create(generic_rw, share_rw, None, textmode, None)
        return None if not handle or handle == invalid else ctypes.c_void_p(handle)

    return make


def _handle_functions() -> tuple[Callable[[int], Any], Callable[[], Any]]:
    """``GetStdHandle`` and ``CreateEventW`` with pointer-sized results, wrapped as
    ``c_void_p`` so later calls without prototypes pass them at full width."""
    if sys.platform != "win32":
        return (lambda which: None), (lambda: None)
    k32 = ctypes.windll.kernel32
    get_std = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_ulong)(("GetStdHandle", k32))
    create_event = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_wchar_p)(("CreateEventW", k32))

    def std_handle(which: int) -> Any:
        return ctypes.c_void_p(get_std(which & 0xFFFFFFFF))

    def new_event() -> Any:
        return ctypes.c_void_p(create_event(None, 0, 0, None))

    return std_handle, new_event


def _window_size(info: _CONSOLE_SCREEN_BUFFER_INFO) -> tuple[int, int]:
    return (info.srWindow.Right - info.srWindow.Left + 1,
            info.srWindow.Bottom - info.srWindow.Top + 1)


# With no timer due, read() still returns after this long, so that Python signal
# handlers (the Ctrl-Break guard) run promptly: Windows does not wake a blocked wait.
_MAX_WAIT_MS = 250

# Virtual key codes -> key names.
_VK_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x1B: "Esc",
    0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home",
    0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    0x2D: "Insert", 0x2E: "Delete",
    0x70: "F1", 0x71: "F2", 0x72: "F3", 0x73: "F4", 0x74: "F5", 0x75: "F6",
    0x76: "F7", 0x77: "F8", 0x78: "F9", 0x79: "F10", 0x7A: "F11", 0x7B: "F12",
}


def utf16_units(text: str) -> int:
    """Number of UTF-16 code *units* in ``text``.

    ``WriteConsoleW`` counts UTF-16 units, not Python code points. A non-BMP
    character (e.g. an emoji, U+1F600) is one code point but two UTF-16 units,
    so passing ``len(text)`` would write short and truncate the frame tail.
    ``surrogatepass`` keeps a lone surrogate (legal in Windows file names, see
    PEP 529) countable as one unit instead of raising and killing the frame.
    """
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def write_console_w(k32, handle, text: str, written_ref) -> int:
    """Call ``k32.WriteConsoleW`` with the correct UTF-16 unit count.

    Factored out of :meth:`Win32Terminal.write` so the length computation is
    testable headlessly with a fake ``k32`` that records the length it was
    handed (a real console is unreachable in the test environment).
    """
    return k32.WriteConsoleW(handle, text, utf16_units(text), written_ref, None)


def decode_key_record(vk: int, unicode_char: str, control_key_state: int,
                      key_down: bool = True) -> Event | None:
    """Decode one KEY_EVENT_RECORD into an Event (or None to ignore it).

    * key-up records are ignored (dead keys/Alt-numpad still deliver text on
      key-down in practice for our subset);
    * AltGr (Right-Alt + Left-Ctrl) yields the produced character, not Alt;
    * Alt+letter is recognised by the (Latin) virtual key, so it works under
      Cyrillic/Greek layouts.
    """
    if not key_down:
        return None

    right_alt = bool(control_key_state & RIGHT_ALT_PRESSED)
    left_alt = bool(control_key_state & LEFT_ALT_PRESSED)
    right_ctrl = bool(control_key_state & RIGHT_CTRL_PRESSED)
    left_ctrl = bool(control_key_state & LEFT_CTRL_PRESSED)
    shift = bool(control_key_state & SHIFT_PRESSED)

    is_altgr = right_alt and left_ctrl
    alt = (left_alt or right_alt) and not is_altgr
    ctrl = (left_ctrl or right_ctrl) and not is_altgr

    mods = Mod.NONE
    if shift:
        mods |= Mod.SHIFT
    if alt:
        mods |= Mod.ALT
    if ctrl:
        mods |= Mod.CTRL

    # AltGr composed character (e.g. non-Latin layouts): deliver the text.
    if is_altgr and unicode_char and unicode_char >= " ":
        return key_event(unicode_char.upper() if unicode_char.isalpha() else unicode_char,
                          Mod.SHIFT if shift else Mod.NONE, text=unicode_char)

    # Named navigation / function keys.
    name = _VK_NAMES.get(vk)
    if name is not None:
        return key_event(name, mods)

    # Ctrl+\\, Ctrl+], Ctrl+^, Ctrl+_ (Ctrl+/ and Ctrl+4..7 give the same characters).
    if ctrl and not alt and len(unicode_char) == 1 and ord(unicode_char) in CTRL_PUNCT:
        return key_event(CTRL_PUNCT[ord(unicode_char)], Mod.CTRL)  # the char already carries Shift

    # Alt+letter / Ctrl+letter by virtual key (layout independent).
    if 0x41 <= vk <= 0x5A and (alt or ctrl):
        return key_event(chr(vk), mods)

    # Printable character.
    if unicode_char and unicode_char >= " " and unicode_char != "\x7f":
        name = unicode_char.upper() if (len(unicode_char) == 1 and unicode_char.isalpha()) else unicode_char
        # Keep the Alt modifier (Alt+symbol), drop a bare shift into the text.
        keep = Mod.ALT if alt else Mod.NONE
        return key_event(name, keep, text=unicode_char)

    return None


def _decode_mouse_record(mouse_x: int, mouse_y: int, button_state: int,
                         control_key_state: int, event_flags: int) -> Event | None:
    MOUSE_MOVED = 0x0001
    MOUSE_WHEELED = 0x0004
    mods = Mod.NONE
    if control_key_state & SHIFT_PRESSED:
        mods |= Mod.SHIFT
    if control_key_state & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED):
        mods |= Mod.ALT
    if control_key_state & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED):
        mods |= Mod.CTRL
    buttons = 0
    if button_state & 0x0001:
        buttons |= MB_LEFT
    if button_state & 0x0002:
        buttons |= MB_RIGHT
    if button_state & 0x0004:
        buttons |= MB_MIDDLE
    if event_flags & MOUSE_WHEELED:
        # High word of button_state is signed wheel delta.
        delta = (button_state >> 16) & 0xFFFF
        if delta >= 0x8000:
            delta -= 0x10000
        return mouse_event(EventKind.MOUSE_WHEEL, mouse_x, mouse_y,
                           wheel=1 if delta > 0 else -1, mods=mods)
    if event_flags & MOUSE_MOVED:
        return mouse_event(EventKind.MOUSE_MOVE, mouse_x, mouse_y, buttons=buttons, mods=mods)
    if buttons:
        return mouse_event(EventKind.MOUSE_DOWN, mouse_x, mouse_y, buttons=buttons, mods=mods)
    return mouse_event(EventKind.MOUSE_UP, mouse_x, mouse_y, mods=mods)


class Win32Terminal:
    """Real Windows console terminal. Only constructed on win32."""

    is_headless = False

    # Set in __init__. Declared here so the type checker knows them off Windows too,
    # where __init__ refuses to run and its body is not analyzed.
    _k32: Any  # ctypes.windll.kernel32
    _hin: Any
    _hout: Any  # the buffer we draw in: the private buffer while started, else _hstd
    _old_in_mode: Any
    _old_out_mode: Any
    _old_in_cp: int
    _old_out_cp: int
    _wake_event: Any
    _started: bool
    _hstd: Any = None  # the startup (standard output) screen buffer
    _hbuf: Any = None  # the private screen buffer for the UI, None = draw in _hstd
    _on_private = False  # _hbuf is the active screen buffer
    _create_buffer: Callable[[], Any] | None = None
    _old_attr: int | None = None  # the startup buffer's text attribute (colours)
    _saved = False  # the original modes and colours have been read (once)
    _dirty = False  # start() changed the console; stop() has something to undo

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32Terminal is only available on Windows")
        self._k32 = ctypes.windll.kernel32
        std_handle, new_event = _handle_functions()
        self._hin = std_handle(-10)  # STD_INPUT_HANDLE
        self._hstd = self._hout = std_handle(-11)  # STD_OUTPUT_HANDLE
        self._old_in_cp = self._k32.GetConsoleCP()
        self._old_out_cp = self._k32.GetConsoleOutputCP()
        self._wake_event = new_event()
        self._create_buffer = _screen_buffer_factory()
        self._decoder = None  # set if VT input is ever enabled
        self._started = False
        self.depth = detect_depth()

    def _save_originals(self) -> None:
        """Read the console modes and the text attribute the program found (first start only)."""
        k32 = self._k32
        in_mode, out_mode = ctypes.c_ulong(), ctypes.c_ulong()
        if not k32.GetConsoleMode(self._hin, ctypes.byref(in_mode)):
            raise RuntimeError("standard input is not a console")
        if not k32.GetConsoleMode(self._hstd, ctypes.byref(out_mode)):
            raise RuntimeError("standard output is not a console")
        self._old_in_mode, self._old_out_mode = in_mode, out_mode
        info = _buffer_info(k32, self._hstd)
        self._old_attr = None if info is None else int(info.wAttributes)
        self._saved = True

    def _restore_originals(self) -> None:
        k32 = self._k32
        k32.SetConsoleMode(self._hin, self._old_in_mode)
        k32.SetConsoleMode(self._hstd, self._old_out_mode)
        k32.SetConsoleCP(self._old_in_cp)
        k32.SetConsoleOutputCP(self._old_out_cp)
        if self._old_attr is not None:
            k32.SetConsoleTextAttribute(self._hstd, self._old_attr)

    def _fit_private_buffer(self, w: int, h: int) -> None:
        """Make the private buffer and its window exactly ``w`` x ``h`` cells.

        A window may never be larger than its buffer: shrink the window to the
        smaller of now and target in each dimension, then size the buffer, then
        set the window."""
        k32 = self._k32
        cur = _buffer_info(k32, self._hbuf)
        if cur is not None:
            cw, ch = _window_size(cur)
            shrink = _SMALL_RECT(0, 0, min(cw, w) - 1, min(ch, h) - 1)
            k32.SetConsoleWindowInfo(self._hbuf, True, ctypes.byref(shrink))
        k32.SetConsoleScreenBufferSize(self._hbuf, _COORD(w, h))
        rect = _SMALL_RECT(0, 0, w - 1, h - 1)
        k32.SetConsoleWindowInfo(self._hbuf, True, ctypes.byref(rect))

    def _fit_to_startup_window(self) -> None:
        """Size the private buffer to the startup buffer's window (the shell may have resized it)."""
        info = _buffer_info(self._k32, self._hstd)
        if info is not None:
            self._fit_private_buffer(*_window_size(info))

    def _refit_after_resize(self) -> None:
        """After a window resize: buffer = window again (no scroll bars), at most the
        console's largest possible window."""
        if not self._on_private:
            return
        info = _buffer_info(self._k32, self._hbuf)
        if info is None:
            return
        w, h = _window_size(info)
        max_w, max_h = info.dwMaximumWindowSize.X, info.dwMaximumWindowSize.Y
        if max_w > 0 and max_h > 0:
            w, h = min(w, max_w), min(h, max_h)
        if (w, h) != (info.dwSize.X, info.dwSize.Y):
            self._fit_private_buffer(w, h)

    def _activate_private_buffer(self) -> None:
        """Make the private buffer the active one; without one, draw in the startup buffer."""
        if self._hbuf is None and self._create_buffer is not None:
            self._hbuf = self._create_buffer()
        if self._hbuf is None:
            return
        self._fit_to_startup_window()
        if not self._k32.SetConsoleActiveScreenBuffer(self._hbuf):
            self._k32.CloseHandle(self._hbuf)
            self._hbuf = None
            return
        self._hout, self._on_private = self._hbuf, True

    def start(self) -> None:
        """Enter VT input and output mode in a private screen buffer (or the alternate screen)."""
        k32 = self._k32
        if not self._saved:
            self._save_originals()
        self._dirty = True
        k32.SetConsoleMode(self._hin, ctypes.c_ulong(_IN_MODE))
        self._activate_private_buffer()
        if not k32.SetConsoleMode(self._hout, ctypes.c_ulong(_OUT_MODE)):
            self.stop()
            raise RuntimeError("cannot enable virtual terminal output (legacy console)")
        k32.SetConsoleCP(65001)
        k32.SetConsoleOutputCP(65001)
        self.write(("" if self._on_private else _ALT_ON) + _ENTER)
        self._started = True

    def stop(self) -> None:
        """Back to the startup buffer with the original modes, code pages and colours.

        Safe to call more than once; the originals stay saved for the next ``start``."""
        if self._started:
            self.write(_LEAVE + ("" if self._on_private else _ALT_OFF))
            # Drop unread mouse/key records (the release of the click that
            # chose Quit) so the shell does not receive them as input.
            self._k32.FlushConsoleInputBuffer(self._hin)
        if self._on_private:
            self._k32.SetConsoleActiveScreenBuffer(self._hstd)
            self._hout, self._on_private = self._hstd, False
        if self._saved and (self._started or self._dirty):
            self._restore_originals()
        self._started = self._dirty = False

    def close(self) -> None:
        """Stop, then free the private screen buffer (a later ``start`` makes a new one)."""
        self.stop()
        if self._hbuf is not None:
            self._k32.CloseHandle(self._hbuf)
            self._hbuf = None

    def size(self) -> tuple[int, int]:
        """The visible console window size as ``(width, height)`` in cells."""
        info = _buffer_info(self._k32, self._hout)
        if info is not None:
            w = info.srWindow.Right - info.srWindow.Left + 1
            h = info.srWindow.Bottom - info.srWindow.Top + 1
            return max(1, w), max(1, h)
        return 80, 25

    def read(self, timeout: float | None) -> list[Event]:
        """Wait up to ``timeout`` seconds for console input and return the decoded events."""
        ms = _MAX_WAIT_MS if timeout is None else max(0, int(timeout * 1000))
        handles = (ctypes.c_void_p * 2)(self._hin, self._wake_event)
        WAIT_TIMEOUT = 0x102
        rc = self._k32.WaitForMultipleObjects(2, handles, False, ms)
        if rc == WAIT_TIMEOUT or rc == (0 + 1):  # wake event signalled
            return []
        return self._read_pending()

    def _read_pending(self) -> list[Event]:
        from ctypes import wintypes

        class KEY_EVENT_RECORD(ctypes.Structure):
            _fields_ = [("bKeyDown", wintypes.BOOL), ("wRepeatCount", ctypes.c_ushort),
                        ("wVirtualKeyCode", ctypes.c_ushort),
                        ("wVirtualScanCode", ctypes.c_ushort),
                        ("UnicodeChar", ctypes.c_wchar),
                        ("dwControlKeyState", wintypes.DWORD)]

        class MOUSE_EVENT_RECORD(ctypes.Structure):
            _fields_ = [("dwMousePosition", _COORD), ("dwButtonState", wintypes.DWORD),
                        ("dwControlKeyState", wintypes.DWORD), ("dwEventFlags", wintypes.DWORD)]

        class WINDOW_BUFFER_SIZE_RECORD(ctypes.Structure):
            _fields_ = [("dwSize", _COORD)]

        class _EVENT_UNION(ctypes.Union):
            _fields_ = [("KeyEvent", KEY_EVENT_RECORD), ("MouseEvent", MOUSE_EVENT_RECORD),
                        ("WindowBufferSizeEvent", WINDOW_BUFFER_SIZE_RECORD),
                        ("pad", ctypes.c_byte * 16)]

        class INPUT_RECORD(ctypes.Structure):
            _fields_ = [("EventType", ctypes.c_ushort), ("Event", _EVENT_UNION)]

        count = wintypes.DWORD()
        if not self._k32.GetNumberOfConsoleInputEvents(self._hin, ctypes.byref(count)):
            return []
        n = count.value
        if n == 0:
            return []
        buf = (INPUT_RECORD * n)()
        read = wintypes.DWORD()
        if not self._k32.ReadConsoleInputW(self._hin, buf, n, ctypes.byref(read)):
            return []
        events: list[Event] = []
        for i in range(read.value):
            rec = buf[i]
            if rec.EventType == 0x0001:  # KEY_EVENT
                ke = rec.Event.KeyEvent
                ev = decode_key_record(ke.wVirtualKeyCode, ke.UnicodeChar or "",
                                       ke.dwControlKeyState, bool(ke.bKeyDown))
                if ev is not None:
                    events.append(ev)
            elif rec.EventType == 0x0002:  # MOUSE_EVENT
                me = rec.Event.MouseEvent
                ev = _decode_mouse_record(me.dwMousePosition.X, me.dwMousePosition.Y,
                                          me.dwButtonState, me.dwControlKeyState, me.dwEventFlags)
                if ev is not None:
                    events.append(ev)
            elif rec.EventType == 0x0004:  # WINDOW_BUFFER_SIZE_EVENT
                self._refit_after_resize()
                w, h = self.size()
                events.append(resize_event(w, h))
        return events

    def write(self, text: str) -> None:
        """Write the VT string to the console, counting UTF-16 units."""
        # WriteConsoleW counts UTF-16 code units, not Python code points; pass
        # the unit count or non-BMP glyphs truncate the write (see utf16_units).
        written = ctypes.c_ulong()
        write_console_w(self._k32, self._hout, text, ctypes.byref(written))

    def wake(self) -> None:
        """Break a blocked ``read`` by signalling the wake event."""
        self._k32.SetEvent(self._wake_event)

    def set_clipboard(self, text: str) -> None:
        """Put ``text`` on the clipboard through the OSC 52 escape sequence."""
        # OSC 52 works in Windows Terminal; a GlobalAlloc path is left for later.
        import base64

        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.write(f"\x1b]52;c;{b64}\x07")
