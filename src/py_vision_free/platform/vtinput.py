# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Decode a VT/xterm input byte stream into events.

Handles CSI and SS3 function/arrow keys with xterm modifier parameters,
``ESC`` + key as Alt, SGR mouse reports (``ESC[<b;x;yM``/``m``), and
bracketed paste (``ESC[200~`` ... ``ESC[201~``). It is a pure incremental
decoder: ``feed(bytes)`` returns the events it can complete and keeps any
partial tail for the next call; ``flush()`` resolves a dangling lone ESC into
an ``Esc`` key once the caller has decided the timeout passed.
"""

from __future__ import annotations

import codecs

from ..events import (
    MB_LEFT,
    MB_MIDDLE,
    MB_RIGHT,
    Event,
    EventKind,
    Mod,
    key_event,
    mouse_event,
    paste_event,
)

ESC = 0x1B

# Upper bound, in bytes, on one bracketed paste. If ``ESC[201~`` has not
# arrived once this many bytes are buffered, the paste so far is delivered
# (truncated to this size) and the decoder returns to normal key decoding, so
# an unterminated paste can never grow the buffer without bound.
MAX_PASTE_BYTES = 1024 * 1024
MAX_PARAM_DIGITS = 9  # a longer CSI number is hostile or garbage; no real key needs it

# Final CSI letters / SS3 letters -> key name.
_CSI_LETTER = {
    "A": "Up", "B": "Down", "C": "Right", "D": "Left",
    "H": "Home", "F": "End",
    "P": "F1", "Q": "F2", "R": "F3", "S": "F4",
    "Z": "Tab",  # Shift-Tab arrives as CSI Z
}
# CSI <n> ~ keys.
_CSI_TILDE = {
    1: "Home", 2: "Insert", 3: "Delete", 4: "End", 5: "PageUp", 6: "PageDown",
    7: "Home", 8: "End",
    11: "F1", 12: "F2", 13: "F3", 14: "F4", 15: "F5",
    17: "F6", 18: "F7", 19: "F8", 20: "F9", 21: "F10", 23: "F11", 24: "F12",
}


def _mods_from_param(param: int) -> Mod:
    """xterm modifier parameter (2..8) -> Mod flags."""
    bits = param - 1
    mods = Mod.NONE
    if bits & 1:
        mods |= Mod.SHIFT
    if bits & 2:
        mods |= Mod.ALT
    if bits & 4:
        mods |= Mod.CTRL
    return mods


_CTRL_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x0A: "Enter",
    0x7F: "Backspace",
}


# 0x1C..0x1F are Ctrl+\\, Ctrl+], Ctrl+^ and Ctrl+_ (also what Ctrl+4..7 and Ctrl+/ send). One
# canonical name each; keyprofile.canon_key maps the synonyms so a keys.ini alias matches.
_CTRL_PUNCT = {0x1C: "\\", 0x1D: "]", 0x1E: "^", 0x1F: "_"}


class VTInputDecoder:
    """Turns the bytes a VT terminal sends into key, mouse and paste events; keeps an unfinished
    sequence for the next ``feed``."""

    def __init__(self, profile=None) -> None:
        # ``profile`` (a TermProfile or None) adds console-specific keys; the
        # extra tables apply only when one is given, because e.g. ESC[G is
        # "cursor column" for xterm but PageDown on cons25.
        self._bracket_keys = dict(getattr(profile, "bracket_keys", None) or {})
        self._csi_keys = dict(getattr(profile, "csi_keys", None) or {})
        self._linux = profile is not None and bool(self._bracket_keys)
        self._buf = bytearray()
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._in_paste = False
        self._discard = False  # skipping an over-cap paste tail up to ESC[201~
        self._paste: list[str] = []

    def feed(self, data: bytes) -> list[Event]:
        """Add input bytes and return the events completed so far; partial sequences wait."""
        self._buf.extend(data)
        events: list[Event] = []
        while self._buf:
            consumed, evs = self._step()
            if consumed == 0:
                break  # need more bytes
            del self._buf[:consumed]
            events.extend(evs)
        return events

    def pending_escape(self) -> bool:
        """True while an incomplete ``ESC``-prefixed sequence is buffered.

        The caller uses this to bound its next read with the short escape
        timeout, so a lone ``ESC`` (or a truncated ``ESC [`` / ``ESC O``) is
        resolved quickly instead of waiting for the next, unrelated keystroke.
        A pending bracketed paste is not an escape in this sense.
        """
        return not (self._in_paste or self._discard) and bool(self._buf) and self._buf[0] == ESC

    def flush(self) -> list[Event]:
        """Resolve a stuck ``ESC``-prefixed partial sequence into an Esc key.

        Called only after the caller's bounded escape timeout elapsed with no
        further bytes: any ``ESC`` still buffered is then a real lone Escape (or
        a sequence the terminal truncated, e.g. ``ESC [`` with nothing after).
        A single Esc key is emitted and the partial bytes are dropped so the
        parser can never wedge on them.
        """
        if self._in_paste or self._discard:
            return []
        if self._buf and self._buf[0] == ESC:
            self._buf.clear()
            return [key_event("Esc")]
        return []

    # -- internal ----------------------------------------------------------

    def _step(self) -> tuple[int, list[Event]]:
        b = self._buf
        first = b[0]

        if self._discard:
            return self._step_discard()
        if self._in_paste:
            return self._step_paste()

        if first == ESC:
            if len(b) == 1:
                return 0, []  # wait: might be a sequence or a lone Esc
            second = b[1]
            if second == ord("["):
                return self._step_csi()
            if second == ord("O"):
                return self._step_ss3()
            if second == ESC:
                # ESC ESC -> one Esc, keep the rest.
                return 1, [key_event("Esc")]
            if second in (0x0D, 0x0A):
                return 2, [key_event("Enter", Mod.ALT)]  # ESC CR / ESC LF
            # ESC + char == Alt+char
            text, length = self._decode_one(1)
            if text is None:
                return 0, []
            name = text.upper() if text.isalpha() else text
            return 1 + length, [key_event(name, Mod.ALT, text=text)]

        if first < 0x20 or first == 0x7F:
            ctrl_name = _CTRL_NAMES.get(first)
            if ctrl_name is not None:
                return 1, [key_event(ctrl_name)]
            # Ctrl+letter: 0x01->A .. 0x1A->Z
            if 1 <= first <= 26:
                return 1, [key_event(chr(ord("A") + first - 1), Mod.CTRL)]
            if first in _CTRL_PUNCT:
                return 1, [key_event(_CTRL_PUNCT[first], Mod.CTRL)]
            return 1, []  # drop other controls (0x00)

        # Printable: decode one UTF-8 character.
        text, length = self._decode_one(0)
        if text is None:
            return 0, []
        name = text.upper() if (len(text) == 1 and text.isalpha()) else text
        return length, [key_event(name, text=text)]

    def _decode_one(self, offset: int) -> tuple[str | None, int]:
        """Decode exactly one character starting at ``offset`` in the buffer."""
        b = self._buf
        lead = b[offset]
        if lead < 0x80:
            return chr(lead), 1
        if 0xC2 <= lead <= 0xDF:
            need = 2
        elif 0xE0 <= lead <= 0xEF:
            need = 3
        elif 0xF0 <= lead <= 0xF4:
            need = 4
        else:
            # Stray continuation byte or a byte that never starts a valid
            # sequence (0xC0, 0xC1, 0xF5..0xFF): replace it right away.
            return "\ufffd", 1
        have = min(need, len(b) - offset)
        for k in range(1, have):
            if not 0x80 <= b[offset + k] <= 0xBF:
                return "\ufffd", 1  # truncated sequence: do not wait
        if have < need:
            return None, 0  # valid so far; wait for the rest
        try:
            return bytes(b[offset:offset + need]).decode("utf-8"), need
        except UnicodeDecodeError:
            return "\ufffd", 1  # e.g. overlong or surrogate

    def _step_csi(self) -> tuple[int, list[Event]]:
        b = self._buf
        # b[0]=ESC b[1]='['
        i = 2
        if i < len(b) and b[i] == ord("<"):
            return self._step_mouse_sgr()
        # ECMA-48: parameter bytes (0x30-0x3F) come first, then intermediate
        # bytes (0x20-0x2F), then the final byte (0x40-0x7E). The scan runs over
        # both kinds and stops at the first byte above 0x3F, so an intermediate such as the Space in
        # the DECSCUSR reply ``ESC[1 q`` is consumed and the final ``q`` is seen
        # for what it is instead of leaking out as a typed key.
        params_start = i
        while i < len(b) and 0x20 <= b[i] <= 0x3F:
            i += 1
        if i >= len(b):
            return 0, []  # incomplete
        if b[i] < 0x20:
            # A C0 control (or a new ESC) inside the sequence aborts it: the
            # partial prefix is dropped and the control byte is decoded on its
            # own next step, so Ctrl-C and friends are never swallowed.
            return i, []
        final = b[i]
        param_str = bytes(b[params_start:i]).decode("ascii", "replace")
        consumed = i + 1

        if self._linux and final == ord("[") and not param_str:
            # Linux console F1-F5: ESC [ [ A..E
            if i + 1 >= len(b):
                return 0, []  # wait for the letter
            name = self._bracket_keys.get(chr(b[i + 1]))
            return i + 2, [key_event(name)] if name else []

        # Bracketed paste start.
        if param_str == "200" and final == ord("~"):
            self._in_paste = True
            self._paste = []
            return consumed, []

        fields = param_str.split(";") if param_str else []
        if any(len(p) > MAX_PARAM_DIGITS for p in fields):
            return consumed, []  # absurd number (int() would raise past 4300 digits): drop it
        params = [int(p) for p in fields if p.isdigit()]
        mods = Mod.NONE
        if len(params) >= 2:
            mods = _mods_from_param(params[1])

        if final == ord("u"):
            return consumed, self._csi_u(params, mods)

        if final == ord("~"):
            code = params[0] if params else 0
            name = _CSI_TILDE.get(code)
            if name:
                return consumed, [key_event(name, mods)]
            return consumed, []

        if final == ord("R") and len(params) >= 2 and params[0] != 1:
            return consumed, []  # a cursor position report (row;col), not F3 (always 1;mod)
        letter = chr(final)
        name = self._csi_keys.get(letter) or _CSI_LETTER.get(letter)
        if name:
            if name == "Tab":
                return consumed, [key_event("Tab", mods | Mod.SHIFT)]
            return consumed, [key_event(name, mods)]
        return consumed, []

    @staticmethod
    def _csi_u(params: list[int], mods: Mod) -> list[Event]:
        """Kitty-style ``CSI codepoint ; modifiers u``; unknown keys -> no event."""
        if not params:
            return []
        cp = params[0]
        named = {13: "Enter", 9: "Tab", 27: "Esc", 127: "Backspace", 8: "Backspace"}
        if cp in named:
            return [key_event(named[cp], mods)]
        if 0x20 <= cp <= 0x10FFFF and not 0x7F <= cp <= 0x9F and not 0xD800 <= cp <= 0xDFFF:
            text = chr(cp)
            name = text.upper() if text.isalpha() else text
            if mods & (Mod.CTRL | Mod.ALT):
                return [key_event(name, mods)]
            return [key_event(name, mods, text=text)]
        return []

    def _step_ss3(self) -> tuple[int, list[Event]]:
        b = self._buf
        # ESC O <letter>
        if len(b) < 3:
            return 0, []
        letter = chr(b[2])
        name = _CSI_LETTER.get(letter)
        if name:
            return 3, [key_event(name)]
        return 3, []

    def _step_mouse_sgr(self) -> tuple[int, list[Event]]:
        b = self._buf
        # ESC [ < params (M|m)
        i = 3
        while i < len(b) and b[i] not in (ord("M"), ord("m")):
            i += 1
        if i >= len(b):
            return 0, []
        final = b[i]
        body = bytes(b[3:i]).decode("ascii", "replace")
        consumed = i + 1
        try:
            code, sx, sy = (int(p) for p in body.split(";"))
        except ValueError:
            return consumed, []
        x = sx - 1
        y = sy - 1
        mods = Mod.NONE
        if code & 4:
            mods |= Mod.SHIFT
        if code & 8:
            mods |= Mod.ALT
        if code & 16:
            mods |= Mod.CTRL
        if code & 64:  # wheel
            wheel = 1 if (code & 1) == 0 else -1
            return consumed, [mouse_event(EventKind.MOUSE_WHEEL, x, y, wheel=wheel, mods=mods)]
        button_bits = code & 3
        buttons = {0: MB_LEFT, 1: MB_MIDDLE, 2: MB_RIGHT}.get(button_bits, 0)
        if code & 32:  # motion
            return consumed, [mouse_event(EventKind.MOUSE_MOVE, x, y, buttons=buttons, mods=mods)]
        if final == ord("M"):
            return consumed, [mouse_event(EventKind.MOUSE_DOWN, x, y, buttons=buttons, mods=mods)]
        return consumed, [mouse_event(EventKind.MOUSE_UP, x, y, buttons=buttons, mods=mods)]

    def _step_discard(self) -> tuple[int, list[Event]]:
        """Drop bytes of an over-cap paste until ``ESC[201~`` (inclusive)."""
        term = b"[201~"
        b = self._buf
        end = bytes(b).find(term)
        if end != -1:
            self._discard = False
            return end + len(term), []
        keep = len(term) - 1  # a terminator may be split across reads
        if len(b) <= keep:
            return 0, []
        return len(b) - keep, []

    def _step_paste(self) -> tuple[int, list[Event]]:
        b = self._buf
        end = bytes(b).find(b"\x1b[201~")
        if end == -1:
            if len(b) <= MAX_PASTE_BYTES:
                return 0, []  # wait for more bytes
            # Overflow: deliver the capped paste, then swallow the rest of the
            # payload (no key events) until the terminator arrives.
            consumed = MAX_PASTE_BYTES
            end = MAX_PASTE_BYTES
            self._discard = True
        else:
            consumed = end + len(b"\x1b[201~")
            end = min(end, MAX_PASTE_BYTES)
        text = self._decoder.decode(bytes(b[:end]), final=True)
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._in_paste = False
        return consumed, [paste_event(text)]
