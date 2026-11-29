# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Editor: a multi-line text editor view on a :class:`Scroller`.

Text buffer. The text is a plain Python ``list`` of lines (no line break
inside a line). Reading a line for drawing is one index, an edit inside a line
rebuilds only that string, and a line split, join or block paste is one list
splice (a pointer move, linear in the number of lines but with a tiny
constant: 10,000 lines cost microseconds). The classic gap buffer of Turbo
Vision exists to make single-character inserts cheap in C; in Python it would
mean character-level loops everywhere and a line lookup that scans for breaks,
so it would be slower and harder to read. A rope or piece table would pay off
only for files far beyond what a terminal editor opens.

Line endings. The lines never contain a break; the ending after each line is kept
per line (``_ends``), so an editor never rewrites a user's file: a file with mixed
endings is saved byte for byte as loaded when unchanged. A break typed or pasted
into a line gets the ending of the line it splits; one added after the last line
gets ``eol``, the first ending found in the loaded text ("\\n" when there is
none). ``text`` joins lines and endings, ``value`` joins the lines with "\\n"
(the form value).

Keys (all through real key events; mods in brackets)::

  Left Right Up Down, Home End, PageUp PageDown      move; with Shift: select
  Ctrl+Left / Ctrl+Right                             word left / right
  Ctrl+Home / Ctrl+End                               start / end of the text
  Enter (autoindent), Tab (a tab character)          insert
  Backspace, Delete, Ctrl+Backspace/Alt+Backspace,
  Ctrl+Delete, Ctrl+Y                                delete char / word / line
  Insert                                             toggle overwrite mode
  Ctrl+C / Ctrl+Insert, Ctrl+X / Shift+Delete,
  Ctrl+V / Shift+Insert                              copy / cut / paste
  Ctrl+A                                             select all
  Ctrl+Z / Ctrl+U                                    undo
  Ctrl+F, Ctrl+R, F3 or Ctrl+L, Ctrl+G               find, replace, search again,
                                                     go to line (see search.py)
  mouse: click, drag (scrolls at the edges), Shift+click, double click selects
  a word, wheel scrolls.

Undo. One level, as in Turbo Vision (``TEditor::undo``): the action being
undone is the run of edits since the caret last moved. Turbo Vision counts the
inserted and deleted characters of the run; this port keeps a copy of the line
list taken when the run starts (a list copy is a pointer copy, and the strings
are shared), which gives the same result for any mix of typing, deletes, cuts
and pastes. A run ends when the caret moves to another place (keys, mouse),
when text is loaded, and by an undo; ``can_undo`` is then False. Undo leaves
the modified flag set (Turbo Vision does the same) and puts the caret where it
was when the run began. Difference: Turbo Vision selects the restored text, this
port does not.

Clipboard. Copy and cut go to ``Program.set_clipboard`` and paste reads
``Program.get_clipboard``, with the same filters as ``RichView``: the copied text loses
C0 controls except tab and newline, ESC, DEL, C1 controls and lone surrogates
(the clipboard is written to the terminal as an OSC 52 sequence), and a
selection above ``MAX_COPY_BYTES`` is not copied (``status`` says so). Pasted
text and bracketed-paste events are filtered the same way, ``\\r\\n`` and ``\\r``
become one line break, and the icon placeholder code points of the icon registry
become U+FFFD: an editor shows text, never icons. Typed characters pass the
same filter.

Display. A tab is drawn up to the next multiple of ``tab_size`` (default 8, as
in Turbo Vision); a wide character fills two cells; one cut by the left or right
edge of the view is drawn as a blank. The caret keeps its place on the screen
column when moving up or down (as in Turbo Vision, no memory of an earlier
longer column). Overwrite mode replaces characters, not cells.

Commands. When focused, the editor keeps ``Command.CUT``, ``COPY`` and ``CLEAR``
enabled only with a selection, ``PASTE`` only with text on the clipboard and
``UNDO`` only when there is something to undo; it answers those commands. When
it loses the focus it disables all five (the next focused editor sets them).

Find, replace and go to line live in ``search.py`` (a mixin of this class) and
``dialogs.py``; the commands ``FIND``, ``REPLACE``, ``SEARCH_AGAIN`` and
``GOTO_LINE`` reach the focused editor like the edit commands.

Deliberate differences from Turbo Vision: lines are a list, not a gap buffer;
the default line ending is LF; text loaded sets the caret to the start; the
horizontal limit only grows while editing (it is re-measured when text is
loaded); ``Tab`` inserts a tab unless ``accept_tab`` is False; Ctrl+Delete deletes
a word (Turbo Vision binds both Clear and word delete to it).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..events import Command, Event, EventKind, Mod
from ..geometry import Point, Rect
from ..screen import DrawContext
from ..text import char_width
from ..views import Option, State
from ..widgets.richview import _UNSAFE, MAX_COPY_BYTES, TOO_LARGE
from ..widgets.scrollbar import ScrollBar
from ..widgets.scroller import Scroller
from .indicator import Indicator
from .search import SearchMixin

if TYPE_CHECKING:
    from ..app import Program

Pos = tuple[int, int]

WHEEL_LINES = 3
EDIT_COMMANDS = (Command.CUT, Command.COPY, Command.PASTE, Command.UNDO, Command.CLEAR)
SEARCH_COMMANDS = (Command.FIND, Command.REPLACE, Command.SEARCH_AGAIN, Command.GOTO_LINE)

_PLACEHOLDERS = re.compile("[\U000f0000-\U000ffffd]")
_BREAKS = re.compile(r"\r\n|\r|\n")
_NAV_KEYS = frozenset({"Left", "Right", "Up", "Down", "Home", "End",
                       "PageUp", "PageDown", "PgUp", "PgDn"})


def has_placeholders(text: str) -> bool:
    """Does ``text`` hold icon placeholder code points? An editor cannot show
    them (``set_text`` would change them), so a file with them is refused."""
    return bool(_PLACEHOLDERS.search(text))


def clean_text(text: str) -> str:
    """Make outside text safe for the buffer: ``\\r\\n`` and ``\\r`` become
    ``\\n``, icon placeholders become U+FFFD, and C0 controls (except tab and
    newline), DEL, C1 controls and lone surrogates are dropped."""
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.isascii():
        text = _PLACEHOLDERS.sub("\ufffd", text)
    return _UNSAFE.sub("", text)


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class Editor(SearchMixin, Scroller):
    """A multi-line text editor view: buffer, caret, selection, clipboard, undo, search and
    replace, optional scroll bars and position indicator."""

    #: Does the Tab key insert a tab character? (False: it moves the focus.)
    accept_tab = True

    def __init__(self, bounds: Rect, h_bar: ScrollBar | None = None,
                 v_bar: ScrollBar | None = None, indicator: Indicator | None = None,
                 text: str = "", *, max_length: int | None = None, tab_size: int = 8,
                 autoindent: bool = True):
        super().__init__(bounds, h_bar, v_bar)
        self.options |= Option.FIRST_CLICK
        self.indicator = indicator
        self.max_length = max_length  # characters incl. one per line break; None = no cap
        self.tab_size = max(1, tab_size)
        self.autoindent = autoindent
        self.overwrite = False
        self.status = ""  # last problem worth showing (a copy that was too large)
        self.lines: list[str] = [""]
        self.row = 0
        self.col = 0
        self.eol = "\n"
        self._anchor: Pos | None = None
        self._modified = False
        self._undo: tuple[list[str], list[str], int, int] | None = None
        self._ends: list[str] = []  # ending after line i (one fewer than lines)
        self._size = 0  # characters, counting one per line break
        self._max_w = 0  # widest line in cells (grows while editing)
        self._dragging = False
        self._lock = 0  # > 0: a long operation is running, redraw only at its end
        self._init_search()
        self._refresh = self._refresh_commands  # one stable callable for idle_handlers
        self._registered: Program | None = None  # the Program whose idle handlers hold _refresh
        self.cursor: Point | None = None
        self.set_text(text)

    # -- text in and out ----------------------------------------------------

    def set_text(self, text: str) -> None:
        """Replace the whole text. The caret goes to the start, the selection and
        the undo are dropped and the text counts as unmodified. The line ending
        of the text is remembered in ``eol``."""
        if not text.isascii():
            text = _PLACEHOLDERS.sub("\ufffd", text)
        if "\r" in text:
            found = _BREAKS.search(text)
            self.eol = found.group() if found else "\n"
            self.lines = _BREAKS.split(text)
            self._ends = _BREAKS.findall(text)
        else:
            self.eol = "\n"
            self.lines = text.split("\n")
            self._ends = ["\n"] * (len(self.lines) - 1)
        self.row = self.col = 0
        self._anchor = None
        self._undo = None
        self._modified = False
        self._measure()
        if self.max_length is not None and self._size > self.max_length:
            self._cap_loaded_text(self.max_length)
        self.set_limit(self._max_w + 1, len(self.lines))
        self.scroll_to(0, 0)
        self._changed()

    def _cap_loaded_text(self, cap: int) -> None:
        """Cut a loaded text to ``cap`` characters (a line break counts one), as
        typing is capped in ``_edit``; loading must not be a way around it."""
        lines: list[str] = []
        ends: list[str] = []
        used = 0
        for i, line in enumerate(self.lines):
            room = cap - used
            if len(line) > room:
                lines.append(line[:room])
                break
            lines.append(line)
            used += len(line)
            if i + 1 == len(self.lines):
                break
            if used + 1 > cap:
                break  # no room for the break: the text ends on this line
            ends.append(self._ends[i])
            used += 1
        self.lines, self._ends = lines, ends[:len(lines) - 1]
        self._measure()

    @property
    def value(self) -> str:
        """The text with ``"\\n"`` between lines (the form value)."""
        return "\n".join(self.lines)

    @value.setter
    def value(self, text: str) -> None:
        self.set_text(text)

    @property
    def text(self) -> str:
        """The text with the buffer's own line ending between lines."""
        out = []
        for line, end in zip(self.lines, [*self._ends, ""], strict=False):
            out.append(line)
            out.append(end)
        return "".join(out)

    @property
    def modified(self) -> bool:
        """True when the text has changed since it was last saved or marked clean."""
        return self._modified

    @modified.setter
    def modified(self, flag: bool) -> None:
        self._modified = bool(flag)
        self._sync_indicator()
        self.draw_view()

    @property
    def top(self) -> int:
        """The first visible line."""
        return self.delta.y

    @property
    def left(self) -> int:
        """The first visible screen column."""
        return self.delta.x

    @property
    def can_undo(self) -> bool:
        """True when there is an edit that ``undo`` can revert."""
        return self._undo is not None

    def _measure(self) -> None:
        self._size = sum(map(len, self.lines)) + len(self.lines) - 1
        self._max_w = max(map(self._line_width, self.lines), default=0)

    # -- columns ------------------------------------------------------------

    def _line_width(self, line: str) -> int:
        return self._vcol(line, len(line))

    def _vcol(self, line: str, idx: int) -> int:
        """Screen column of character ``idx`` of ``line`` (tabs and wide
        characters expanded)."""
        seg = line[:idx]
        if seg.isascii() and "\t" not in seg:
            return len(seg)
        x = 0
        ts = self.tab_size
        for ch in seg:
            x += ts - x % ts if ch == "\t" else char_width(ch)
        return x

    def _index_at(self, line: str, target: int) -> int:
        """Index of the character whose cells contain screen column ``target``
        (``len(line)`` when the line ends before it)."""
        if line.isascii() and "\t" not in line:
            return min(max(target, 0), len(line))
        x = 0
        ts = self.tab_size
        for i, ch in enumerate(line):
            x += ts - x % ts if ch == "\t" else char_width(ch)
            if x > target:
                return i
        return len(line)

    # -- selection ----------------------------------------------------------

    @property
    def selection(self) -> tuple[Pos, Pos] | None:
        """The selected range as ordered ``(start, end)`` positions, or None if empty."""
        a, c = self._anchor, (self.row, self.col)
        if a is None or a == c:
            return None
        return (a, c) if a < c else (c, a)

    def selected_text(self) -> str:
        """The selected text with ``"\\n"`` between lines, without the characters
        the clipboard filter removes."""
        sel = self.selection
        if sel is None:
            return ""
        (r0, c0), (r1, c1) = sel
        if r0 == r1:
            part = self.lines[r0][c0:c1]
        else:
            part = "\n".join([self.lines[r0][c0:], *self.lines[r0 + 1:r1],
                              self.lines[r1][:c1]])
        return _UNSAFE.sub("", part)

    def select_all(self) -> None:
        """Select the whole text and move the cursor to its end."""
        last = len(self.lines) - 1
        self._anchor = (0, 0)
        self._go(last, len(self.lines[last]), keep_anchor=True)

    # -- the one editing primitive ------------------------------------------

    def _begin_run(self) -> None:
        if self._undo is None:
            self._undo = (self.lines[:], self._ends[:], self.row, self.col)

    def _edit(self, r0: int, c0: int, r1: int, c1: int, text: str) -> bool:
        """Replace the range ``(r0, c0)`` to ``(r1, c1)`` by ``text`` (clean,
        ``\\n`` breaks). The caret ends after the new text. Returns False when
        nothing changed (empty range and nothing to insert, or no room)."""
        lines = self.lines
        if r0 == r1:
            removed = c1 - c0
        else:
            removed = (len(lines[r0]) - c0 + 1 + sum(len(x) + 1 for x in lines[r0 + 1:r1])
                       + c1)
        if self.max_length is not None:
            room = self.max_length - (self._size - removed)
            if room < len(text):
                text = text[:max(0, room)]
        if removed == 0 and not text:
            return False
        self._begin_run()
        head, tail = lines[r0][:c0], lines[r1][c1:]
        parts = text.split("\n")
        if len(parts) == 1:
            new = [head + text + tail]
            end = (r0, c0 + len(text))
        else:
            new = [head + parts[0], *parts[1:-1], parts[-1] + tail]
            end = (r0 + len(parts) - 1, len(parts[-1]))
        lines[r0:r1 + 1] = new
        if r1 > r0 or len(new) > 1:
            brk = self._ends[r0] if r0 < len(self._ends) else self.eol
            self._ends[r0:r1] = [brk] * (len(new) - 1)
        self._size += len(text) - removed
        if len(new) == 1:
            self._max_w = max(self._max_w, self._line_width(new[0]))
        else:
            self._max_w = max(self._max_w, *map(self._line_width, new))
        self.row, self.col = end
        self._anchor = None
        self._modified = True
        self._changed()
        return True

    def _insert(self, text: str) -> None:
        """Insert clean text at the caret, replacing the selection."""
        sel = self.selection
        if sel is not None:
            (r0, c0), (r1, c1) = sel
        else:
            r0, c0, r1, c1 = self.row, self.col, self.row, self.col
        self._edit(r0, c0, r1, c1, text)

    def _delete_selection(self) -> bool:
        sel = self.selection
        if sel is None:
            return False
        (r0, c0), (r1, c1) = sel
        return self._edit(r0, c0, r1, c1, "")

    # -- editing actions -----------------------------------------------------

    def type_text(self, text: str) -> None:
        """Typed text: inserted, or in overwrite mode written over the characters
        at the caret (never over a line break)."""
        text = clean_text(text)
        if not text:
            return
        if self.overwrite and self.selection is None and "\n" not in text:
            end = min(self.col + len(text), len(self.lines[self.row]))
            self._edit(self.row, self.col, self.row, end, text)
        else:
            self._insert(text)

    def new_line(self) -> None:
        """Replace the selection with a line break; keep the indent if ``autoindent``."""
        sel = self.selection
        row, col = (sel[0] if sel is not None else (self.row, self.col))
        indent = ""
        if self.autoindent:
            prefix = self.lines[row][:col]
            indent = prefix[:len(prefix) - len(prefix.lstrip(" \t"))]
        self._insert("\n" + indent)

    def backspace(self) -> None:
        """Delete the selection, or the character before the cursor (joins lines at column 0)."""
        if self._delete_selection():
            return
        if self.col > 0:
            self._edit(self.row, self.col - 1, self.row, self.col, "")
        elif self.row > 0:
            self._edit(self.row - 1, len(self.lines[self.row - 1]), self.row, 0, "")

    def delete_char(self) -> None:
        """Delete the selection, or the character at the cursor (joins lines at line end)."""
        if self._delete_selection():
            return
        if self.col < len(self.lines[self.row]):
            self._edit(self.row, self.col, self.row, self.col + 1, "")
        elif self.row < len(self.lines) - 1:
            self._edit(self.row, self.col, self.row + 1, 0, "")

    def delete_word_right(self) -> None:
        """Delete the selection, or the text up to the start of the next word."""
        if self._delete_selection():
            return
        r, c = self._word_right()
        self._edit(self.row, self.col, r, c, "")

    def delete_word_left(self) -> None:
        """Delete the selection, or the text back to the start of the previous word."""
        if self._delete_selection():
            return
        r, c = self._word_left()
        self._edit(r, c, self.row, self.col, "")

    def delete_line(self) -> None:
        """Delete the current line (or empty it when it is the last one)."""
        if self.row < len(self.lines) - 1:
            self._edit(self.row, 0, self.row + 1, 0, "")
        else:
            self._edit(self.row, 0, self.row, len(self.lines[self.row]), "")

    # -- undo ----------------------------------------------------------------

    def undo(self) -> bool:
        """Revert the last edit. Returns False when there is nothing to undo."""
        if self._undo is None:
            return False
        self.lines, self._ends, self.row, self.col = self._undo
        self._undo = None
        self._anchor = None
        self._modified = True
        self._measure()
        self._changed()
        return True

    # -- clipboard -----------------------------------------------------------

    def copy(self) -> bool:
        """Put the selection on the clipboard. False when nothing is selected or
        the text is above ``MAX_COPY_BYTES`` (``status`` then says so)."""
        text = self.selected_text()
        prog = self.program()
        if not text or prog is None:
            return False
        if len(text.encode("utf-8", "replace")) > MAX_COPY_BYTES:
            self.status = TOO_LARGE
            return False
        self.status = ""
        prog.set_clipboard(text)
        self._update_commands()
        return True

    def cut(self) -> bool:
        """Copy the selection to the clipboard and delete it. False when nothing was copied."""
        if not self.copy():
            return False
        self._delete_selection()
        return True

    def clear(self) -> None:
        """Delete the selection without touching the clipboard."""
        self._delete_selection()

    def paste(self) -> None:
        """Insert the clipboard text at the cursor, replacing the selection."""
        prog = self.program()
        getter = getattr(prog, "get_clipboard", None)
        if getter is not None:
            text = clean_text(getter() or "")
            if text:
                self._insert(text)

    # -- caret movement ------------------------------------------------------

    def _go(self, row: int, col: int, extend: bool = False, keep_anchor: bool = False) -> None:
        """Move the caret. With ``extend`` the selection grows from where the
        caret was; without it the selection is dropped. A move to another place
        ends the undo run."""
        old = (self.row, self.col)
        if not keep_anchor:
            if extend:
                if self._anchor is None:
                    self._anchor = old
            else:
                self._anchor = None
        self.row, self.col = row, col
        if (row, col) != old:
            self._undo = None
        self._changed()

    def _word_left(self) -> Pos:
        r, c = self.row, self.col
        if c == 0:
            return (r - 1, len(self.lines[r - 1])) if r > 0 else (0, 0)
        line = self.lines[r]
        i = c
        while i > 0 and not _is_word(line[i - 1]):
            i -= 1
        while i > 0 and _is_word(line[i - 1]):
            i -= 1
        return (r, i)

    def _word_right(self) -> Pos:
        r, c = self.row, self.col
        line = self.lines[r]
        n = len(line)
        if c >= n:
            return (r + 1, 0) if r < len(self.lines) - 1 else (r, c)
        i = c
        if _is_word(line[i]):
            while i < n and _is_word(line[i]):
                i += 1
        while i < n and not _is_word(line[i]):
            i += 1
        return (r, i)

    def _move_key(self, key: str, ctrl: bool, extend: bool) -> bool:
        row, col, lines = self.row, self.col, self.lines
        page = max(1, self.bounds.height - 1)
        if key == "Left":
            if ctrl:
                target = self._word_left()
            elif col > 0:
                target = (row, col - 1)
            else:
                target = (row - 1, len(lines[row - 1])) if row > 0 else (0, 0)
        elif key == "Right":
            if ctrl:
                target = self._word_right()
            elif col < len(lines[row]):
                target = (row, col + 1)
            else:
                target = (row + 1, 0) if row < len(lines) - 1 else (row, col)
        elif key == "Home":
            target = (0, 0) if ctrl else (row, 0)
        elif key == "End":
            last = len(lines) - 1
            target = (last, len(lines[last])) if ctrl else (row, len(lines[row]))
        elif ctrl:
            return False
        else:
            step = {"Up": -1, "Down": 1, "PageUp": -page, "PgUp": -page,
                    "PageDown": page, "PgDn": page}[key]
            nr = max(0, min(len(lines) - 1, row + step))
            vc = self._vcol(lines[row], col)
            target = (nr, self._index_at(lines[nr], vc))
        self._go(target[0], target[1], extend=extend)
        return True

    # -- view upkeep -----------------------------------------------------------

    def _changed(self) -> None:
        """After any change of text, caret or selection: fit the scroll limits,
        keep the caret visible, update indicator and commands, redraw."""
        if self._lock:
            return
        limit_x, limit_y = self._max_w + 1, len(self.lines)
        if (limit_x, limit_y) != (self.limit.x, self.limit.y):
            self.set_limit(limit_x, limit_y)
        self._reveal()
        self._sync_indicator()
        self._update_commands()
        self.draw_view()

    def _reveal(self) -> None:
        h, w = max(1, self.bounds.height), max(1, self.bounds.width)
        y, x = self.delta.y, self.delta.x
        if self.row < y:
            y = self.row
        elif self.row >= y + h:
            y = self.row - h + 1
        vc = self._vcol(self.lines[self.row], self.col)
        if vc < x:
            x = vc
        elif vc >= x + w:
            x = vc - w + 1
        if (x, y) != (self.delta.x, self.delta.y):
            self.scroll_to(x, y)

    def _sync_indicator(self) -> None:
        if self.indicator is not None:
            self.indicator.set_value(self.row + 1,
                                     self._vcol(self.lines[self.row], self.col) + 1,
                                     self._modified)

    def _update_commands(self) -> None:
        prog = self.program()
        if prog is None or not hasattr(prog, "enable_commands"):
            return
        if not self.state & State.FOCUSED:
            return
        sel = self.selection is not None
        clip = bool(getattr(prog, "get_clipboard", lambda: "")())
        for cmd, on in ((Command.CUT, sel), (Command.COPY, sel), (Command.CLEAR, sel),
                        (Command.PASTE, clip), (Command.UNDO, self._undo is not None)):
            (prog.enable_commands if on else prog.disable_commands)([cmd])

    def set_state(self, flag: State, on: bool) -> None:
        """Set or clear a state flag; on focus changes register or drop the editor commands."""
        super().set_state(flag, on)
        if not flag & State.FOCUSED:
            return
        prog = self.program()
        if prog is None or not hasattr(prog, "disable_commands"):
            return
        if on:
            # The clipboard can change under us (another view copied), so the
            # commands are also refreshed at every idle turn while focused.
            if self._refresh not in prog.idle_handlers:
                prog.idle_handlers.append(self._refresh)
            self._registered = prog
            self._update_commands()
        else:
            self._stop_refresh(prog)
            self._registered = None
            prog.disable_commands(EDIT_COMMANDS)

    def _stop_refresh(self, prog) -> None:
        if self._refresh in prog.idle_handlers:
            prog.idle_handlers.remove(self._refresh)

    def _refresh_commands(self) -> None:
        reg = self._registered
        if reg is None:
            return
        if self.program() is not reg:
            # Cut off from the program (this view or a window holding it was
            # removed while focused: no focus-loss call reaches us). Stop and
            # take the editing commands away.
            self._stop_refresh(reg)
            self._registered = None
            reg.disable_commands(EDIT_COMMANDS)
        elif not self.state & State.FOCUSED:
            self._stop_refresh(reg)
            self._registered = None
        else:
            self._update_commands()

    # -- drawing ---------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        focused = bool(self.state & State.FOCUSED)
        base = self.get_style("input.focused" if focused else "input")
        chosen = self.get_style("input.selected")
        w, h = max(1, self.bounds.width), max(1, self.bounds.height)
        ctx.fill(Rect(0, 0, w, h), " ", base)
        sel = self.selection
        n = len(self.lines)
        for r in range(h):
            li = self.delta.y + r
            if li >= n:
                break
            sa = sb = 0
            brk = False
            if sel is not None and sel[0][0] <= li <= sel[1][0]:
                sa = sel[0][1] if li == sel[0][0] else 0
                sb = sel[1][1] if li == sel[1][0] else len(self.lines[li])
                brk = li < sel[1][0]
            self._draw_line(ctx, r, self.lines[li], sa, sb, brk, w, base, chosen)
        if focused:
            cy = self.row - self.delta.y
            cx = self._vcol(self.lines[self.row], self.col) - self.delta.x
            self.cursor = Point(cx, cy) if 0 <= cy < h and 0 <= cx < w else None
        else:
            self.cursor = None

    def _draw_line(self, ctx, r, line, sa, sb, brk, w, base, chosen) -> None:
        left = self.delta.x
        if line.isascii() and "\t" not in line:
            shown = line[left:left + w]
            lo, hi = max(sa - left, 0), max(sb - left, 0)
            if hi > lo:
                ctx.write_text(0, r, shown[:lo], base)
                ctx.write_text(lo, r, shown[lo:hi], chosen)
                ctx.write_text(hi, r, shown[hi:], base)
            else:
                ctx.write_text(0, r, shown, base)
            end = len(line)
        else:
            runs: list[list] = []  # [text, selected]
            x = 0
            ts = self.tab_size
            right = left + w
            for i, ch in enumerate(line):
                if x >= right:
                    break
                cw = ts - x % ts if ch == "\t" else char_width(ch)
                nx = x + cw
                if nx > left:
                    if x < left or nx > right or ch == "\t":
                        piece = " " * (min(nx, right) - max(x, left))
                    else:
                        piece = ch
                    selected = sa <= i < sb
                    if runs and runs[-1][1] == selected:
                        runs[-1][0] += piece
                    else:
                        runs.append([piece, selected])
                x = nx
            col = 0
            for text, selected in runs:
                col += ctx.write_text(col, r, text, chosen if selected else base)
            end = x
        if brk and left <= end < left + w:
            ctx.put(end - left, r, " ", chosen)

    # -- events ------------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        kind = ev.kind
        if kind == EventKind.KEY:
            if self._handle_key(ev):
                ev.clear()
                return  # handled here: the Scroller must not scroll as well
            super().handle_event(ev)
        elif kind == EventKind.PASTE:
            text = clean_text(ev.text)
            if text:
                self._insert(text)
            ev.clear()
        elif kind == EventKind.COMMAND:
            self._handle_command(ev)
        elif kind in (EventKind.MOUSE_DOWN, EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO,
                      EventKind.MOUSE_UP, EventKind.MOUSE_WHEEL):
            self._handle_mouse(ev)

    def _handle_command(self, ev: Event) -> None:
        if ev.command in SEARCH_COMMANDS:
            ev.clear()  # before the dialog runs: it must not be routed on afterwards
            self._handle_search_command(ev.command)
            return
        actions: dict[int, Callable[[], object]] = {
            Command.CUT: self.cut, Command.COPY: self.copy, Command.PASTE: self.paste,
            Command.UNDO: self.undo, Command.CLEAR: self.clear}
        action = actions.get(ev.command)
        if action is None:
            return
        if self.command_enabled(ev.command):
            action()
        ev.clear()

    def _handle_key(self, ev: Event) -> bool:
        key, mods = ev.key, ev.mods
        ctrl = bool(mods & Mod.CTRL)
        shift = bool(mods & Mod.SHIFT)
        alt = bool(mods & Mod.ALT)
        if key in _NAV_KEYS:
            if alt:
                return False
            return self._move_key(key, ctrl, shift)
        plain = not (ctrl or shift or alt)
        if key == "Insert":
            if plain:
                self.overwrite = not self.overwrite
            elif ctrl and not (shift or alt):
                self.copy()
            elif shift and not (ctrl or alt):
                self.paste()
            else:
                return False
            return True
        if key == "Delete":
            if plain:
                self.delete_char()
            elif shift and not (ctrl or alt):
                self.cut()
            elif ctrl and not (shift or alt):
                self.delete_word_right()
            else:
                return False
            return True
        if key == "Backspace":
            if plain or shift and not (ctrl or alt):
                self.backspace()
            elif (ctrl or alt) and not shift:
                self.delete_word_left()
            else:
                return False
            return True
        if key == "Enter":
            if plain or shift and not (ctrl or alt):
                self.new_line()
                return True
            return False
        if key == "F3" and plain:
            self.search_again()
            return True
        if key == "Tab":
            if plain and self.accept_tab:
                self._insert("\t")
                return True
            return False
        if ctrl and not alt and len(key) == 1:
            letter = key.upper()
            if letter == "A":
                self.select_all()
            elif letter == "C":
                self.copy()
            elif letter == "X":
                self.cut()
            elif letter == "V":
                self.paste()
            elif letter in ("Z", "U"):
                self.undo()
            elif letter == "Y":
                self.delete_line()
            elif letter == "F":
                self.find()
            elif letter == "R":
                self.replace()
            elif letter == "L":
                self.search_again()
            elif letter == "G":
                self.goto_line()
            else:
                return False
            return True
        if ev.text and not (ctrl or alt):
            self.type_text(ev.text)
            return True
        return False

    # -- mouse ---------------------------------------------------------------------

    def _pos_at(self, mx: int, my: int) -> Pos:
        """The text position under an absolute screen cell (outside the view too:
        the row is clamped to the text, the column follows the pointer)."""
        o = self.abs_origin()
        row = max(0, min(len(self.lines) - 1, self.delta.y + my - o.y))
        col = self._index_at(self.lines[row], mx - o.x + self.delta.x)
        return (row, col)

    def _select_word_at(self, row: int, col: int) -> None:
        line = self.lines[row]
        if not line:
            return
        i = min(col, len(line) - 1)
        word = _is_word(line[i])
        a = i
        while a > 0 and _is_word(line[a - 1]) == word:
            a -= 1
        b = i + 1
        while b < len(line) and _is_word(line[b]) == word:
            b += 1
        self._anchor = (row, a)
        self._go(row, b, keep_anchor=True)

    def _handle_mouse(self, ev: Event) -> None:
        if ev.kind == EventKind.MOUSE_WHEEL:
            if self.abs_bounds().contains(ev.mouse) and ev.wheel:
                step = -WHEEL_LINES if ev.wheel > 0 else WHEEL_LINES
                self.scroll_to(self.delta.x, self.delta.y + step)
                ev.clear()
            return
        if ev.kind == EventKind.MOUSE_DOWN:
            if not self.abs_bounds().contains(ev.mouse):
                return
            row, col = self._pos_at(ev.mouse.x, ev.mouse.y)
            if ev.double_click:
                self._select_word_at(row, col)
                self._dragging = False
            else:
                if ev.mods & Mod.SHIFT and self._anchor is None:
                    self._anchor = (self.row, self.col)
                elif not ev.mods & Mod.SHIFT:
                    self._anchor = (row, col)
                self._go(row, col, keep_anchor=True)
                self._dragging = True
            ev.clear()
            return
        if not self._dragging:
            return
        if ev.kind in (EventKind.MOUSE_MOVE, EventKind.MOUSE_AUTO):
            row, col = self._pos_at(ev.mouse.x, ev.mouse.y)
            o = self.abs_origin()
            # Past the top or bottom edge the caret goes one row beyond the
            # view, so the reveal scrolls by one row per event.
            if ev.mouse.y < o.y:
                row = max(0, self.delta.y - 1)
            elif ev.mouse.y >= o.y + self.bounds.height:
                row = min(len(self.lines) - 1, self.delta.y + self.bounds.height)
                col = self._index_at(self.lines[row], ev.mouse.x - o.x + self.delta.x)
            self._go(row, col, keep_anchor=True)
        else:  # MOUSE_UP
            self._dragging = False
        ev.clear()
