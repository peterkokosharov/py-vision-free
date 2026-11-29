# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: nemotron-super, nemotron-ultra, claude-sonnet-5-5
"""TextDevice and Terminal: a scrolling text output view with bounded scroll-back.

A :class:`TextDevice` is a :class:`Scroller` that holds a list of text lines.
:meth:`write` appends text, treating ``\\n`` (and ``\\r\\n`` / a lone ``\\r``)
as line breaks, and keeps the buffer bounded: once it holds more than
``max_lines`` lines the oldest ones are dropped.

:class:`Terminal` adds the scrolling behaviour of a video terminal: after a
write it follows the tail when the view was already at the bottom, and keeps
its scroll position when the user has scrolled up. The Scroller's own keys
(arrows, PageUp/PageDown, Home, End) scroll the buffer; handled keys stop at
the Scroller and are never forwarded to ``super()`` again.

Cost: a write costs time proportional to the new text only. The horizontal
range (the widest line, by display width) is a high-water mark: it grows with
new text and is not recomputed when old lines are dropped, because that would
rescan every line on each write.
"""

from __future__ import annotations

from ..geometry import Rect
from ..screen import DrawContext
from ..text import char_width
from .scroller import Scroller


def _line_width(line: str) -> int:
    """Return the display width of a line (sum of char_width)."""
    return sum(char_width(ch) for ch in line)


class TextDevice(Scroller):
    """A scrollable buffer of text lines with an append-only :meth:`write`.

    The last element of ``_lines`` is the line currently being written to
    (it may be empty). ``write`` appends to it and starts a new line on every
    newline. The buffer never grows beyond ``max_lines`` lines: the oldest are
    dropped first.
    """

    def __init__(self, bounds: Rect, h_bar=None, v_bar=None, max_lines: int = 10000):
        super().__init__(bounds, h_bar, v_bar)
        self.max_lines = int(max_lines)
        if self.max_lines < 1:
            raise ValueError("max_lines must be at least 1")
        self._lines: list[str] = [""]
        self._max_width = 0  # high-water mark of display width
        self._cur_width = 0  # display width of the last line

    # -- content -------------------------------------------------------------

    @property
    def lines(self) -> list[str]:
        """A copy of the line buffer (the last entry is the current line)."""
        return list(self._lines)

    @property
    def text(self) -> str:
        """The whole buffer as a single string with ``\\n`` between lines."""
        return "\n".join(self._lines)

    def clear(self) -> None:
        """Forget all text: one empty line, widths reset, the view back at the top."""
        self._lines = [""]
        self._max_width = 0
        self._cur_width = 0
        self._refresh(0)
        self.scroll_to(0, 0)

    def write(self, text: str) -> int:
        """Append ``text`` to the buffer and return its length in characters.

        ``\\r\\n`` and a lone ``\\r`` count as ``\\n``.
        """
        if not text:
            return 0
        parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        self._append_parts(parts)
        dropped = self._drop_old_lines()
        self._refresh(dropped)
        return len(text)

    def _append_parts(self, parts: list[str]) -> None:
        """Add the first part to the current line, the rest as new lines."""
        self._extend_current(parts[0])
        for part in parts[1:]:
            self._lines.append("")
            self._cur_width = 0
            self._extend_current(part)

    def _extend_current(self, piece: str) -> None:
        """Append ``piece`` to the last line and raise the max width if needed."""
        if not piece:
            return
        self._lines[-1] += piece
        self._cur_width += _line_width(piece)
        self._max_width = max(self._max_width, self._cur_width)

    def _drop_old_lines(self) -> int:
        """Drop the oldest lines beyond ``max_lines``; return how many."""
        excess = len(self._lines) - self.max_lines
        if excess <= 0:
            return 0
        del self._lines[:excess]
        return excess

    def _refresh(self, dropped: int) -> None:
        """Update the scroll range; keep the visible text when lines were dropped."""
        keep_y = max(0, self.delta.y - dropped)
        self.set_limit(self._max_width, len(self._lines))
        if dropped:
            self.scroll_to(self.delta.x, keep_y)

    # -- drawing -------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        w, h = self.bounds.width, self.bounds.height
        base = self.get_style("terminal")
        ctx.fill(Rect(0, 0, w, h), " ", base)
        for y in range(h):
            ri = self.delta.y + y
            if ri >= len(self._lines):
                break
            self._draw_line(ctx, y, self._lines[ri])

    def _draw_line(self, ctx: DrawContext, y: int, line: str) -> None:
        """Draw one content line at screen row ``y``, honouring horizontal delta."""
        w = self.bounds.width
        dx = self.delta.x
        style = self.get_style("terminal")
        col = 0
        for ch in line:
            cw = char_width(ch)
            if cw == 0:
                continue
            if col >= dx + w:
                return
            if col + cw <= dx:
                # This character lies entirely to the left of the window.
                col += cw
                continue
            x = col - dx
            if x < 0:
                # A wide character cut by the left edge: one blank cell.
                ctx.put(0, y, " ", style)
            elif x + cw <= w:
                ctx.put(x, y, ch, style)
            else:
                # A wide character starting in the last column: one blank cell.
                ctx.put(x, y, " ", style)
                return
            col += cw


class Terminal(TextDevice):
    """A :class:`TextDevice` that behaves like a video terminal.

    After :meth:`write` the view follows the tail when it was already at the
    bottom, and keeps its scroll position when the user has scrolled up.
    """

    def write(self, text: str) -> int:
        was_at_bottom = self._at_bottom()
        written = super().write(text)
        if written and was_at_bottom:
            self.scroll_to(self.delta.x, self._max_delta().y)
        return written

    def _at_bottom(self) -> bool:
        """True when the visible window is at the end of the buffer."""
        return self.delta.y >= self._max_delta().y


__all__ = ["TextDevice", "Terminal"]
