# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Terminal profiles: what a given console can show and send.

A :class:`TermProfile` is chosen once from the environment (``TERM``, locale,
an optional platform hint) and tells the rest of the toolkit about the quirks
of the Linux text console and the FreeBSD syscons console (``cons25``):

* colour depth (both are 16-colour consoles);
* whether mouse reporting may be switched on at all (``ESC[M`` is both the
  cons25 F1 key and the X10 mouse prefix, so cons25 never enables the mouse);
* the glyph set (``unicode``, ``ascii`` or ``cp437-safe``) used for boxes,
  shades, arrows and marks;
* whether ``bold`` means a bright foreground (VGA-style text mode);
* extra input sequences that differ from xterm.

Only the SGR (1006) mouse protocol is ever used, so ``mouse_mode`` is either
``None`` or ``"sgr"``, never ``"x10"``.

The cons25 sequences are taken from public termcap knowledge and were not
checked on a live FreeBSD console.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..color import detect_depth

# Linux console: F1-F5 arrive as ESC [ [ A .. E (the letter after "[[").
_LINUX_BRACKET_KEYS = {"A": "F1", "B": "F2", "C": "F3", "D": "F4", "E": "F5"}

# FreeBSD syscons (cons25): CSI final letters that differ from xterm.
_CONS25_CSI_KEYS = {
    "M": "F1", "N": "F2", "O": "F3", "P": "F4", "Q": "F5", "R": "F6",
    "S": "F7", "T": "F8", "U": "F9", "V": "F10", "W": "F11", "X": "F12",
    "H": "Home", "F": "End", "I": "PageUp", "G": "PageDown", "L": "Insert",
}


def _utf8_locale(env: dict[str, str]) -> bool:
    for var in ("LC_ALL", "LC_CTYPE", "LANG"):
        val = env.get(var)
        if val:  # the first non-empty variable decides, as in POSIX
            low = val.lower()
            return "utf-8" in low or "utf8" in low
    return False


@dataclass(frozen=True, eq=False)
class TermProfile:
    name: str = "xterm"
    colour_depth: int = 256
    mouse_enabled: bool = True
    mouse_mode: str | None = "sgr"  # None or "sgr"; never "x10"
    glyph_set: str = "unicode"  # "unicode", "ascii" or "cp437-safe"
    bold_is_bright: bool = False
    # Key tables used by VTInputDecoder; empty means "plain xterm".
    bracket_keys: dict[str, str] = field(default_factory=dict)  # ESC [ [ <x>
    csi_keys: dict[str, str] = field(default_factory=dict)  # ESC [ <x> overrides
    # Touch screen: a single tap is a click; no hover, double-click or drag.
    touch: bool = False

    @classmethod
    def for_touch(cls) -> TermProfile:
        """The profile for a touch front-end: SGR mouse on, touch input enabled."""
        return cls(name="touch", mouse_enabled=True, mouse_mode="sgr", touch=True)

    @classmethod
    def from_env(cls, env: dict[str, str], platform_hint: str = "") -> TermProfile:
        """Pick a profile from the environment (``TERM`` and friends) and a platform hint."""
        term = (env.get("TERM") or "").lower()
        depth = detect_depth(env)
        if term == "linux":
            return cls(
                name="linux", colour_depth=depth,
                mouse_enabled=False, mouse_mode=None,
                glyph_set="unicode" if _utf8_locale(env) else "ascii",
                bold_is_bright=True, bracket_keys=dict(_LINUX_BRACKET_KEYS),
            )
        if term.startswith("cons25"):
            return cls(
                name="cons25", colour_depth=depth,
                mouse_enabled=False, mouse_mode=None,
                glyph_set="ascii", bold_is_bright=True,
                csi_keys=dict(_CONS25_CSI_KEYS),
            )
        remote = any(env.get(v) for v in ("SSH_CONNECTION", "SSH_TTY", "TMUX"))
        if (platform_hint.lower().startswith("freebsd") and term == "xterm"
                and not remote):
            # vt(4) speaks xterm sequences and handles SGR mouse; over SSH or
            # tmux the terminal is a generic xterm, not the local console.
            return cls(name="freebsd-vt", colour_depth=max(depth, 16),
                       glyph_set="unicode" if _utf8_locale(env) else "ascii")
        return cls(name="xterm", colour_depth=depth)
