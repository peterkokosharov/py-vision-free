# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5, claude-sonnet-5-5
"""Incremental markdown for chat output: feed chunks, get styled lines.

``MarkdownStream`` turns markdown into RichView ``Line`` objects while the text
streams in. It understands what chat answers use:

* ``#`` .. ``######`` headings, ``---`` / ``***`` / ``___`` rules;
* ``*em*`` / ``_em_``, ``**strong**`` / ``__strong__``, ```code```, backslash
  escapes, ``[text](url)`` shown as ``text <url>``, ``<https://...>``;
  unmatched markers (and ``~~strike~~``) stay as typed;
* fenced code blocks (```` ``` ```` or ``~~~``, the info string is the
  language): a band in the ``rich.codeblock`` role with a ``│`` bar, the
  language in the opening row, no syntax highlighting;
* ``-`` / ``*`` / ``+`` / ``1.`` / ``1)`` list items (indent kept), ``>``
  quotes (one bar per level);
* GFM pipe tables (a header row, then a delimiter row with the same number of
  cells): a box grid that fits the width; when too wide the widest columns
  shrink and cells wrap inside the grid; when even three columns per cell do
  not fit, each row becomes ``a | b | c`` text.

Every source line stays its own line (soft breaks are not joined): a chat
answer reads as it was typed, and lines stay independent of each other, which
is what makes streaming cheap. The stream keeps a *stable point* - a line start
after which nothing can change what was rendered before it (outside tables and
pending table headers; inside a fence after every code line). ``feed`` renders
again only from that point: the open table, a possible table header and the
unfinished last line. ``rendered`` says how many lines the last feed produced.

Text is data, never markup for the terminal: ``feed`` sanitises each chunk with
the TranscriptView rules (controls, BiDi controls and line separators become
``SAFE_PLACEHOLDER``, CR LF becomes LF). Inline parsing is linear: closing
markers are found with ``str.find`` and each marker's next position is cached,
so hostile text cannot make a line quadratic.
"""

from __future__ import annotations

from dataclasses import replace

from ..text import str_width
from .richview import BULLET, Line, Span, _heading, _list_item
from .richview import _wrap_ranges as wrap_ranges
from .transcript import sanitise

CODE_ROLE = "rich.codeblock"
CODE_INFO_ROLE = "rich.codeblock.info"
TABLE_ROLE = "rich.table"
RULE_ROLE = "rich.rule"
_ESCAPABLE = frozenset("\\`*_{}[]()#+-.!|<>~")
_AUTOLINK = ("http://", "https://", "mailto:")

Fence = tuple[str, int, int]  # (marker char, marker length, indent of the opening line)


# ---------------------------------------------------------------------------
# Inline
# ---------------------------------------------------------------------------

def md_inline(text: str, role: str = "rich", bold: bool = False) -> list[Span]:
    """Spans for one line of inline markdown (see the module docstring)."""
    out: list[Span] = []
    cache: dict[str, int] = {}

    def nxt(marker: str, start: int) -> int:
        # The first ``marker`` at or after ``start``. Starts only grow, so a
        # cached hit at or after ``start`` (or a cached miss) is still right.
        hit = cache.get(marker)
        if hit is None or (hit != -1 and hit < start):
            hit = text.find(marker, start)
            cache[marker] = hit
        return hit

    def flush(upto: int) -> None:
        if upto > pos:
            out.append(Span(text[pos:upto], role, bold=bold))

    n = len(text)
    pos = i = 0
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n and text[i + 1] in _ESCAPABLE:
            flush(i)
            pos = i + 1  # the escaped character starts the next plain run
            i += 2
            continue
        if c == "`":
            ticks = 2 if text.startswith("``", i) else 1
            marker = "`" * ticks
            end = nxt(marker, i + ticks)
            if end > i + ticks:
                flush(i)
                code = text[i + ticks:end]
                if ticks == 2 and code.startswith(" ") and code.endswith(" ") and code.strip():
                    code = code[1:-1]
                out.append(Span(code, "rich.code", bold=bold))
                pos = i = end + ticks
                continue
            i += ticks
            continue
        if c in "*_":
            done = _emphasis(text, i, c, nxt, role, bold)
            if done is not None:
                spans, end = done
                flush(i)
                out.extend(spans)
                pos = i = end
                continue
            i += 2 if text.startswith(c * 2, i) else 1
            continue
        if c == "[":
            close = nxt("]", i + 1)
            if close != -1 and text.startswith("(", close + 1):
                end = nxt(")", close + 2)
                if end != -1:
                    flush(i)
                    label, url = text[i + 1:close], text[close + 2:end].strip()
                    if label:
                        out.append(Span(label, "rich.link", bold=bold, underline=True))
                    out.append(Span(f" <{url}>" if label else url, "rich.url"))
                    pos = i = end + 1
                    continue
        elif c == "<" and text.startswith(_AUTOLINK, i + 1):
            end = nxt(">", i + 1)
            space = nxt(" ", i + 1)
            if end != -1 and (space == -1 or space > end):
                flush(i)
                out.append(Span(text[i + 1:end], "rich.url"))
                pos = i = end + 1
                continue
        i += 1
    flush(n)
    return out


def _emphasis(text: str, i: int, c: str, nxt, role: str, bold: bool
              ) -> tuple[list[Span], int] | None:
    """``**x**`` / ``__x__`` (strong) or ``*x*`` / ``_x_`` (emphasis) at ``i``:
    the spans and the index after the closer, or None (the marker is literal).
    Openers must touch a non-blank, closers too; ``_`` must not sit inside a word."""
    double = text.startswith(c * 2, i)
    size = 2 if double else 1
    marker = c * size
    body = i + size
    if body >= len(text) or text[body].isspace():
        return None
    if c == "_" and i > 0 and text[i - 1].isalnum():
        return None
    end = nxt(marker, body + 1) if double else nxt(marker, body)
    if end == -1 or end == body or text[end - 1].isspace():
        return None
    after = end + size
    if c == "_" and after < len(text) and text[after].isalnum():
        return None
    inner = text[body:end]
    if double:
        return md_inline(inner, role, bold=True), after
    return md_inline(inner, "rich.emphasis", bold=bold), after


# ---------------------------------------------------------------------------
# Blocks
# ---------------------------------------------------------------------------

def _fence_open(raw: str) -> tuple[Fence, str] | None:
    s = raw.lstrip(" ")
    indent = len(raw) - len(s)
    ch = s[:1]
    if indent > 3 or ch not in ("`", "~"):
        return None
    size = len(s) - len(s.lstrip(ch))
    if size < 3:
        return None
    info = s[size:].strip()
    if ch == "`" and "`" in info:
        return None
    return (ch, size, indent), (info.split()[0] if info else "")


def _fence_close(raw: str, fence: Fence) -> bool:
    s = raw.lstrip(" ")
    if len(raw) - len(s) > 3:
        return False
    size = len(s) - len(s.lstrip(fence[0]))
    return size >= fence[1] and not s[size:].strip()


def _is_rule(raw: str) -> bool:
    if len(raw) - len(raw.lstrip(" ")) > 3:
        return False
    s = raw.replace(" ", "")
    return len(s) >= 3 and s[0] in "-*_" and s == s[0] * len(s)


def _split_row(raw: str) -> list[str]:
    """Cells of a pipe-table row; ``\\|`` is a literal pipe."""
    s = raw.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and s.startswith("|", i + 1):
            cur.append("|")
            i += 2
            continue
        if c == "|":
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def _delimiters(raw: str, header: str) -> list[str] | None:
    """Alignments (``"l"``, ``"c"``, ``"r"``) when ``raw`` is a delimiter row
    matching ``header``'s cell count, else None."""
    if "-" not in raw or ("|" not in raw and "|" not in header):
        return None
    aligns = []
    for cell in _split_row(raw):
        core = cell.strip(":")
        if not core or core.strip("-"):
            return None
        left, right = cell.startswith(":"), cell.endswith(":")
        aligns.append("c" if left and right else "r" if right else "l")
    return aligns if len(aligns) == len(_split_row(header)) else None


def _slice(spans: list[Span], a: int, b: int) -> list[Span]:
    """The spans covering characters ``[a, b)`` of their joined text."""
    out = []
    off = 0
    for s in spans:
        n = len(s.text)
        lo, hi = max(a - off, 0), min(b - off, n)
        if lo < hi:
            out.append(s if (lo, hi) == (0, n) else replace(s, text=s.text[lo:hi]))
        off += n
    return out


def _table(rows: list[str], aligns: list[str], width: int) -> list[Line]:
    """Lay out a pipe table (rows[0] header, rows[1] delimiter) for ``width``."""
    ncol = len(aligns)
    grid: list[list[list[Span]]] = []
    for k, raw in enumerate(r for i, r in enumerate(rows) if i != 1):
        cells = (_split_row(raw) + [""] * ncol)[:ncol]
        grid.append([md_inline(c, bold=k == 0) for c in cells])
    texts = [["".join(s.text for s in cell) for cell in row] for row in grid]
    natural = [max(1, *(str_width(t[j]) for t in texts)) for j in range(ncol)]
    avail = width - (3 * ncol + 1)
    if sum(natural) <= avail:
        widths = natural
    elif avail >= 3 * ncol:
        widths = _shrink(natural, avail)
    else:
        sep = Span(" | ", TABLE_ROLE)
        out = []
        for row in grid:
            spans: list[Span] = []
            for j, cell in enumerate(row):
                if j:
                    spans.append(sep)
                spans.extend(cell)
            out.append(Line(spans))
        return out

    def border(left: str, mid: str, right: str) -> Line:
        return Line([Span(left + mid.join("─" * (w + 2) for w in widths) + right, TABLE_ROLE)])

    lines = [border("┌", "┬", "┐")]
    for r, row in enumerate(grid):
        pieces = []
        for j in range(ncol):
            t = texts[r][j]
            ranges = []
            for a, b in wrap_ranges(t, widths[j]):
                while b > a and t[b - 1] == " ":
                    b -= 1
                ranges.append((a, b))
            pieces.append(ranges)
        for k in range(max(len(p) for p in pieces)):
            spans = []
            for j, cell in enumerate(row):
                spans.append(Span("│ " if j == 0 else " │ ", TABLE_ROLE))
                a, b = pieces[j][k] if k < len(pieces[j]) else (0, 0)
                part = _slice(cell, a, b)
                pad = widths[j] - str_width(texts[r][j][a:b])
                lpad = pad // 2 if aligns[j] == "c" else pad if aligns[j] == "r" else 0
                spans.append(Span(" " * lpad))
                spans.extend(part)
                spans.append(Span(" " * (pad - lpad)))
            spans.append(Span(" │", TABLE_ROLE))
            lines.append(Line(spans))
        if r == 0:
            lines.append(border("├", "┼", "┤"))
    lines.append(border("└", "┴", "┘"))
    return lines


def _shrink(natural: list[int], avail: int) -> list[int]:
    """Cap the widest columns so the widths add up to ``avail`` (or less)."""
    lo, hi = 1, max(natural)
    while lo < hi:  # the largest cap that fits
        mid = (lo + hi + 1) // 2
        if sum(min(w, mid) for w in natural) <= avail:
            lo = mid
        else:
            hi = mid - 1
    widths = [min(w, lo) for w in natural]
    spare = avail - sum(widths)
    for j, w in enumerate(natural):
        if spare <= 0:
            break
        if w > widths[j]:
            widths[j] += 1
            spare -= 1
    return widths


def _quote(raw: str) -> tuple[int, str] | None:
    s = raw.lstrip(" ")
    if len(raw) - len(s) > 3 or not s.startswith(">"):
        return None
    level = 0
    while s.startswith(">"):
        level += 1
        s = s[1:]
        if s.startswith(" "):
            s = s[1:]
        s = s.lstrip(" ") if s.lstrip(" ").startswith(">") else s
    return level, s


def _code_line(raw: str, fence: Fence) -> Line:
    indent = fence[2]
    k = 0
    while k < indent and k < len(raw) and raw[k] == " ":
        k += 1
    return Line([Span("│ ", CODE_INFO_ROLE, copy=False), Span(raw[k:], CODE_ROLE)],
                fill=CODE_ROLE)


def _opener(lang: str) -> Line:
    if not lang:
        return Line([Span("┌", CODE_INFO_ROLE, copy=False)], fill=CODE_ROLE)
    return Line([Span("┌ ", CODE_INFO_ROLE, copy=False), Span(lang, CODE_INFO_ROLE, copy=False)],
                fill=CODE_ROLE)


def _closer() -> Line:
    return Line([Span("└", CODE_INFO_ROLE, copy=False)], fill=CODE_ROLE)


def _text_line(raw: str) -> Line:
    """A line outside fences and tables (no rules: they need the width)."""
    if not raw.strip():
        return Line([])
    head = _heading(raw)
    if head:
        level, text = head
        spans = md_inline(text, "rich.heading", bold=True)
        if level == 1:
            spans = [replace(s, underline=True) for s in spans]
        return Line(spans)
    quote = _quote(raw)
    if quote:
        level, rest = quote
        return Line([Span(("│ " * level), "rich.quote", copy=False)]
                    + md_inline(rest, "rich.quote"))
    item = _list_item(raw)
    if item:
        indent, marker, rest = item
        mark = BULLET if marker in ("-", "*", "+") else marker
        return Line([Span(indent), Span(mark + " ", "rich.bullet")] + md_inline(rest))
    return Line(md_inline(raw))


# ---------------------------------------------------------------------------
# The stream
# ---------------------------------------------------------------------------

class MarkdownStream:
    """Render markdown incrementally; see the module docstring."""

    def __init__(self, width: int = 80):
        self.width = max(1, width)
        self.lines: list[Line] = []
        self.rendered = 0  # lines produced by the last feed
        self.width_dependent = False  # a table or rule was laid out for the width
        self._text = ""
        self._safe_pos = 0  # char offset of the stable point
        self._safe_lines = 0  # lines rendered before it
        self._safe_state: Fence | None = None  # open fence at the stable point
        self._safe_wd = False  # width dependent before the stable point

    @property
    def text(self) -> str:
        """The text fed to the stream so far."""
        return self._text

    def feed(self, chunk: str) -> int:
        """Append ``chunk``; return the index of the first line that changed."""
        first = self._safe_lines
        chunk = sanitise(chunk)
        if not chunk:
            self.rendered = 0
            return len(self.lines)
        self._text += chunk
        out, s_chars, s_lines, s_state, s_wd, wd = self._parse(
            self._text[self._safe_pos:], self._safe_state)
        self.lines[first:] = out
        self.rendered = len(out)
        self._safe_pos += s_chars
        self._safe_lines += s_lines
        self._safe_state = s_state
        self._safe_wd = self._safe_wd or s_wd
        self.width_dependent = self._safe_wd or wd
        return first

    def _parse(self, region: str, state: Fence | None
               ) -> tuple[list[Line], int, int, Fence | None, bool, bool]:
        """Render ``region`` (it starts at a stable point with ``state``).
        Returns the lines, the new stable point relative to the region (chars,
        lines, state, width-dependence before it) and the width-dependence of
        everything."""
        width = self.width
        out: list[Line] = []
        wd = False
        safe: tuple[int, int, Fence | None, bool] = (0, 0, state, False)
        pending: str | None = None  # a possible table header
        table: tuple[list[str], list[str]] | None = None  # (rows, alignments)
        parts = region.split("\n")
        tail = parts.pop()
        pos = 0
        for raw in parts:
            start = pos
            pos += len(raw) + 1
            if state is not None:
                if _fence_close(raw, state):
                    out.append(_closer())
                    state = None
                else:
                    out.append(_code_line(raw, state))
                safe = (pos, len(out), state, wd)
                continue
            if table is not None:
                if "|" in raw and raw.strip():
                    table[0].append(raw)
                    continue
                out.extend(_table(table[0], table[1], width))
                wd = True
                table = None
                safe = (start, len(out), None, wd)
            if pending is not None:
                aligns = _delimiters(raw, pending)
                if aligns is not None:
                    table = ([pending, raw], aligns)
                    pending = None
                    continue
                out.append(_text_line(pending))
                pending = None
                safe = (start, len(out), None, wd)
            if "|" in raw and raw.strip():
                pending = raw
                continue
            state, wide = self._block(raw, out)
            wd = wd or wide
            safe = (pos, len(out), state, wd)
        # The unfinished last line: rendered, never stable.
        if state is not None:
            if tail:
                out.append(_closer() if _fence_close(tail, state) else _code_line(tail, state))
        else:
            if table is not None:
                if "|" in tail and tail.strip():
                    table[0].append(tail)
                    tail = ""
                out.extend(_table(table[0], table[1], width))
                wd = True
            elif pending is not None:
                aligns = _delimiters(tail, pending) if tail else None
                if aligns is not None:
                    out.extend(_table([pending, tail], aligns, width))
                    wd = True
                    tail = ""
                else:
                    out.append(_text_line(pending))
            if tail:
                wd = self._block(tail, out)[1] or wd
        return out, safe[0], safe[1], safe[2], safe[3], wd

    def _block(self, raw: str, out: list[Line]) -> tuple[Fence | None, bool]:
        """Render one line at top level; returns the fence it opens (if any)
        and whether it depends on the width."""
        fence = _fence_open(raw)
        if fence is not None:
            out.append(_opener(fence[1]))
            return fence[0], False
        if _is_rule(raw):
            out.append(Line([Span("─" * self.width, RULE_ROLE, copy=False)]))
            return None, True
        out.append(_text_line(raw))
        return None, False


def render_markdown(text: str, width: int = 80) -> list[Line]:
    """All of ``text`` rendered at once (one stream fed once)."""
    stream = MarkdownStream(width)
    stream.feed(text)
    return stream.lines


class MarkdownRenderer:
    """A TranscriptView renderer: ``view.set_renderer("assistant", MarkdownRenderer())``.

    Called with a text it renders it at ``width``; ``stream(width)`` gives the
    view an incremental stream per entry (the view sets the width to its body
    width and feeds the chunks of ``append_text``)."""

    def __init__(self, width: int = 80):
        self.width = width

    def __call__(self, text: str) -> list[Line]:
        return render_markdown(text, self.width)

    def stream(self, width: int) -> MarkdownStream:
        """Create a streaming renderer for the given width."""
        return MarkdownStream(width)


__all__ = ["MarkdownStream", "MarkdownRenderer", "render_markdown", "md_inline"]
