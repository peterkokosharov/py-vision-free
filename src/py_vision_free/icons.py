# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Icons: named one-column glyphs with a unicode, a CP437 and an ASCII variant.

Every icon is a single character of display width 1 (no emoji, no variation
selectors, no Nerd Font private-use code points), so a label with an icon in
front measures and aligns like any other text.

Variants and the profile that picks them (:func:`variant_for`):

* ``unicode``  UTF-8 terminals (xterm and friends, FreeBSD vt in UTF-8);
* ``cp437``    the Linux text console in UTF-8 mode. Its font is a CP437-style
  font, so only glyphs of the CP437 repertoire are safe. They are written as
  the Unicode code points that map to those CP437 cells (for example U+221A
  for the check mark), never as raw CP437 bytes: the toolkit always emits
  UTF-8;
* ``ascii``    profiles whose glyph set is ``ascii``: a Linux console without
  a UTF-8 locale, ``cons25`` (the profile cannot assume UTF-8 there, so it
  gets ASCII rather than CP437), and any plain-ASCII profile. A CJK locale
  (LC_ALL / LC_CTYPE / LANG, first one set, starting with zh, ja or ko) also
  turns ``unicode`` into ``ascii``: several unicode glyphs here have East Asian
  width class "A" (ambiguous), which this toolkit, Windows Terminal, xterm and
  the Linux console draw one column wide, but terminals in CJK locales often
  draw two, which would break every column. The ``cp437`` variant is not
  affected (the Linux console font is always one column).

A profile whose glyph set is ``cp437-safe`` also gets ``cp437``.

Labels carry an icon as ``{name}`` markup, for example
``MenuItem("{settings} ~S~ettings", ...)``. Widgets keep the label as typed
(apart from the markup becoming a one-column placeholder code point from
plane 15, so hot-key indexes and widths are computed on the final layout) and
the glyph is chosen at DRAW time: the buffer of the Program's screen knows its
terminal profile and turns the placeholder into that variant's glyph. A widget
can therefore be built before any Program exists, or drawn under two
programs with different profiles, and a profile switch
(``Screen.set_profile``) changes what is drawn. Only a buffer without a
profile falls back to the variant set by :func:`set_active_profile` (unicode
unless changed). An unknown name is left as typed.

Literal braces: ``{{`` renders ``{`` and ``}}`` renders ``}``, so ``{{ok}}``
shows the text ``{ok}``. Run user or data strings through :func:`escape`
before they go into a label, so they can never become an icon.

Glyph table (unicode / cp437 / ascii)::

    name      unicode  cp437  ascii   note
    settings  ☼        ☼      *       sun; the gear U+2699 is often drawn as a colour emoji
    home      ⌂        ⌂      H
    ok        ✓        √      +
    error     ✗        x      x       CP437 has no cross mark
    file      ≡        ≡      =
    folder    ■        ■      #
    sound     ♫        ♫      d
    next      ►        ►      >
    prev      ◄        ◄      <
    warning   !        ‼      !       U+203C has an emoji form, so unicode uses a plain "!"
    agent     ☻        ☺      @       U+263A has an emoji form; the filled face does not
    up        ▲        ▲      ^
    down      ▼        ▼      v
    info      i        i      i
    lock      ◘        ◘      L       inverse bullet (a padlock needs emoji)
    search    ○        ○      o
    edit      ✎        ¶      e       pencil / pilcrow
    run       »        »      >
    stop      █        █      X
    money     €        ε      E       CP437 has no euro sign; epsilon looks closest

Rules checked when an icon is registered: one code point, width 1, East Asian
width not Wide/Fullwidth, not a mark/control/space/private-use character, not
an emoji-prone unicode glyph; the cp437 variant must encode in CP437; the
ascii variant must be printable ASCII without ``~``, ``{`` or ``}`` (those
would break hot-key parsing and the markup).
"""

from __future__ import annotations

import os
import re
import unicodedata

from .text import char_width

VARIANTS = ("unicode", "cp437", "ascii")

# Code points terminals commonly draw as colour emoji (or that have an emoji
# form) even without a variation selector. Refused as unicode glyphs.
EMOJI_RISK = frozenset("⚙‼☺⚠✔✖▶◀ℹ✏✉☎⌛⌨♻⭐✂☑✅❌❤☀☁☂♥♦♠♣⚡⏩⏪▪▫◻◼◽◾")

# What the CP437 font cells show: the VGA glyphs of the control codes
# 0x01-0x1F and 0x7F, the printable ASCII, and the upper half of the code page.
CP437_GLYPHS = frozenset(
    "☺☻♥♦♣♠•◘○◙♂♀♪♫☼►◄↕‼¶§▬↨↑↓→←∟↔▲▼⌂"
    + bytes(range(0x20, 0x7F)).decode("ascii")
    + bytes(range(0x80, 0x100)).decode("cp437"))

_registry: dict[str, tuple[str, str, str]] = {}
_active = "unicode"  # last-resort variant for a buffer without a profile
_MARKUP = re.compile(r"\{\{|\}\}|\{([A-Za-z0-9_-]+)\}")

# Placeholder code points (plane 15, private use, one column wide) stand for an
# icon inside widget text until it is drawn. Codes are handed out once per name.
SENTINEL_BASE = 0xF0000
_codes: dict[str, str] = {}
_by_code: dict[str, str] = {}


def _check(name: str, variant: str, ch: str) -> None:
    where = f"icon {name!r} {variant} {ch!r}"
    if len(ch) != 1:
        raise ValueError(f"{where}: must be exactly one code point")
    if char_width(ch) != 1 or unicodedata.east_asian_width(ch) in ("W", "F"):
        raise ValueError(f"{where}: display width must be 1")
    cp = ord(ch)
    if unicodedata.category(ch)[0] in ("M", "C", "Z"):
        raise ValueError(f"{where}: mark, control, space or private-use character")
    if 0xFE00 <= cp <= 0xFE0F or 0xE000 <= cp <= 0xF8FF or cp >= 0x1F000:
        raise ValueError(f"{where}: variation selector, private use or emoji plane")
    if variant == "unicode" and ch in EMOJI_RISK:
        raise ValueError(f"{where}: emoji-prone glyph")
    if variant == "cp437" and ch not in CP437_GLYPHS:
        raise ValueError(f"{where}: not in CP437")
    if variant == "ascii" and not (ch.isascii() and ch.isprintable() and ch != " "
                                   and ch not in "~{}"):
        raise ValueError(f"{where}: must be printable ASCII without ~ {{ }}")


def register_icon(name: str, unicode: str, cp437: str, ascii: str, *,
                  replace: bool = False) -> None:
    """Add an icon. Raises ValueError for a bad glyph or an existing name
    (unless ``replace``)."""
    if not _MARKUP.fullmatch("{" + name + "}"):
        raise ValueError(f"bad icon name {name!r}")
    if name in _registry and not replace:
        raise ValueError(f"icon {name!r} is already registered")
    for variant, ch in zip(VARIANTS, (unicode, cp437, ascii), strict=False):
        _check(name, variant, ch)
    _registry[name] = (unicode, cp437, ascii)
    if name not in _codes:
        _codes[name] = chr(SENTINEL_BASE + len(_codes))
        _by_code[_codes[name]] = name


def unregister_icon(name: str) -> None:
    """Remove an icon (KeyError if unknown)."""
    del _registry[name]


def icon_names() -> list[str]:
    """The names of all registered icons."""
    return list(_registry)


def glyphs(name: str) -> dict[str, str]:
    """All three variants of ``name`` (KeyError if unknown)."""
    return dict(zip(VARIANTS, _registry[name], strict=False))


def _cjk_locale(env) -> bool:
    for var in ("LC_ALL", "LC_CTYPE", "LANG"):
        val = env.get(var)
        if val:  # the first non-empty variable decides, as in POSIX
            return val.lower().startswith(("zh", "ja", "ko"))
    return False


def variant_for(profile, env=None) -> str:
    """The variant a TermProfile (or None) can show. ``env`` (default: the
    process environment) is read for a CJK locale, which downgrades unicode
    to ascii."""
    if profile is not None:
        if profile.glyph_set == "ascii":
            return "ascii"
        if profile.glyph_set == "cp437-safe" or profile.name == "linux":
            return "cp437"
    if _cjk_locale(os.environ if env is None else env):
        return "ascii"
    return "unicode"


def set_active_profile(profile) -> None:
    """Choose the last-resort variant: used by :func:`icon` without a profile
    and by buffers that have none."""
    global _active
    _active = variant_for(profile)


def active_variant() -> str:
    """The icon variant in use (e.g. ``"unicode"`` or ``"ascii"``)."""
    return _active


def icon(name: str, profile=None) -> str:
    """The glyph for ``name``: for ``profile`` when given, else the active
    variant. KeyError if the name is unknown."""
    variant = variant_for(profile) if profile is not None else _active
    return _registry[name][VARIANTS.index(variant)]


def expand_icons(text: str) -> str:
    """Turn ``{name}`` markup into placeholder code points (the glyph is
    chosen when drawn); ``{{`` and ``}}`` become literal braces; unknown
    names stay as typed."""
    if "{" not in text and "}" not in text:
        return text

    def sub(m: re.Match) -> str:
        whole, name = m.group(0), m.group(1)
        if whole == "{{":
            return "{"
        if whole == "}}":
            return "}"
        return _codes[name] if name in _registry else whole

    return _MARKUP.sub(sub, text)


def escape(text: str) -> str:
    """Make a user or data string safe for a label: its braces stay braces."""
    return text.replace("{", "{{").replace("}", "}}")


def resolve_sentinel(ch: str, variant: str | None = None) -> str:
    """The glyph a placeholder stands for in ``variant`` (default: the active
    one); any other character, or a retired icon, comes back unchanged."""
    name = _by_code.get(ch)
    if name is None or name not in _registry:
        return ch
    return _registry[name][VARIANTS.index(variant or _active)]


def resolve(text: str, profile=None) -> str:
    """``text`` with every placeholder replaced by the glyph for ``profile``
    (None: the active variant), as a screen would draw it."""
    variant = variant_for(profile) if profile is not None else None
    return "".join(resolve_sentinel(c, variant) for c in text)


def table_text() -> str:
    """The full table in all three variants, as plain text (docs/screens)."""
    lines = ["name      unicode  cp437  ascii", "--------  -------  -----  -----"]
    for name in _registry:
        u, c, a = _registry[name]
        lines.append(f"{name:<8}  {u:^7}  {c:^5}  {a:^5}")
    return "\n".join(lines)


def _builtin() -> None:
    for row in (
        ("settings", "☼", "☼", "*"),
        ("home", "⌂", "⌂", "H"),
        ("ok", "✓", "√", "+"),
        ("error", "✗", "x", "x"),
        ("file", "≡", "≡", "="),
        ("folder", "■", "■", "#"),
        ("sound", "♫", "♫", "d"),
        ("next", "►", "►", ">"),
        ("prev", "◄", "◄", "<"),
        ("warning", "!", "‼", "!"),
        ("agent", "☻", "☺", "@"),
        ("up", "▲", "▲", "^"),
        ("down", "▼", "▼", "v"),
        ("info", "i", "i", "i"),
        ("lock", "◘", "◘", "L"),
        ("search", "○", "○", "o"),
        ("edit", "✎", "¶", "e"),
        ("run", "»", "»", ">"),
        ("stop", "█", "█", "X"),
        ("money", "€", "ε", "E"),
    ):
        register_icon(*row)


_builtin()
