# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""RichView: read-only, scrollable text made of styled spans.

A :class:`Span` is a piece of text with a theme role (``"rich.heading"``,
``"rich.code"``, ...) and the flags bold, underline and reverse. A line is a
list of spans; a view shows many lines on a :class:`Scroller`, so the linked
scroll bars, the arrow / PageUp / PageDown / Home / End keys and the mouse
wheel work as for any scroller. Long lines scroll sideways, or wrap softly
(``wrap=True``, never both: a wrapping view has no horizontal range).

Keys (view focused)::

    arrows, PgUp, PgDn, Home, End   scroll (the Scroller's keys)
    Shift+arrows, Shift+Home/End    select with the keyboard
    Ctrl+A                          select everything
    Ctrl+C or Ctrl+Insert           copy the selection to the clipboard
    Esc                             clear the selection
    Ctrl+F                          open the find dialog (a modal prompt)
    F3 / Shift+F3                   next / previous match (they wrap round)

The mouse selects by dragging and scrolls with the wheel. Search is
case-insensitive; every match in view is marked, the current one differently.

Fillers for the content, none of which interprets markup in the data itself:

* ``set_spans(lines)``  your own spans;
* ``set_text(text)``    plain text;
* ``set_markdown(text)`` a small markdown subset for chat output: ``#``
  headings, ``**bold**``, ```inline code```, fenced code blocks, ``-`` / ``*``
  / ``1.`` lists (nested by indent) and ``>`` quotes. Unmatched markers stay as
  typed. Anything else is shown as it is;
* ``set_log(text)``     colours each line by its level (ERROR / WARN / INFO /
  DEBUG and a few synonyms); an indented line belongs to the line above it.

Text from outside is data, never markup: spans are drawn character by
character without icon expansion (so ``{ok}`` shows as ``{ok}``), and the
placeholder code points that stand for icons are replaced by U+FFFD on the way
in. Tabs become four spaces and carriage returns disappear.

Search is case-insensitive by comparing lower-cased text; for the rare line where
``lower()`` changes the length (some non-ASCII letters) the comparison falls back
to case-sensitive for that line, so match positions stay valid.

Copying: the copied text never carries control characters (C0 except tab and
newline, ESC, DEL, C1, lone surrogates), because the clipboard goes to the
terminal as an OSC 52 sequence. A selection above ``MAX_COPY_BYTES`` (100 KiB of
UTF-8) is not copied: ``copy_selection`` returns False and ``status`` says
"selection too large to copy" for the caller to show (it is cleared by the next
successful copy).

Subclasses that handle a key must not pass it on to ``super()`` (the Scroller
would scroll as well): ``handle_event`` here follows that rule, handled keys
stop at ``_handle_key`` and only the rest reaches the Scroller.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, replace

from ..events import Event, EventKind, Mod
from ..geometry import Rect
from ..icons import SENTINEL_BASE
from ..screen import DrawContext
from ..text import char_width, str_width
from ..theme import Style
from ..views import Option
from .msgbox import input_box
from .scrollbar import ScrollBar
from .scroller import Scroller

PAGE_NAMES = {"PageUp": -1, "PgUp": -1, "PageDown": 1, "PgDn": 1}
WHEEL_LINES = 3
MAX_COPY_BYTES = 100 * 1024
TOO_LARGE = "selection too large to copy"
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


# ---------------------------------------------------------------------------
# Content model
# ---------------------------------------------------------------------------

def clean(text: str) -> str:
    """Make outside text safe: tabs to spaces, no CR/LF, no icon placeholders."""
    if not text.isascii():
        text = "".join("\ufffd" if ord(c) >= SENTINEL_BASE and ord(c) <= 0xFFFFD else c
                       for c in text)
    if "\t" in text:
        text = text.replace("\t", "    ")
    if "\r" in text or "\n" in text:
        text = text.replace("\r", "").replace("\n", " ")
    return text


@dataclass(frozen=True)
class Span:
    """A run of text in one style. ``role`` is a theme role; the flags change
    the role's style (``reverse`` swaps its colours). ``copy=False`` keeps the
    text out of a copied selection (line numbers, padding)."""

    text: str
    role: str = "rich"
    bold: bool = False
    underline: bool = False
    reverse: bool = False
    copy: bool = True


class Line:
    """One logical line: its spans, the joined text and its column width.
    ``fill`` is a role that colours the rest of the row (full-width bars)."""

    __slots__ = ("spans", "text", "width", "fill")

    def __init__(self, spans, fill: str | None = None):
        fixed = []
        for s in spans:
            c = clean(s.text)
            if c != s.text:
                s = replace(s, text=c)
            if s.text:
                fixed.append(s)
        self.spans = fixed
        self.text = "".join(s.text for s in fixed)
        self.width = str_width(self.text)
        self.fill = fill


def plain_lines(text: str) -> list[Line]:
    """``text`` split into unstyled :class:`Line` objects (any line ending)."""
    return [Line([Span(t)]) for t in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


# -- markdown subset ---------------------------------------------------------

_QUOTE = re.compile(r"^>\s?(.*)$")
BULLET = "•"
QUOTE_BAR = "│"

# The markers below are found with ``str.find`` and plain loops, not with
# regexes: lines come from models and users, and a pattern such as ``\*\*(.+?)\*\*``
# or ``\s+(.*?)\s*#*\s*$`` backtracks quadratically on hostile text (ReDoS).
# Every helper here reads each character a bounded number of times.


def _heading(raw: str) -> tuple[int, str] | None:
    """``(level, text)`` for ``# text`` .. ``###### text`` (closing ``#`` marks
    and surrounding blanks dropped), else None."""
    level = 0
    while level < len(raw) and raw[level] == "#":
        level += 1
    if not 1 <= level <= 6 or level == len(raw) or not raw[level].isspace():
        return None
    return level, raw[level:].strip().rstrip("#").rstrip()


def _list_item(raw: str) -> tuple[str, str, str] | None:
    """``(indent, marker, text)`` for ``- x``, ``* x``, ``+ x``, ``1. x`` or
    ``1) x`` (any indent), else None."""
    body = raw.lstrip()
    indent = raw[:len(raw) - len(body)]
    n = 0
    if body[:1] in ("-", "*", "+"):
        n = 1
    else:
        while n < len(body) and body[n].isdecimal():
            n += 1
        if n == 0 or body[n:n + 1] not in (".", ")"):
            return None
        n += 1
    if n >= len(body) or not body[n].isspace():
        return None
    return indent, body[:n], body[n:].lstrip()


def inline_spans(text: str, role: str = "rich") -> list[Span]:
    """``**bold**`` and ```code``` inside one line; unmatched markers stay.

    One left-to-right pass. A closing marker is looked for with ``find``; once a
    search finds none, no later opening can match either, so that kind is not
    searched again (this keeps the whole pass linear)."""
    out: list[Span] = []
    pos = i = 0
    code_ok = bold_ok = True
    while i < len(text):
        c = text[i]
        if c == "`" and code_ok:
            end = text.find("`", i + 1)
            if end == -1:
                code_ok = False
            elif end > i + 1:
                if i > pos:
                    out.append(Span(text[pos:i], role))
                out.append(Span(text[i + 1:end], "rich.code"))
                pos = i = end + 1
                continue
        elif c == "*" and bold_ok and text.startswith("**", i):
            end = text.find("**", i + 3)
            if end == -1:
                bold_ok = False
            else:
                if i > pos:
                    out.append(Span(text[pos:i], role))
                out.append(Span(text[i + 2:end], role, bold=True))
                pos = i = end + 2
                continue
        i += 1
    if pos < len(text):
        out.append(Span(text[pos:], role))
    return out


def markdown_lines(text: str) -> list[Line]:
    """Render the markdown subset (see the module docstring) to lines."""
    lines: list[Line] = []
    fenced = False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            lines.append(Line([Span(raw, "rich.code")]))
            continue
        head = _heading(raw)
        if head:
            lines.append(Line([Span(head[1], "rich.heading", bold=True,
                                    underline=head[0] == 1)]))
            continue
        m = _QUOTE.match(raw)
        if m:
            lines.append(Line([Span(QUOTE_BAR + " ", "rich.quote")]
                              + inline_spans(m.group(1), "rich.quote")))
            continue
        item = _list_item(raw)
        if item:
            indent, marker, rest = item
            mark = BULLET if marker in ("-", "*", "+") else marker
            lines.append(Line([Span(indent), Span(mark + " ", "rich.bullet")]
                              + inline_spans(rest)))
            continue
        lines.append(Line(inline_spans(raw)))
    return lines


# -- log mode ---------------------------------------------------------------

_LEVEL = re.compile(r"\b(FATAL|CRITICAL|SEVERE|ERROR|WARNING|WARN|INFO|DEBUG|TRACE)\b")
_LEVEL_ROLE = {
    "FATAL": "error", "CRITICAL": "error", "SEVERE": "error", "ERROR": "error",
    "WARNING": "warn", "WARN": "warn", "INFO": "info", "DEBUG": "debug", "TRACE": "debug",
}


def log_lines(text: str) -> list[Line]:
    """One line per log line, coloured by the first level word in it; an
    indented line without a level (a stack frame) takes the line above's."""
    lines: list[Line] = []
    last = "rich"
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = _LEVEL.search(raw)
        if m:
            last = "rich.log." + _LEVEL_ROLE[m.group(1)]
            lines.append(Line([Span(raw[:m.start()], last), Span(m.group(1), last, bold=True),
                               Span(raw[m.end():], last)]))
            continue
        if not (raw[:1] in (" ", "\t") and last != "rich"):
            last = "rich"
        lines.append(Line([Span(raw, last)]))
    return lines


# ---------------------------------------------------------------------------
# The view
# ---------------------------------------------------------------------------

Pos = tuple[int, int]  # (line index, character index)


class RichView(Scroller):
    """A read-only, scrollable view of styled lines with search, selection and copy; optional
    wrapping."""

    def __init__(self, bounds: Rect, h_bar: ScrollBar | None = None,
                 v_bar: ScrollBar | None = None, wrap: bool = False):
        super().__init__(bounds, h_bar, v_bar)
        self.options |= Option.FIRST_CLICK
        self._wrap = bool(wrap)
        self._lines: list[Line] = []
        self._rows: list[tuple[int, int, int]] = []  # (line, first char, end char)
        self._row_starts: list[Pos] = []
        self.query = ""
        self.match: tuple[int, int, int] | None = None  # (line, start, end)
        self._anchor: Pos | None = None
        self._caret: Pos | None = None
        self._want = 0
        self._dragging = False
        self.status = ""  # short hint for the caller to show (e.g. a failed copy)
        self._layout()

    # -- content -----------------------------------------------------------

    @property
    def lines(self) -> list[Line]:
        """The parsed document lines."""
        return self._lines

    @property
    def wrap(self) -> bool:
        """Whether long lines are wrapped; assigning re-lays out the view."""
        return self._wrap

    @wrap.setter
    def wrap(self, value: bool) -> None:
        if bool(value) != self._wrap:
            self._wrap = bool(value)
            self._layout()
            self.scroll_to(0, self.delta.y)

    def set_spans(self, lines) -> None:
        """Show ``lines``: a list of lists of :class:`Span`."""
        self._set_lines([Line(spans) for spans in lines])

    def set_text(self, text: str) -> None:
        """Show ``text`` as plain text."""
        self._set_lines(plain_lines(text))

    def set_markdown(self, text: str) -> None:
        """Show ``text`` rendered as Markdown."""
        self._set_lines(markdown_lines(text))

    def set_log(self, text: str) -> None:
        """Show ``text`` as a log, with level highlighting."""
        self._set_lines(log_lines(text))

    def _set_lines(self, lines: list[Line], keep_position: bool = False) -> None:
        self._lines = lines
        self.match = None
        self._anchor = self._caret = None
        self._layout()
        if not keep_position:
            self.scroll_to(0, 0)

    # -- layout ------------------------------------------------------------

    def _on_resize(self) -> None:
        """Hook: the bounds changed (subclasses that lay out by width)."""

    def change_bounds(self, new_bounds: Rect) -> None:
        """Move/resize the view and lay out the lines again for the new width."""
        super().change_bounds(new_bounds)
        self._on_resize()
        self._layout()

    def _layout(self) -> None:
        width = max(1, self.bounds.width)
        rows: list[tuple[int, int, int]] = []
        widest = 0
        if self._wrap:
            for li, line in enumerate(self._lines):
                for c0, c1 in _wrap_ranges(line.text, width):
                    rows.append((li, c0, c1))
        else:
            for li, line in enumerate(self._lines):
                rows.append((li, 0, len(line.text)))
                widest = max(widest, line.width)
        self._rows = rows
        self._row_starts = [(r[0], r[1]) for r in rows]
        self.set_limit(0 if self._wrap else widest, len(rows))

    def row_count(self) -> int:
        """The number of display rows after wrapping."""
        return len(self._rows)

    def _row_of(self, li: int, ci: int) -> int:
        if not self._wrap:
            return min(li, max(0, len(self._rows) - 1))
        return max(0, bisect_right(self._row_starts, (li, ci)) - 1)

    # -- drawing -----------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        w, h = self.bounds.width, self.bounds.height
        base = self.get_style("rich")
        ctx.fill(Rect(0, 0, w, h), " ", base)
        cache: dict = {}
        sel = self.selection
        query = self.query.lower()
        for y in range(h):
            ri = self.delta.y + y
            if ri >= len(self._rows):
                break
            self._draw_row(ctx, y, self._rows[ri], cache, sel, query)

    def _style(self, cache: dict, span: Span, state: int) -> Style:
        key = (span.role, span.bold, span.underline, span.reverse, state)
        st = cache.get(key)
        if st is None:
            if state == 1:
                st = self.get_style("rich.selected")
            elif state == 2:
                st = self.get_style("rich.match")
            elif state == 3:
                st = self.get_style("rich.match.current")
            else:
                st = self.get_style(span.role)
                if span.reverse:
                    st = Style(st.bg, st.fg, st.bold, st.underline)
                if span.bold or span.underline:
                    st = Style(st.fg, st.bg, st.bold or span.bold, st.underline or span.underline)
            cache[key] = st
        return st

    def _draw_row(self, ctx: DrawContext, y: int, row, cache: dict, sel, query: str) -> None:
        li, c0, c1 = row
        line = self._lines[li]
        w = self.bounds.width
        if line.fill:
            ctx.fill(Rect(0, y, w, y + 1), " ",
                     self._style(cache, Span("", line.fill), 0))
        marks: dict[int, int] = {}
        if query:
            for s, e in _find_all(line.text, query):
                state = 3 if self.match == (li, s, e) else 2
                for k in range(max(s, c0), min(e, c1)):
                    marks[k] = state
        dx = self.delta.x
        col = 0
        ci = 0
        for span in line.spans:
            text = span.text
            n = len(text)
            if ci + n <= c0:
                ci += n
                continue
            for k in range(max(0, c0 - ci), min(n, c1 - ci)):
                idx = ci + k
                ch = text[k]
                cw = char_width(ch)
                if cw == 0:
                    continue
                x = col - dx
                col += cw
                if x >= w:
                    return
                if x + cw <= 0:
                    continue
                state = marks.get(idx, 0)
                if sel is not None and sel[0] <= (li, idx) < sel[1]:
                    state = 1
                st = self._style(cache, span, state)
                if x < 0 or x + cw > w:
                    ctx.put(max(x, 0), y, " ", st)  # half a wide glyph: a blank
                else:
                    ctx.put(x, y, ch, st)
            ci += n
            if ci >= c1:
                break

    # -- positions, selection ------------------------------------------------

    @property
    def selection(self) -> tuple[Pos, Pos] | None:
        """The selection as ordered (start, end) positions, or None if empty."""
        a, c = self._anchor, self._caret
        if a is None or c is None or a == c:
            return None
        return (a, c) if a < c else (c, a)

    def selected_text(self) -> str:
        """The selected text, or "" if nothing is selected."""
        sel = self.selection
        if sel is None:
            return ""
        (l0, c0), (l1, c1) = sel
        out = []
        for li in range(l0, l1 + 1):
            line = self._lines[li]
            a = c0 if li == l0 else 0
            b = c1 if li == l1 else len(line.text)
            out.append(_copy_slice(line, a, b))
        return _UNSAFE.sub("", "\n".join(out))

    def copy_selection(self) -> bool:
        """Put the selected text on the clipboard. False when nothing is
        selected or the text is above MAX_COPY_BYTES (``status`` then says so)."""
        text = self.selected_text()
        prog = self.program()
        if not text or prog is None:
            return False
        if len(text.encode("utf-8", "replace")) > MAX_COPY_BYTES:
            self.status = TOO_LARGE
            return False
        self.status = ""
        prog.set_clipboard(text)
        return True

    def select_all(self) -> None:
        """Select the whole document."""
        if self._lines:
            last = len(self._lines) - 1
            self._anchor = (0, 0)
            self._caret = (last, len(self._lines[last].text))
            self.draw_view()

    def clear_selection(self) -> None:
        """Drop the selection."""
        self._anchor = self._caret = None
        self.draw_view()

    def _top_pos(self) -> Pos:
        if not self._rows:
            return (0, 0)
        li, c0, _ = self._rows[min(self.delta.y, len(self._rows) - 1)]
        return (li, c0)

    def _pos_at(self, mx: int, my: int) -> Pos:
        """The text position under an absolute screen cell."""
        if not self._rows:
            return (0, 0)
        o = self.abs_origin()
        ri = self.delta.y + my - o.y
        if ri < 0:
            return (self._rows[0][0], self._rows[0][1])
        if ri >= len(self._rows):
            li = self._rows[-1][0]
            return (li, len(self._lines[li].text))
        li, c0, c1 = self._rows[ri]
        x = max(0, mx - o.x + self.delta.x)
        text = self._lines[li].text
        col = 0
        i = c0
        while i < c1:
            cw = char_width(text[i])
            if col + cw > x:
                break
            col += cw
            i += 1
        return (li, i)

    def _extend_to(self, pos: Pos) -> None:
        if self._anchor is None:
            self._anchor = self._caret if self._caret is not None else self._top_pos()
        self._caret = pos
        self._reveal(pos[0], pos[1], pos[1])
        self.draw_view()

    def _key_extend(self, key: str) -> bool:
        cur = self._caret if self._caret is not None else self._top_pos()
        li, ci = cur
        last = len(self._lines) - 1
        if last < 0:
            return True
        text = self._lines[li].text
        want = self._want
        if key == "Left":
            pos = (li, ci - 1) if ci > 0 else ((li - 1, len(self._lines[li - 1].text))
                                                if li > 0 else (li, 0))
            want = pos[1]
        elif key == "Right":
            pos = (li, ci + 1) if ci < len(text) else ((li + 1, 0) if li < last else (li, ci))
            want = pos[1]
        elif key in ("Up", "Down") or key in PAGE_NAMES:
            step = PAGE_NAMES.get(key, -1 if key == "Up" else 1)
            if key in PAGE_NAMES:
                step *= max(1, self.bounds.height - 1)
            nl = max(0, min(last, li + step))
            pos = (nl, min(want, len(self._lines[nl].text)))
        elif key == "Home":
            pos, want = (li, 0), 0
        elif key == "End":
            pos, want = (li, len(text)), len(text)
        else:
            return False
        self._want = want
        self._extend_to(pos)
        return True

    # -- search -------------------------------------------------------------

    def search(self, query: str) -> bool:
        """Find ``query`` from the top of the view; True when it was found."""
        self.query = query
        self.match = None
        if not query:
            self.draw_view()
            return False
        return self._go(self._scan(True, *self._top_pos()))

    def find_next(self) -> bool:
        """Go to the next match of the current query; return False if none."""
        if not self.query:
            return False
        pos = (self.match[0], self.match[2]) if self.match else self._top_pos()
        return self._go(self._scan(True, *pos))

    def find_prev(self) -> bool:
        """Go to the previous match of the current query; return False if none."""
        if not self.query:
            return False
        pos = (self.match[0], self.match[1]) if self.match else self._top_pos()
        return self._go(self._scan(False, *pos))

    def find_dialog(self) -> None:
        """Ask for the text to find (a modal prompt) and search for it."""
        prog = self.program()
        if prog is None:
            return
        text = input_box(prog, "Find", "~F~ind:", default=self.query)
        if text:
            self.search(text)

    def _go(self, found: tuple[int, int, int] | None) -> bool:
        self.match = found
        if found is not None:
            self._reveal(*found)
        self.draw_view()
        return found is not None

    def _scan(self, forward: bool, li: int, ci: int) -> tuple[int, int, int] | None:
        q = self.query.lower()
        n = len(self._lines)
        if not q or not n:
            return None
        li = min(li, n - 1)
        for step in range(n + 1):
            i = (li + step) % n if forward else (li - step) % n
            text = self._lines[i].text
            low = text.lower()
            if len(low) != len(text):
                low, qq = text, self.query
            else:
                qq = q
            if forward:
                at = low.find(qq, ci if step == 0 else 0)
            else:
                at = low.rfind(qq, 0, ci) if step == 0 else low.rfind(qq)
            if at >= 0:
                return (i, at, at + len(qq))
        return None

    def _reveal(self, li: int, c0: int, c1: int) -> None:
        """Scroll just enough to show text ``[c0, c1)`` of line ``li``."""
        if not self._rows:
            return
        w, h = self.bounds.width, self.bounds.height
        row = self._row_of(li, c0)
        y = self.delta.y
        if row < y or row >= y + h:
            y = max(0, row - h // 2)
        x = self.delta.x
        if not self._wrap:
            text = self._lines[li].text
            left, right = str_width(text[:c0]), str_width(text[:c1])
            if left < x or right > x + w:
                x = max(0, left - w // 4)
        if (x, y) != (self.delta.x, self.delta.y):
            self.scroll_to(x, y)

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            if self._handle_key(ev):
                ev.clear()
                return  # handled here: the Scroller must not scroll as well
            super().handle_event(ev)
        elif ev.kind in (EventKind.MOUSE_DOWN, EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO,
                         EventKind.MOUSE_UP, EventKind.MOUSE_WHEEL):
            self._handle_mouse(ev)

    def _handle_key(self, ev: Event) -> bool:
        key, mods = ev.key, ev.mods
        if mods == Mod.CTRL:
            if key == "F":
                self.find_dialog()
            elif key in ("C", "Insert"):
                self.copy_selection()
            elif key == "A":
                self.select_all()
            else:
                return False
            return True
        if mods == Mod.NONE:
            if key == "F3":
                self.find_next()
                return True
            if key == "Esc" and self.selection is not None:
                self.clear_selection()
                return True
            return False
        if mods == Mod.SHIFT:
            if key == "F3":
                self.find_prev()
                return True
            return self._key_extend(key)
        return False

    def _handle_mouse(self, ev: Event) -> None:
        if ev.kind == EventKind.MOUSE_WHEEL:
            if self.abs_bounds().contains(ev.mouse) and ev.wheel:
                step = -WHEEL_LINES if ev.wheel > 0 else WHEEL_LINES
                self.scroll_to(self.delta.x, self.delta.y + step)
                ev.clear()
            return
        if ev.kind == EventKind.MOUSE_DOWN:
            if self.abs_bounds().contains(ev.mouse):
                pos = self._pos_at(ev.mouse.x, ev.mouse.y)
                self._anchor = self._caret = pos
                self._want = pos[1]
                self._dragging = True
                self.draw_view()
                ev.clear()
            return
        if not self._dragging:
            return
        if ev.kind in (EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO):
            o = self.abs_origin()
            if ev.mouse.y < o.y:
                self.scroll_to(self.delta.x, self.delta.y - 1)
            elif ev.mouse.y >= o.y + self.bounds.height:
                self.scroll_to(self.delta.x, self.delta.y + 1)
            self._caret = self._pos_at(ev.mouse.x, ev.mouse.y)
            self.draw_view()
        else:  # MOUSE_UP
            self._dragging = False
        ev.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wrap_ranges(text: str, width: int) -> list[tuple[int, int]]:
    """Split ``text`` into ``(start, end)`` pieces of at most ``width`` columns,
    breaking after a space when there is one, else in the middle of a word."""
    n = len(text)
    if n == 0:
        return [(0, 0)]
    out: list[tuple[int, int]] = []
    c0 = 0
    while c0 < n:
        col = 0
        i = c0
        last_space = -1
        while i < n:
            cw = char_width(text[i])
            if col + cw > width and i > c0:
                break
            col += cw
            if text[i] == " ":
                last_space = i
            i += 1
        if i < n:
            if text[i] == " ":
                end = i + 1
            elif last_space >= c0:
                end = last_space + 1
            else:
                end = i
        else:
            end = n
        out.append((c0, end))
        c0 = end
    return out


def _find_all(text: str, query_lower: str) -> list[tuple[int, int]]:
    low = text.lower()
    q = query_lower
    if len(low) != len(text):
        low = text
    out = []
    at = low.find(q)
    while at >= 0 and q:
        out.append((at, at + len(q)))
        at = low.find(q, at + len(q))
    return out


def _copy_slice(line: Line, a: int, b: int) -> str:
    """Characters ``[a, b)`` of the line, leaving out spans marked copy=False."""
    parts = []
    off = 0
    for span in line.spans:
        n = len(span.text)
        lo, hi = max(a - off, 0), min(b - off, n)
        if span.copy and lo < hi:
            parts.append(span.text[lo:hi])
        off += n
    return "".join(parts)


__all__ = ["RichView", "Span", "Line", "markdown_lines", "log_lines", "plain_lines", "clean",
           "inline_spans"]
