# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""DiffView: a unified diff shown with colours, line numbers and word marks.

The input is unified diff text, as ``git diff`` or ``difflib.unified_diff``
write it (several files are fine; text before the first file is shown as it
is). It is parsed into :class:`FileDiff` / :class:`Hunk` objects (``files``)
and drawn on a :class:`RichView`, so scrolling, search and copy work as there.

Two modes, toggled with F2 (or ``set_mode``):

* ``unified``  one row per diff line: old and new line number, then the line
  with its ``+`` / ``-`` / space marker;
* ``side``     the old text on the left, the new on the right; a run of
  removed lines next to a run of added lines is paired row by row. Each side is
  cut to the width of the view (no sideways scrolling), and the layout follows
  the view when it is resized.

In both modes a removed line and the added line it is paired with get the
words that differ marked with the ``diff.del.word`` / ``diff.add.word`` roles
(``difflib.SequenceMatcher`` over words and spaces; pairs that share too little
are left alone, because marking every word helps nobody).

Keys (besides the RichView's)::

    F2             unified <-> side by side
    F8 / F7        next / previous hunk
    ] / [          next / previous file (also Ctrl+PgDn / Ctrl+PgUp)

Line numbers and padding stay out of a copied selection, so copying a block
of a unified view gives back the diff lines as they were.

Colours come from the theme roles ``diff.add``, ``diff.del``, ``diff.context``,
``diff.hunk``, ``diff.file``, ``diff.lineno``, ``diff.empty``, ``diff.sep``
and the two ``.word`` roles. As for RichView, the diff text is data: it is
never read as icon markup.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from ..events import Event, Mod
from ..geometry import Rect
from ..text import cut_to_width, str_width
from .richview import Line, RichView, Span
from .scrollbar import ScrollBar

_HUNK_RE = re.compile(r"^@@ -(\d{1,9})(?:,(\d{1,9}))? \+(\d{1,9})(?:,(\d{1,9}))? @@")
_TOKEN_RE = re.compile(r"\w+|\s+|[^\w\s]")
WORD_MIN_RATIO = 0.4  # pairs less alike than this get no word marks
WORD_MAX_LEN = 2000   # longer lines are not compared word by word
MIN_NUMBER_WIDTH = 3
SEP = "│"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

@dataclass
class Hunk:
    header: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[tuple[str, str]] = field(default_factory=list)  # (tag, text)


@dataclass
class FileDiff:
    path: str = ""
    old_path: str = ""
    new_path: str = ""
    header: list[str] = field(default_factory=list)  # every line before the first hunk
    hunks: list[Hunk] = field(default_factory=list)
    tail: list[str] = field(default_factory=list)  # stray lines after the last hunk
    has_paths: bool = False
    combined: bool = False  # a combined (merge) diff: not supported, shown as a marker

    @property
    def added(self) -> int:
        """The number of added lines in all hunks."""
        return sum(1 for h in self.hunks for t, _ in h.lines if t == "+")

    @property
    def removed(self) -> int:
        """The number of removed lines in all hunks."""
        return sum(1 for h in self.hunks for t, _ in h.lines if t == "-")


def _path(raw: str) -> str:
    raw = raw.split("\t", 1)[0].strip()
    return raw


def _strip_prefix(path: str) -> str:
    return path[2:] if path[:2] in ("a/", "b/") else path


def parse_diff(text: str) -> tuple[list[str], list[FileDiff]]:
    """Parse unified diff text into ``(preamble lines, files)``. Hunk bodies
    are read by the counts in their ``@@`` line, so a removed line that reads
    ``-- x`` is not mistaken for a file header."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    pre: list[str] = []
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    hunk: Hunk | None = None
    rem_old = rem_new = 0
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i]
        if hunk is not None:
            if ln.startswith("\\"):
                hunk.lines.append(("\\", ln))
                i += 1
                continue
            tag = ln[:1] if ln else " "
            if rem_old > 0 or rem_new > 0:
                if tag == " " and rem_old > 0 and rem_new > 0:
                    rem_old -= 1
                    rem_new -= 1
                elif tag == "-" and rem_old > 0:
                    rem_old -= 1
                elif tag == "+" and rem_new > 0:
                    rem_new -= 1
                else:
                    hunk = None  # the counts lied: leave the hunk, reread the line
                    continue
                hunk.lines.append((tag, ln[1:]))
                i += 1
                continue
            hunk = None
        if ln.startswith("diff "):
            cur = FileDiff(header=[ln])
            files.append(cur)
            if ln.startswith("diff --cc ") or ln.startswith("diff --combined "):
                cur.combined = True
                cur.path = ln.split(" ", 2)[2]
            else:
                parts = ln.split(" b/", 1)
                if len(parts) == 2:
                    cur.new_path = parts[1]
                    cur.path = parts[1]
                    if parts[0].startswith("diff --git a/"):
                        cur.old_path = parts[0][len("diff --git a/"):]
        elif ln.startswith("--- ") and i + 1 < n and lines[i + 1].startswith("+++ "):
            if cur is None or cur.has_paths or cur.hunks:
                cur = FileDiff()
                files.append(cur)
            cur.has_paths = True
            cur.old_path = _strip_prefix(_path(ln[4:]))
            cur.new_path = _strip_prefix(_path(lines[i + 1][4:]))
            cur.path = cur.old_path if cur.new_path == "/dev/null" else cur.new_path
            cur.header += [ln, lines[i + 1]]
            i += 2
            continue
        else:
            m = _HUNK_RE.match(ln)
            if m:
                if cur is None:
                    cur = FileDiff()
                    files.append(cur)
                hunk = Hunk(ln, int(m.group(1)), int(m.group(2) or 1),
                            int(m.group(3)), int(m.group(4) or 1))
                rem_old, rem_new = hunk.old_count, hunk.new_count
                cur.hunks.append(hunk)
            elif ln.startswith("@@@"):
                if cur is None:
                    cur = FileDiff()
                    files.append(cur)
                cur.combined = True
                cur.tail.append(ln)
            elif cur is None:
                pre.append(ln)
            elif cur.combined:
                cur.tail.append(ln)
            elif ln.startswith(("rename from ", "copy from ")) and not cur.hunks:
                cur.old_path = ln.split(" from ", 1)[1]
                cur.header.append(ln)
            elif ln.startswith(("rename to ", "copy to ")) and not cur.hunks:
                cur.new_path = cur.path = ln.split(" to ", 1)[1]
                cur.header.append(ln)
            elif cur.hunks:
                cur.tail.append(ln)
            else:
                cur.header.append(ln)
        i += 1
    return pre, files


# ---------------------------------------------------------------------------
# Word marks
# ---------------------------------------------------------------------------

def word_ranges(old: str, new: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Character ranges of ``old`` and of ``new`` that differ, word by word;
    empty lists when the two lines have too little in common."""
    if len(old) > WORD_MAX_LEN or len(new) > WORD_MAX_LEN:
        return [], []
    a = _TOKEN_RE.findall(old)
    b = _TOKEN_RE.findall(new)
    sm = SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < WORD_MIN_RATIO:
        return [], []
    starts_a = _offsets(a)
    starts_b = _offsets(b)
    ra: list[tuple[int, int]] = []
    rb: list[tuple[int, int]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if i2 > i1:
            ra.append((starts_a[i1], starts_a[i2]))
        if j2 > j1:
            rb.append((starts_b[j1], starts_b[j2]))
    return ra, rb


def _offsets(tokens: list[str]) -> list[int]:
    out = [0]
    for t in tokens:
        out.append(out[-1] + len(t))
    return out


def _pair_words(hunk: Hunk) -> dict[int, list[tuple[int, int]]]:
    """Word ranges per hunk line index: a run of ``-`` lines followed by a run
    of ``+`` lines is paired in order."""
    marks: dict[int, list[tuple[int, int]]] = {}
    lines = hunk.lines
    i = 0
    while i < len(lines):
        if lines[i][0] != "-":
            i += 1
            continue
        dels = []
        while i < len(lines) and lines[i][0] == "-":
            dels.append(i)
            i += 1
        adds = []
        while i < len(lines) and lines[i][0] == "+":
            adds.append(i)
            i += 1
        for d, a in zip(dels, adds, strict=False):
            rd, ra = word_ranges(lines[d][1], lines[a][1])
            if rd:
                marks[d] = rd
            if ra:
                marks[a] = ra
    return marks


def _body_spans(marker: str, text: str, role: str, ranges) -> list[Span]:
    """The marker and the text of one diff line, the marked words in the word role."""
    out = [Span(marker, role)]
    word_role = role + ".word"
    pos = 0
    for a, b in ranges:
        if a > pos:
            out.append(Span(text[pos:a], role))
        out.append(Span(text[a:b], word_role))
        pos = b
    if pos < len(text):
        out.append(Span(text[pos:], role))
    return out


_ROLE = {" ": "diff.context", "-": "diff.del", "+": "diff.add"}


# ---------------------------------------------------------------------------
# The view
# ---------------------------------------------------------------------------

class DiffView(RichView):
    """Shows a diff, unified or side by side, with added and removed lines coloured."""

    MODES = ("unified", "side")

    def __init__(self, bounds: Rect, h_bar: ScrollBar | None = None,
                 v_bar: ScrollBar | None = None, mode: str = "unified"):
        if mode not in self.MODES:
            raise ValueError(f"unknown diff mode {mode!r}")
        self._mode = mode
        self.files: list[FileDiff] = []
        self._pre: list[str] = []
        self.hunk_rows: list[int] = []
        self.file_rows: list[int] = []
        self._row_keys: list[tuple] = []
        self._key_row: dict[tuple, int] = {}
        self._cur = -1
        self._nav_delta: int | None = None
        self._number_width = MIN_NUMBER_WIDTH
        super().__init__(bounds, h_bar, v_bar)

    # -- input and mode -------------------------------------------------------

    @property
    def mode(self) -> str:
        """The current display mode ("unified" or "side")."""
        return self._mode

    def set_diff(self, text: str) -> None:
        """Parse a unified diff text, show it and scroll to the top."""
        self._pre, self.files = parse_diff(text)
        top = 0
        for f in self.files:
            for h in f.hunks:
                top = max(top, h.old_start + h.old_count, h.new_start + h.new_count)
        self._number_width = max(MIN_NUMBER_WIDTH, len(str(top)))
        self._cur, self._nav_delta = -1, None
        self._rebuild()
        self.scroll_to(0, 0)

    def set_mode(self, mode: str) -> None:
        """Switch the display mode; raises ValueError for an unknown mode."""
        if mode not in self.MODES:
            raise ValueError(f"unknown diff mode {mode!r}")
        if mode != self._mode:
            self._mode = mode
            self._rebuild(keep_place=True)

    def toggle_mode(self) -> None:
        """Switch between unified and side-by-side display."""
        self.set_mode("side" if self._mode == "unified" else "unified")

    def _on_resize(self) -> None:
        if self._mode == "side" and self.files:
            self._rebuild(keep_place=True)

    # -- building the rows -----------------------------------------------------

    def _rebuild(self, keep_place: bool = False) -> None:
        old_key = None
        synced = self._nav_delta is not None and self._nav_delta == self.delta.y
        if keep_place and self._row_keys and self.delta.y < len(self._row_keys):
            old_key = self._row_keys[self.delta.y][0]
        saved = self._save_marks() if keep_place else None
        lines: list[Line] = []
        keys: list[tuple] = []
        self.hunk_rows, self.file_rows = [], []
        for text in self._pre:
            lines.append(Line([Span(text, "diff.context")]))
            keys.append((("pre", len(lines)),))
        for fi, f in enumerate(self.files):
            self.file_rows.append(len(lines))
            self._file_rows(f, fi, lines, keys)
        self._row_keys = keys
        self._key_row = {}
        for r, ks in enumerate(keys):
            for k in ks:
                self._key_row.setdefault(k, r)
        self._set_lines(lines, keep_position=True)
        if saved is not None:
            self._restore_marks(saved)
        row = self._key_row.get(old_key) if old_key is not None else None
        if row is not None:
            self.scroll_to(self.delta.x if self._mode == "unified" else 0, row)
            if synced:
                self._nav_delta = self.delta.y

    def _gutter_len(self, li: int) -> int:
        n = 0
        for s in self._lines[li].spans:
            if s.copy:
                break
            n += len(s.text)
        return n

    def _key_pos(self, pos):
        """A text position as (row key, offset in the row's first text)."""
        li, ci = pos
        if li >= len(self._row_keys):
            return None
        return self._row_keys[li][0], max(0, ci - self._gutter_len(li))

    def _save_marks(self):
        sel = self.selection
        saved: dict[str, Any] = {"sel": None, "match": None}
        if sel is not None:
            a, b = self._key_pos(sel[0]), self._key_pos(sel[1])
            if a and b:
                saved["sel"] = (a, b)
        if self.match is not None:
            saved["match"] = self._key_pos((self.match[0], self.match[1]))
        return saved

    def _restore_marks(self, saved) -> None:
        """Put the selection and the current match back after the rows were
        rebuilt (they are found again by diff line, not by row number). In side
        mode a position lands on the left half of its row."""
        if saved["sel"] is not None:
            pts: list[tuple[int, int]] = []
            for key, off in saved["sel"]:
                row = self._key_row.get(key)
                if row is None:
                    pts = []
                    break
                pts.append((row, min(len(self._lines[row].text), self._gutter_len(row) + off)))
            if len(pts) == 2:
                self._anchor, self._caret = pts
        if saved["match"] is not None and self.query:
            row = self._key_row.get(saved["match"][0])
            if row is not None:
                self.match = self._scan(True, row, 0)

    def _file_rows(self, f: FileDiff, fi: int, lines: list[Line], keys: list[tuple]) -> None:
        title = f.path or "(diff)"
        if (f.old_path and f.new_path and f.old_path != f.new_path
                and "/dev/null" not in (f.old_path, f.new_path)):
            title = f"{f.old_path} -> {f.new_path}"
        if f.combined:
            lines.append(Line([Span(title, "diff.file", bold=True)], fill="diff.file"))
            keys.append((("file", fi),))
            lines.append(Line([Span("combined diff not supported", "diff.empty")]))
            keys.append((("filehdr", fi, 0),))
            return
        lines.append(Line([Span(title, "diff.file", bold=True),
                           Span(f"  (+{f.added} -{f.removed})", "diff.file")], fill="diff.file"))
        keys.append((("file", fi),))
        for k, raw in enumerate(f.header):
            if raw.startswith("diff ") or raw.startswith("index "):
                continue
            lines.append(Line([Span(raw, "diff.file")], fill="diff.file"))
            keys.append((("filehdr", fi, k),))
        for hi, h in enumerate(f.hunks):
            self.hunk_rows.append(len(lines))
            lines.append(Line([Span(h.header, "diff.hunk")], fill="diff.hunk"))
            keys.append((("hunk", fi, hi),))
            if self._mode == "unified":
                self._unified_rows(h, fi, hi, lines, keys)
            else:
                self._side_rows(h, fi, hi, lines, keys)
        for raw in f.tail:
            lines.append(Line([Span(raw, "diff.context")]))
            keys.append((("file", fi),))

    def _gutter(self, old: int | None, new: int | None) -> Span:
        w = self._number_width
        o = "" if old is None else str(old)
        n = "" if new is None else str(new)
        return Span(f"{o:>{w}} {n:>{w}} ", "diff.lineno", copy=False)

    def _unified_rows(self, h: Hunk, fi: int, hi: int, lines: list[Line],
                      keys: list[tuple]) -> None:
        marks = _pair_words(h)
        old, new = h.old_start, h.new_start
        for k, (tag, text) in enumerate(h.lines):
            if tag == "\\":
                lines.append(Line([self._gutter(None, None), Span(text, "diff.empty")]))
            else:
                role = _ROLE[tag]
                o = old if tag != "+" else None
                n = new if tag != "-" else None
                lines.append(Line([self._gutter(o, n)] + _body_spans(tag, text, role,
                                                                     marks.get(k, ())),
                                  fill=role))
                old += tag != "+"
                new += tag != "-"
            keys.append((("line", fi, hi, k),))

    def _side_rows(self, h: Hunk, fi: int, hi: int, lines: list[Line],
                   keys: list[tuple]) -> None:
        w = self._number_width
        half = max(8, (max(20, self.bounds.width) - (2 * (w + 1) + 1)) // 2)
        marks = _pair_words(h)
        old, new = h.old_start, h.new_start

        def side(num: int | None, k: int | None, tag: str, text: str) -> list[Span]:
            if k is None:
                return [Span(" " * (w + 1), "diff.lineno", copy=False),
                        Span(" " * half, "diff.empty", copy=False)]
            shown = cut_to_width(text, half - 1)
            ranges = [(a, min(b, len(shown))) for a, b in marks.get(k, ()) if a < len(shown)]
            spans = [Span(f"{num:>{w}} ", "diff.lineno", copy=False)]
            spans += _body_spans(tag, shown, _ROLE[tag], ranges)
            pad = half - 1 - str_width(shown)
            if pad > 0:
                spans.append(Span(" " * pad, _ROLE[tag], copy=False))
            return spans

        def emit(left, right) -> None:
            spans = side(*left) if left else side(None, None, " ", "")
            spans = spans + [Span(SEP, "diff.sep")]
            spans += side(*right) if right else side(None, None, " ", "")
            lines.append(Line(spans))
            ks = tuple(("line", fi, hi, x[1]) for x in (left, right) if x)
            keys.append(ks)

        lns = h.lines
        i = 0
        while i < len(lns):
            tag, text = lns[i]
            if tag == " ":
                emit((old, i, " ", text), (new, i, " ", text))
                old += 1
                new += 1
                i += 1
            elif tag == "\\":
                lines.append(Line([Span(" " * (w + 1), "diff.lineno", copy=False),
                                   Span(text, "diff.empty")]))
                keys.append((("line", fi, hi, i),))
                i += 1
            else:
                dels, adds = [], []
                while i < len(lns) and lns[i][0] == "-":
                    dels.append((old, i, "-", lns[i][1]))
                    old += 1
                    i += 1
                while i < len(lns) and lns[i][0] == "+":
                    adds.append((new, i, "+", lns[i][1]))
                    new += 1
                    i += 1
                for r in range(max(len(dels), len(adds))):
                    emit(dels[r] if r < len(dels) else None, adds[r] if r < len(adds) else None)

    # -- navigation -------------------------------------------------------------

    @property
    def current_hunk(self) -> int:
        """Index of the hunk last jumped to, or (after scrolling by hand) of the
        last hunk header at or above the top row; -1 before the first one."""
        if self._nav_delta is not None and self._nav_delta == self.delta.y:
            return self._cur
        cur = -1
        for k, r in enumerate(self.hunk_rows):
            if r <= self.delta.y:
                cur = k
        return cur

    def _jump(self, rows: list[int], forward: bool) -> int | None:
        """Index into ``rows`` of the next (previous) entry, or None."""
        y = self.delta.y
        if forward:
            for k, r in enumerate(rows):
                if r > y:
                    return k
            return None
        for k in range(len(rows) - 1, -1, -1):
            if rows[k] < y:
                return k
        return None

    def go_hunk(self, forward: bool) -> bool:
        """Scroll to the next (or previous) hunk; return False if there is none."""
        if not self.hunk_rows:
            return False
        if self._nav_delta is not None and self._nav_delta == self.delta.y:
            k = self._cur + 1 if forward else self._cur - 1
            if not 0 <= k < len(self.hunk_rows):
                return False
        else:
            jumped = self._jump(self.hunk_rows, forward)
            if jumped is None:
                return False
            k = jumped
        self.scroll_to(0, self.hunk_rows[k])
        self._cur, self._nav_delta = k, self.delta.y
        return True

    def next_hunk(self) -> bool:
        """Scroll to the next hunk; return False if there is none."""
        return self.go_hunk(True)

    def prev_hunk(self) -> bool:
        """Scroll to the previous hunk; return False if there is none."""
        return self.go_hunk(False)

    def go_file(self, forward: bool) -> bool:
        """Scroll to the next (or previous) file; return False if there is none."""
        k = self._jump(self.file_rows, forward)
        if k is None:
            return False
        self.scroll_to(0, self.file_rows[k])
        return True

    # -- events -----------------------------------------------------------------

    def _handle_key(self, ev: Event) -> bool:
        key, mods = ev.key, ev.mods
        if mods == Mod.NONE:
            if key == "F2":
                self.toggle_mode()
                return True
            if key == "F8":
                self.next_hunk()
                return True
            if key == "F7":
                self.prev_hunk()
                return True
            if key == "]" or ev.text == "]":
                self.go_file(True)
                return True
            if key == "[" or ev.text == "[":
                self.go_file(False)
                return True
        elif mods == Mod.CTRL and key in ("PageDown", "PgDn", "PageUp", "PgUp"):
            self.go_file(key in ("PageDown", "PgDn"))
            return True
        return super()._handle_key(ev)


__all__ = ["DiffView", "FileDiff", "Hunk", "parse_diff", "word_ranges"]
