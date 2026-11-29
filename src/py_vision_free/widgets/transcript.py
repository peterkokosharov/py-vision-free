# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5, claude-sonnet-5-5
"""TranscriptView: a scrolling list of entries, as a chat window shows them.

An entry has a ``kind`` (``"user"``, ``"assistant"``, ``"tool"``, ``"notice"``
or any other word), a one-line ``header`` and a ``text`` body. On screen an
entry is a header row (when it has a header or can collapse), its body rows
indented by two columns and wrapped softly by display width, and one blank row
before the next entry::

    You
      list the files
    ▸ run ls (3 lines)          a collapsed tool entry
    Assistant
      Here they are ...

The body is turned into styled lines by a renderer per kind (``fn(text) ->
list[Line]``, RichView's ``Line``); the default shows plain text. Entries can be
appended, changed and extended while text streams in (``append_text``).

Lazy layout: wrapping costs a pass over every character, so only entries in
view are wrapped exactly (per width, cached). The others count with an estimate
(the width of each line divided by the body width) that becomes exact when the
entry scrolls into view. The scroll position is kept as (entry, row inside the
entry), so a corrected estimate or a re-wrap after a width change does not move
what the reader is looking at. All of this happens in ``_settle``, once per
frame, before drawing or handling an event.

Follow tail: while the view is at the bottom, new content keeps the bottom in
view. Scrolling up stops it; End, ``scroll_to_end`` or scrolling back down to
the bottom starts it again. Content that arrives while not following draws a
``↓ new`` mark in the last row; a click on it goes to the end.

Keys (view focused)::

    PgUp, PgDn, Home, End    page / top / bottom
    Up, Down                 previous / next entry (a tall entry scrolls a row first)
    Enter, Space             collapse or expand the current entry
    Ctrl+C, Ctrl+Insert      copy the current entry's body
    F3, Shift+F3             next / previous match of ``query``

Mouse: the wheel scrolls three rows, a click makes the entry under it current,
a click on the marker of a collapsible entry toggles it.

Text from outside is data, never markup: CR LF becomes LF, a lone CR is
dropped, a tab becomes four spaces, and control characters (C0, DEL, C1, lone
surrogates), the BiDi controls and U+2028 / U+2029 become ``SAFE_PLACEHOLDER`` before anything
is stored, so neither the screen nor the clipboard ever sees them.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from typing import Any

from ..events import Event, EventKind, Mod
from ..geometry import Rect
from ..screen import DrawContext
from ..text import SAFE_PLACEHOLDER, char_width, cut_to_width, str_width
from ..theme import Style
from ..views import Option, State
from .richview import MAX_COPY_BYTES, Line, Span, plain_lines
from .richview import _find_all as find_all
from .richview import _wrap_ranges as wrap_ranges
from .scrollbar import ScrollBar
from .scroller import Scroller

Renderer = Callable[[str], list[Line]]

INDENT = 2  # body columns left of the text
WHEEL_ROWS = 3
MARK_CLOSED = "▸"
MARK_OPEN = "▾"
NEW_MARK = "↓ new"
_COLLAPSED_BY_DEFAULT = ("tool",)
# Controls except LF (tabs are expanded before), DEL, C1, lone surrogates and
# the BiDi controls (the same set the help format refuses), plus the Unicode
# line and paragraph separators, which some terminals treat as a line break.
_UNSAFE = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff"
                     "\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def sanitise(text: str, single_line: bool = False) -> str:
    """Outside text made safe to store: see the module docstring."""
    text = text.replace("\r\n", "\n").replace("\r", "").replace("\t", "    ")
    if single_line:
        text = text.replace("\n", " ")
    return _UNSAFE.sub(SAFE_PLACEHOLDER, text)


class Entry:
    """One transcript entry. Read its fields; change it through the view.

    The private fields cache the rendered body (``_lines``), the exact wrap
    (``_rows`` of ``(line, first char, end char)`` for ``_wrap_w``; lines from
    ``_wrap_from`` on are stale), the height estimate for ``_est_w`` and,
    with an incremental renderer, its stream (``_stream``).
    """

    __slots__ = ("id", "kind", "header", "text", "collapsible", "collapsed",
                 "_lines", "_rows", "_wrap_w", "_wrap_from", "_est", "_est_w", "_stream")

    def __init__(self, eid: int, kind: str, header: str, text: str,
                 collapsible: bool, collapsed: bool):
        self.id = eid
        self.kind = kind
        self.header = header
        self.text = text
        self.collapsible = collapsible
        self.collapsed = collapsed
        self._lines: list[Line] | None = None
        self._rows: list[tuple[int, int, int]] = []
        self._wrap_w = -1
        self._wrap_from = 0
        self._est = 0
        self._est_w = -1
        self._stream: Any = None  # incremental renderer state (see _lines_of)

    @property
    def has_header_row(self) -> bool:
        """True if the entry shows a header row (it has a header or is collapsible)."""
        return bool(self.header) or self.collapsible

    def _body_changed(self, from_line: int = 0) -> None:
        """The rendered lines from ``from_line`` on are new: re-wrap them."""
        self._wrap_from = min(self._wrap_from, from_line)
        self._est_w = -1


class TranscriptView(Scroller):
    """A scrolling chat transcript of entries (user, assistant, tool, notice) with streaming text
    and collapsible entries."""

    def __init__(self, bounds: Rect, v_bar: ScrollBar | None = None,
                 renderers: dict[str, Renderer] | None = None):
        super().__init__(bounds, None, v_bar)
        self.options |= Option.FIRST_CLICK
        self._entries: list[Entry] = []
        self._pos: dict[int, int] = {}  # entry id -> index in _entries
        self._next_id = 1
        self._renderers: dict[str, Renderer] = dict(renderers or {})
        self._heights: list[int] = []  # rows of each entry, separator included
        self._tops: list[int] = []  # first row of each entry
        self._stale_from = 0  # heights from this index on must be recomputed
        self._anchor = (0, 0)  # (entry index, row inside it) at the top of the view
        self._pending = True  # something changed: _settle before the next use
        self._settling = False
        self.follow = True
        self.has_new_below = False
        self.current_id: int | None = None
        self.query = ""
        self._match: tuple[int, int, int, int] | None = None  # (index, part, start, end)
        self.status = ""  # short hint for the caller (a failed copy)

    # -- entries ------------------------------------------------------------

    def append_entry(self, kind: str, text: str = "", header: str = "",
                     collapsible: bool | None = None, collapsed: bool | None = None) -> int:
        """Add an entry at the end and return its id. Tool entries collapse by
        default; ``collapsed`` implies ``collapsible``."""
        if collapsible is None:
            collapsible = kind in _COLLAPSED_BY_DEFAULT or bool(collapsed)
        if collapsed is None:
            collapsed = collapsible and kind in _COLLAPSED_BY_DEFAULT
        entry = Entry(self._next_id, kind, sanitise(header, single_line=True),
                      sanitise(text), collapsible or collapsed, collapsed)
        self._next_id += 1
        self._pos[entry.id] = len(self._entries)
        self._entries.append(entry)
        self._heights.append(0)
        self._tops.append(0)
        if self.follow:
            self.current_id = entry.id
        self._changed(len(self._entries) - 1, grew=True)
        return entry.id

    def update_entry(self, eid: int, header: str | None = None, text: str | None = None,
                     collapsed: bool | None = None) -> None:
        """Replace the header, the body or the collapsed state of an entry."""
        entry, i = self._get(eid)
        if header is not None:
            entry.header = sanitise(header, single_line=True)
        if text is not None:
            entry.text = sanitise(text)
            entry._lines = None
            entry._stream = None
            entry._body_changed()
        if collapsed is not None and entry.collapsible:
            entry.collapsed = collapsed
        self._changed(i, grew=text is not None)

    def append_text(self, eid: int, text: str) -> None:
        """Add streamed text to the end of an entry's body. With the plain
        renderer only the last line is rendered again; an incremental renderer
        (one with ``stream``) is fed the chunk and re-renders its open block."""
        entry, i = self._get(eid)
        clean = sanitise(text)
        if not clean:
            return
        old_len = len(entry.text)
        entry.text += clean
        lines = entry._lines
        renderer = self._renderers.get(entry.kind)
        if lines is not None and renderer is None:
            start = entry.text.rfind("\n", 0, old_len) + 1  # the old last line
            last = len(lines) - 1
            lines[last:] = plain_lines(entry.text[start:])
            entry._body_changed(last)
        elif lines is not None and entry._stream is not None:
            first = entry._stream.feed(clean)  # incremental: only the open block again
            entry._lines = entry._stream.lines or [Line([])]
            entry._body_changed(first)
        else:
            entry._lines = None
            entry._stream = None
            entry._body_changed()
        self._changed(i, grew=True)

    def entry(self, eid: int) -> Entry:
        """The entry with id ``eid``."""
        return self._get(eid)[0]

    def entry_ids(self) -> list[int]:
        """The ids of all entries, in order."""
        return [e.id for e in self._entries]

    def clear(self) -> None:
        """Remove every entry (ids keep counting up)."""
        self._entries.clear()
        self._pos.clear()
        self._heights.clear()
        self._tops.clear()
        self._anchor = (0, 0)
        self.current_id = None
        self._match = None
        self.follow = True
        self.has_new_below = False
        self._changed(0)

    def toggle(self, eid: int) -> None:
        """Collapse an expanded entry or expand a collapsed one (if it can)."""
        entry = self.entry(eid)
        if entry.collapsible:
            self.update_entry(eid, collapsed=not entry.collapsed)

    def set_renderer(self, kind: str, renderer: Renderer | None) -> None:
        """Render bodies of ``kind`` with ``renderer`` (None: plain text).

        A renderer with a ``stream(width)`` method (``MarkdownRenderer``) is used
        incrementally: each entry keeps a stream of the body width, fed with
        what ``append_text`` adds; its ``lines`` are the body and ``feed``
        returns the first line that changed. A stream whose ``width_dependent``
        is set is built again when the width changes; others take the new
        ``width`` and go on."""
        if renderer is None:
            self._renderers.pop(kind, None)
        else:
            self._renderers[kind] = renderer
        for i, entry in enumerate(self._entries):
            if entry.kind == kind:
                entry._lines = None
                entry._stream = None
                entry._body_changed()
                self._changed(i)

    def _get(self, eid: int) -> tuple[Entry, int]:
        i = self._pos[eid]  # KeyError for an unknown id
        return self._entries[i], i

    def _changed(self, index: int, grew: bool = False) -> None:
        self._stale_from = min(self._stale_from, index)
        self._pending = True
        if grew and not self.follow:
            self.has_new_below = True
        self.draw_view()

    # -- sizes ------------------------------------------------------------------

    def _body_width(self) -> int:
        return max(1, self.bounds.width - INDENT)

    def _lines_of(self, entry: Entry) -> list[Line]:
        renderer = self._renderers.get(entry.kind, plain_lines)
        make = getattr(renderer, "stream", None)
        if make is not None:
            bw = self._body_width()
            stream = entry._stream
            if stream is not None and stream.width != bw:
                if stream.width_dependent:
                    entry._lines = None  # laid out for the old width: again
                else:
                    stream.width = bw
            if entry._lines is None or stream is None:
                stream = make(bw)
                stream.feed(entry.text)
                entry._stream = stream
                entry._lines = stream.lines or [Line([])]
                entry._wrap_from = 0
                entry._est_w = -1
        elif entry._lines is None:
            entry._lines = renderer(entry.text) or [Line([])]
        return entry._lines

    def _height(self, entry: Entry) -> int:
        rows = 1 if entry.has_header_row else 0
        if not entry.collapsed:
            bw = self._body_width()
            lines = self._lines_of(entry)
            if entry._wrap_w == bw:
                # Exact rows for the wrapped lines, an estimate for the stale tail
                # (a streaming entry costs its new lines, not its whole body).
                done = min(entry._wrap_from, len(lines))
                rows += bisect_left(entry._rows, (done,))
                rows += sum(max(1, -(-line.width // bw)) for line in lines[done:])
            else:
                rows += self._estimate(entry, bw)
        return rows + 1

    def _estimate(self, entry: Entry, bw: int) -> int:
        if entry._est_w != bw:
            entry._est = sum(max(1, -(-line.width // bw)) for line in self._lines_of(entry))
            entry._est_w = bw
        return entry._est

    def _wrap(self, entry: Entry) -> None:
        """Make the wrap of ``entry`` exact for the current width."""
        bw = self._body_width()
        lines = self._lines_of(entry)
        if entry._wrap_w != bw:
            entry._wrap_w, entry._wrap_from, entry._rows = bw, 0, []
        start = entry._wrap_from
        if start >= len(lines):
            return
        rows = entry._rows
        del rows[bisect_left(rows, (start,)):]  # keep the rows of the lines before ``start``
        for li in range(start, len(lines)):
            rows.extend((li, c0, c1) for c0, c1 in wrap_ranges(lines[li].text, bw))
        entry._wrap_from = len(lines)

    def _refresh_tops(self) -> None:
        n = len(self._entries)
        i = min(self._stale_from, n)
        top = self._tops[i - 1] + self._heights[i - 1] if i > 0 else 0
        for k in range(i, n):
            self._tops[k] = top
            self._heights[k] = self._height(self._entries[k])
            top += self._heights[k]
        self._stale_from = n

    def _total(self) -> int:
        if not self._entries:
            return 0
        return self._tops[-1] + self._heights[-1] - 1  # no blank row after the last

    def _index_at(self, row: int) -> int:
        return max(0, bisect_right(self._tops, row) - 1)

    def row_count(self) -> int:
        """The total number of display rows of all entries."""
        self._settle()
        return self._total()

    # -- settling: exact layout of what is in view, then the scroll position --

    def _max_top(self) -> int:
        return max(0, self._total() - self.bounds.height)

    def _wanted_top(self) -> int:
        if self.follow or not self._entries:
            return self._max_top()
        i, off = self._anchor
        i = min(i, len(self._entries) - 1)
        return max(0, min(self._tops[i] + off, self._max_top()))

    def _wrap_rows(self, first: int, last: int) -> bool:
        """Wrap every entry that shows in rows ``first..last-1``; True when an
        estimate was wrong (heights and tops must be refreshed)."""
        wrong = False
        i = self._index_at(first)
        while i < len(self._entries) and self._tops[i] < last:
            entry = self._entries[i]
            if not entry.collapsed:
                self._wrap(entry)
                if self._height(entry) != self._heights[i]:
                    self._stale_from = min(self._stale_from, i)
                    wrong = True
            i += 1
        return wrong

    def _settle(self) -> None:
        """Bring layout and scroll position up to date (cheap when nothing changed)."""
        if not self._pending or self._settling:
            return
        self._settling = True
        try:
            h = self.bounds.height
            for _ in range(8):  # each pass makes estimates exact; two are typical
                self._refresh_tops()
                top = self._wanted_top()
                if not self._wrap_rows(top, top + h):
                    break
            self._refresh_tops()
            top = self._wanted_top()
            super().set_limit(0, self._total())
            super().scroll_to(0, top)
            self._note_top(top)
            self._pending = False
        finally:
            self._settling = False

    def _note_top(self, top: int) -> None:
        """Remember the top row as (entry, offset) and whether we follow."""
        if self._entries:
            i = self._index_at(top)
            self._anchor = (i, top - self._tops[i])
        self.follow = top >= self._max_top()
        if self.follow:
            self.has_new_below = False

    # -- scrolling ----------------------------------------------------------------

    def change_bounds(self, new_bounds: Rect) -> None:
        """Move/resize the view and re-estimate the layout for the new width."""
        super().change_bounds(new_bounds)
        self._stale_from = 0  # a new width changes every estimate and wrap
        self._pending = True
        self.draw_view()

    def scroll_to(self, x: int, y: int) -> None:
        """Scroll as the user asked: the new top becomes the anchor."""
        self._settle()
        super().scroll_to(0, y)
        self._user_scrolled()

    def _bar_changed(self, value: int) -> None:
        super()._bar_changed(value)
        if not self._settling:
            self._user_scrolled()

    def _user_scrolled(self) -> None:
        self._note_top(self.delta.y)
        self._pending = True  # entries now in view may still be estimates
        self._settle()

    def scroll_to_end(self) -> None:
        """Scroll to the last entry and follow new entries again."""
        self.follow = True
        self.has_new_below = False
        self._pending = True
        if self._entries:
            self.current_id = self._entries[-1].id
        self._settle()
        self.draw_view()

    def _reveal_row(self, row: int) -> None:
        top, h = self.delta.y, self.bounds.height
        if row < top:
            self.scroll_to(0, row)
        elif row >= top + h:
            self.scroll_to(0, row - h + 1)

    # -- drawing ----------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        self._settle()
        w, h = self.bounds.width, self.bounds.height
        base = self.get_style("transcript")
        ctx.fill(Rect(0, 0, w, h), " ", base)
        cache: dict = {}
        y, row = 0, self.delta.y
        i = self._index_at(row)
        while y < h and i < len(self._entries):
            entry = self._entries[i]
            for k in range(row - self._tops[i], self._heights[i]):
                if y >= h:
                    break
                self._draw_entry_row(ctx, y, i, entry, k, cache)
                y += 1
            i += 1
            row = self._tops[i] if i < len(self._entries) else row
        if self.has_new_below and not self.follow and h > 0:
            mark_w = str_width(NEW_MARK)
            ctx.write_text(max(0, w - mark_w), h - 1, NEW_MARK,
                           self.get_style("transcript.newmark"))

    def _draw_entry_row(self, ctx: DrawContext, y: int, i: int, entry: Entry, k: int,
                        cache: dict) -> None:
        if entry.has_header_row:
            if k == 0:
                self._draw_header(ctx, y, i, entry, cache)
                return
            k -= 1
        if entry.collapsed or k >= len(entry._rows):
            return  # the blank row after the entry
        li, c0, c1 = entry._rows[k]
        line = entry._lines[li] if entry._lines else Line([])
        if line.fill:  # a band (a code block) colours the whole body row
            ctx.fill(Rect(INDENT, y, self.bounds.width, y + 1), " ", self.get_style(line.fill))
        self._draw_text(ctx, y, INDENT, line, c0, c1, (i, li), cache)

    def _draw_header(self, ctx: DrawContext, y: int, i: int, entry: Entry, cache: dict) -> None:
        focused = bool(self.state & State.FOCUSED)
        role = ("transcript.current" if focused and entry.id == self.current_id
                else "transcript." + entry.kind)
        text = entry.header
        if entry.collapsible:
            mark = MARK_CLOSED if entry.collapsed else MARK_OPEN
            text = f"{mark} {text}"
            if entry.collapsed:
                n = len(self._lines_of(entry))
                text += f" ({n} line{'s' if n != 1 else ''})"
        line = Line([Span(cut_to_width(text, self.bounds.width), role)])
        self._draw_text(ctx, y, 0, line, 0, len(line.text), (i, -1), cache)

    def _draw_text(self, ctx: DrawContext, y: int, x0: int, line: Line, c0: int, c1: int,
                   where: tuple[int, int], cache: dict) -> None:
        """Characters ``c0..c1`` of ``line`` from column ``x0``, with search marks."""
        marks: dict[int, int] = {}
        if self.query:
            for s, e in find_all(line.text, self.query.lower()):
                current = self._match is not None and self._match[:3] == (*where, s)
                for c in range(max(s, c0), min(e, c1)):
                    marks[c] = 3 if current else 2
        w = self.bounds.width
        col, ci = x0, 0
        for span in line.spans:
            n = len(span.text)
            for k in range(max(0, c0 - ci), min(n, c1 - ci)):
                ch = span.text[k]
                cw = char_width(ch)
                if cw == 0:
                    continue
                if col + cw > w:
                    return
                ctx.put(col, y, ch, self._style(cache, span, marks.get(ci + k, 0)))
                col += cw
            ci += n
            if ci >= c1:
                return

    def _style(self, cache: dict, span: Span, state: int) -> Style:
        key = (span.role, span.bold, span.underline, span.reverse, state)
        st = cache.get(key)
        if st is None:
            if state == 2:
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

    # -- current entry, copy ------------------------------------------------------

    def _current_index(self) -> int | None:
        cid = self.current_id
        if cid is not None and cid in self._pos:
            return self._pos[cid]
        if not self._entries:
            return None
        return self._index_at(self.delta.y)

    def _set_current(self, i: int) -> None:
        self.current_id = self._entries[i].id
        self.draw_view()

    def copy_current(self) -> bool:
        """Copy the body of the current entry (spans marked ``copy=False`` left
        out). False when there is none or it is over ``MAX_COPY_BYTES``."""
        i = self._current_index()
        if i is None:
            return False
        text = "\n".join("".join(s.text for s in line.spans if s.copy)
                         for line in self._lines_of(self._entries[i]))
        if len(text.encode("utf-8", "replace")) > MAX_COPY_BYTES:
            self.status = "selection too large to copy"
            return False
        prog = self.program()
        if prog is None:
            return False
        prog.set_clipboard(text)
        self.status = ""
        return True

    # -- find -------------------------------------------------------------------

    def search(self, query: str) -> bool:
        """Find ``query`` (case-insensitive) from the start of the current entry."""
        self.query = query
        self._match = None
        i = self._current_index()
        return self._go(self._scan(True, (i or 0, -2, 0)))

    def find_next(self) -> bool:
        """Go to the next match of the current query; return False if none."""
        start = self._match_start(1)
        return self._go(self._scan(True, start))

    def find_prev(self) -> bool:
        """Go to the previous match of the current query; return False if none."""
        start = self._match_start(-1)
        return self._go(self._scan(False, start))

    def _match_start(self, step: int) -> tuple[int, int, int]:
        if self._match is not None:
            i, part, s, _e = self._match
            return (i, part, s + step)
        i = self._current_index() or 0
        return (i, -2, 0) if step > 0 else (i, 1 << 30, 0)

    def _parts(self, i: int) -> list[tuple[int, str]]:
        entry = self._entries[i]
        parts = [(-1, entry.header)] if entry.header else []
        return parts + [(li, line.text) for li, line in enumerate(self._lines_of(entry))]

    def _scan(self, forward: bool, start: tuple[int, int, int]
              ) -> tuple[int, int, int, int] | None:
        """The first match at or after ``start`` (before it when going back),
        wrapping round the whole transcript once."""
        n = len(self._entries)
        if not self.query or n == 0:
            return None
        q = self.query.lower()
        si, spart, scol = start
        for step in range(n + 1):
            i = (si + step) % n if forward else (si - step) % n
            hits = [(i, part, s, e) for part, text in self._parts(i)
                    for s, e in find_all(text, q)]
            if step == 0:  # the start entry: only what lies ahead of the start
                hits = [m for m in hits if _ahead(m, spart, scol, forward)]
            elif step == n:  # back at the start entry: only what was skipped
                hits = [m for m in hits if not _ahead(m, spart, scol, forward)]
            if hits:
                return hits[0] if forward else hits[-1]
        return None

    def _go(self, found: tuple[int, int, int, int] | None) -> bool:
        if found is None:
            return False
        self._match = found
        i, part, start, _end = found
        entry = self._entries[i]
        if entry.collapsed:
            self.update_entry(entry.id, collapsed=False)
        self._set_current(i)
        self._settle()
        self._wrap(entry)
        row = self._tops[i]
        if part >= 0:
            row += 1 if entry.has_header_row else 0
            rows = entry._rows
            row += max(k for k, r in enumerate(rows) if r[0] < part or
                       (r[0] == part and r[1] <= start))
        self._reveal_row(row)
        self.draw_view()
        return True

    # -- events -------------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        self._settle()
        if ev.kind == EventKind.KEY:
            if self._handle_key(ev):
                ev.clear()
        elif ev.kind == EventKind.MOUSE_WHEEL:
            if ev.wheel and self.abs_bounds().contains(ev.mouse):
                step = -WHEEL_ROWS if ev.wheel > 0 else WHEEL_ROWS
                self.scroll_to(0, self.delta.y + step)
                ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            self._click(ev.mouse.x - self.abs_origin().x, ev.mouse.y - self.abs_origin().y)
            ev.clear()

    def _handle_key(self, ev: Event) -> bool:
        key, mods = ev.key, ev.mods
        if mods == Mod.CTRL and key in ("C", "Insert"):
            self.copy_current()
            return True
        if mods == Mod.SHIFT and key == "F3":
            self.find_prev()
            return True
        if mods != Mod.NONE:
            return False
        page = max(1, self.bounds.height - 1)
        if key in ("PageUp", "PgUp", "PageDown", "PgDn"):
            up = key in ("PageUp", "PgUp")
            self.scroll_to(0, self.delta.y + (-page if up else page))
            self._set_current(self._index_at(self.delta.y))
        elif key == "Home":
            self.scroll_to(0, 0)
            if self._entries:
                self._set_current(0)
        elif key == "End":
            self.scroll_to_end()
        elif key == "Down":
            self._step_down()
        elif key == "Up":
            self._step_up()
        elif key in ("Enter", " "):
            i = self._current_index()
            if i is not None:
                self.toggle(self._entries[i].id)
        elif key == "F3":
            self.find_next()
        else:
            return False
        return True

    def _last_row(self, i: int) -> int:
        """The last row of entry ``i`` that is not the blank separator."""
        return self._tops[i] + self._heights[i] - 2

    def _step_down(self) -> None:
        i = self._current_index()
        if i is None:
            return
        bottom = self.delta.y + self.bounds.height - 1
        if self._last_row(i) > bottom:
            self.scroll_to(0, self.delta.y + 1)
        elif i + 1 < len(self._entries):
            self._set_current(i + 1)
            self._reveal_row(self._tops[i + 1])

    def _step_up(self) -> None:
        i = self._current_index()
        if i is None:
            return
        if self._tops[i] < self.delta.y:
            self.scroll_to(0, self.delta.y - 1)
        elif i > 0:
            self._set_current(i - 1)
            self._reveal_row(self._last_row(i - 1))

    def _click(self, x: int, y: int) -> None:
        h, w = self.bounds.height, self.bounds.width
        if (self.has_new_below and not self.follow and y == h - 1
                and x >= w - str_width(NEW_MARK)):
            self.scroll_to_end()
            return
        row = self.delta.y + y
        if not self._entries or row > self._total() - 1:
            return
        i = self._index_at(row)
        entry = self._entries[i]
        self._set_current(i)
        if row == self._tops[i] and entry.collapsible and x < 2:
            self.toggle(entry.id)


def _ahead(match: tuple[int, int, int, int], part: int, col: int, forward: bool) -> bool:
    """True if ``match`` is at or after ``(part, col)`` (at or before, going back)."""
    key = (match[1], match[2])
    return key >= (part, col) if forward else key <= (part, col)


__all__ = ["TranscriptView", "Entry", "Renderer", "sanitise", "INDENT", "NEW_MARK"]
