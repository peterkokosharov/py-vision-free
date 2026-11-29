# py_vision_free.icons

Source: `src/py_vision_free/icons.py`

Icons: named one-column glyphs with a unicode, a CP437 and an ASCII variant.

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

## register_icon

```
register_icon(name: str, unicode: str, cp437: str, ascii: str, *, replace: bool = False) -> None
```

Add an icon. Raises ValueError for a bad glyph or an existing name
(unless ``replace``).

## unregister_icon

```
unregister_icon(name: str) -> None
```

Remove an icon (KeyError if unknown).

## icon_names

```
icon_names() -> list[str]
```

The names of all registered icons.

## glyphs

```
glyphs(name: str) -> dict[str, str]
```

All three variants of ``name`` (KeyError if unknown).

## variant_for

```
variant_for(profile, env=None) -> str
```

The variant a TermProfile (or None) can show. ``env`` (default: the
process environment) is read for a CJK locale, which downgrades unicode
to ascii.

## set_active_profile

```
set_active_profile(profile) -> None
```

Choose the last-resort variant: used by :func:`icon` without a profile
and by buffers that have none.

## active_variant

```
active_variant() -> str
```

The icon variant in use (e.g. ``"unicode"`` or ``"ascii"``).

## icon

```
icon(name: str, profile=None) -> str
```

The glyph for ``name``: for ``profile`` when given, else the active
variant. KeyError if the name is unknown.

## expand_icons

```
expand_icons(text: str) -> str
```

Turn ``{name}`` markup into placeholder code points (the glyph is
chosen when drawn); ``{{`` and ``}}`` become literal braces; unknown
names stay as typed.

## escape

```
escape(text: str) -> str
```

Make a user or data string safe for a label: its braces stay braces.

## resolve_sentinel

```
resolve_sentinel(ch: str, variant: str | None = None) -> str
```

The glyph a placeholder stands for in ``variant`` (default: the active
one); any other character, or a retired icon, comes back unchanged.

## resolve

```
resolve(text: str, profile=None) -> str
```

``text`` with every placeholder replaced by the glyph for ``profile``
(None: the active variant), as a screen would draw it.

## table_text

```
table_text() -> str
```

The full table in all three variants, as plain text (docs/screens).

## Constants

- `VARIANTS = ("unicode", "cp437", "ascii")`
- `EMOJI_RISK = frozenset("⚙‼☺⚠✔✖▶◀ℹ✏✉☎⌛⌨♻⭐✂☑✅❌❤☀☁☂♥♦♠♣⚡⏩⏪▪▫◻◼◽◾")`
- `CP437_GLYPHS = frozenset( "☺☻♥♦♣♠•◘○◙♂♀♪♫☼►◄↕‼¶§▬↨↑↓→←∟↔▲▼⌂" + bytes(range(0x20, 0...`
- `SENTINEL_BASE = 0xF0000`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
