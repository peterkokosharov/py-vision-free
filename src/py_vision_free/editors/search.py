# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Find, replace and go to line for the :class:`~py_vision_free.editors.editor.Editor`.

This is a mixin so that ``editor.py`` stays about one idea (the buffer and its
keys). It uses the editor's own primitives (``_edit``, ``_changed``, the caret
and selection fields) and adds the search state and the commands.

How a search works (behaviour of Turbo Vision's ``TEditor::search``, own code):

* It starts at the caret and goes forward, line by line, and **stops at the end
  of the text: there is no wrap-around**. Nothing found gives a "not found"
  message and leaves the caret and selection alone.
* A match is selected with the caret *after* it, so "search again" continues
  behind the current match (matches never overlap) and Shift+Left would
  shorten it.
* "Whole words only" means the characters just before and just after the match
  are not letters, digits or ``_``, whatever the search text itself looks like.
* The search text is one line: a line break in it raises ``ValueError``, so a
  match never crosses a line end. Line endings, which are kept per line by the
  editor, are therefore never touched by a replace.

Replace: the editor replaces the selected match by the replacement text.
"Replace all" goes on from the caret to the end of the text (not from the top,
as in Turbo Vision), and the replacement is never scanned again. With "Prompt
on replace" each match is selected first and the user answers Yes, No, Cancel
or All. A replace all (with or without prompts) is one undo step; a single
replace is one step of its own. "Search again" repeats the last operation, a
replace if the last one was a replace (as Turbo Vision does).

Differences from Turbo Vision: a replace all that finds nothing says "not found"
too (Turbo Vision stays silent); a replacement that would push the text over
``max_length`` stops with a message instead of being cut; "All" in the prompt is
an addition.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..events import Command
from ..widgets.history import HistoryStore
from ..widgets.msgbox import message_box
from . import dialogs

if TYPE_CHECKING:
    from ..app import Program
    from ..geometry import Point

Match = tuple[int, int, int]  # row, start column, end column (character indexes)

NOT_FOUND = "Search string not found."
TOO_LONG = "The replacement would make the text too long."


def _one_line(text: str, what: str) -> str:
    if "\n" in text or "\r" in text:
        raise ValueError(f"the {what} must be a single line")
    return text


class SearchMixin:
    """Search state and the find / replace / go-to-line commands."""

    if TYPE_CHECKING:
        # What the Editor this mixin is combined with provides. Seen by the type
        # checker only: at run time the Editor's own definitions apply.
        lines: list[str]
        row: int
        col: int
        max_length: int | None
        delta: Point
        _lock: int
        _size: int
        _undo: tuple[list[str], list[str], int, int] | None
        _anchor: tuple[int, int] | None

        @property
        def selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None: ...
        def abs_origin(self) -> Point: ...
        def program(self) -> Program: ...
        def _edit(self, r0: int, c0: int, r1: int, c1: int, text: str) -> bool: ...
        def _go(self, row: int, col: int, extend: bool = False,
                keep_anchor: bool = False) -> None: ...
        def _changed(self) -> None: ...

    def _init_search(self) -> None:
        self.find_text = ""
        self.replace_text = ""
        self.case_sensitive = False
        self.whole_words = False
        self.prompt_on_replace = False
        self.replace_all = False
        self._do_replace = False  # was the last operation a replace?
        #: Where the dialogs keep their history (None: the process-wide store).
        self.history_store = None

    # -- the search itself ----------------------------------------------------

    def _compile(self) -> re.Pattern:
        if not self.find_text:
            raise ValueError("the search text is empty")  # it would match everywhere: a replace all never ends
        pattern = re.escape(_one_line(self.find_text, "search text"))
        if self.whole_words:
            pattern = r"(?<!\w)" + pattern + r"(?!\w)"
        return re.compile(pattern, 0 if self.case_sensitive else re.IGNORECASE)

    def _match_from_caret(self, rx: re.Pattern) -> Match | None:
        """The first match at or after the caret, or None. Only the part of the
        line from the caret on is searched, but the characters before it still
        count for the whole-word test."""
        for row in range(self.row, len(self.lines)):
            found = rx.search(self.lines[row], self.col if row == self.row else 0)
            if found is not None:
                return row, found.start(), found.end()
        return None

    def _select_match(self, match: Match, keep_run: bool = False) -> None:
        """Select a match (caret after it) and scroll it into view. A move
        normally ends the undo run; a replace all keeps its run going."""
        row, start, end = match
        run = self._undo
        self._anchor = (row, start)
        self._go(row, end, keep_anchor=True)
        if keep_run:
            self._undo = run

    def search(self, text: str, *, case_sensitive: bool = False,
               whole_words: bool = False) -> bool:
        """Remember ``text`` and the options and select the next match from the
        caret. False when there is none (nothing changes, no message). Raises
        ``ValueError`` for an empty text or one with a line break."""
        self.find_text = _one_line(text, "search text")
        self.case_sensitive = case_sensitive
        self.whole_words = whole_words
        self._do_replace = False
        return self._search_next()

    def _search_next(self) -> bool:
        match = self._match_from_caret(self._compile())
        if match is None:
            return False
        self._select_match(match)
        return True

    # -- replacing -------------------------------------------------------------

    def _replace_selection(self) -> bool:
        """Replace the selected match by ``replace_text``. False when the text
        would grow beyond ``max_length`` (the caller says so)."""
        selection = self.selection
        assert selection is not None  # the caller has just selected a match
        (r0, c0), (r1, c1) = selection
        text = _one_line(self.replace_text, "replacement text")
        grow = len(text) - (c1 - c0)
        if self.max_length is not None and self._size + grow > self.max_length:
            return False
        return self._edit(r0, c0, r1, c1, text)

    def _run_replace(self) -> None:
        """The replace loop of Turbo Vision's ``doSearchReplace``: find the next
        match, ask if wanted, replace, and go on only for a replace all."""
        rx = self._compile()
        loop, ask = self.replace_all, self.prompt_on_replace
        if loop:
            self._undo = None  # a fresh run: it must not merge with typing before it
        matched = full = False
        origin = (self.row, self.col)  # where an undo puts the caret back
        self._lock += 1
        try:
            while True:
                match = self._match_from_caret(rx)
                if match is None:
                    break
                matched = True
                self._select_match(match, keep_run=loop)
                if ask:
                    self._unlock_and_draw()
                    answer = dialogs.confirm_replace(self.program(), self._caret_screen_row())
                    self._lock += 1
                    if answer == Command.ALL:
                        ask = False
                    elif answer == Command.NO:
                        if loop:
                            continue
                        break
                    elif answer != Command.YES:
                        break  # Cancel, or a box that was closed some other way
                if not self._replace_selection():
                    full = True
                    break
                assert self._undo is not None  # the replace above pushed an undo step
                self._undo = (*self._undo[:2], *origin)
                if not loop:
                    break
        finally:
            self._lock -= 1
            self._changed()
        if full:
            self._say(TOO_LONG, "Replace")
        elif not matched:
            self._say(NOT_FOUND, "Replace")

    def _unlock_and_draw(self) -> None:
        self._lock -= 1
        self._changed()

    def _caret_screen_row(self) -> int:
        return self.abs_origin().y + self.row - self.delta.y

    def _say(self, text: str, title: str) -> None:
        prog = self.program()
        if prog is not None:
            message_box(prog, text, title)

    # -- the commands ------------------------------------------------------------

    def find(self) -> None:
        """Ask what to find (Ctrl+F) and select the first match."""
        prog = self.program()
        if prog is None:
            return
        answer = dialogs.find_dialog(prog, self.find_text, self.case_sensitive,
                                     self.whole_words, self._store())
        if answer is None:
            return
        self.find_text, self.case_sensitive, self.whole_words = answer
        self._do_replace = False
        self._find_and_say()

    def replace(self) -> None:
        """Ask what to replace (Ctrl+R) and do it."""
        prog = self.program()
        if prog is None:
            return
        answer = dialogs.replace_dialog(
            prog, self.find_text, self.replace_text, self.case_sensitive, self.whole_words,
            self.prompt_on_replace, self.replace_all, self._store())
        if answer is None:
            return
        (self.find_text, self.replace_text, self.case_sensitive, self.whole_words,
         self.prompt_on_replace, self.replace_all) = answer
        self._do_replace = True
        self._run_replace()

    def search_again(self) -> None:
        """Repeat the last find or replace from the caret (F3, Ctrl+L). With no
        earlier search the find dialog opens."""
        if not self.find_text:
            self.find()
        elif self._do_replace:
            self._run_replace()
        else:
            self._find_and_say()

    def _find_and_say(self) -> None:
        if not self._search_next():
            self._say(NOT_FOUND, "Find")

    def goto_line(self, line: int | None = None) -> None:
        """Put the caret at the start of ``line`` (1 is the first). Without an
        argument the go-to-line dialog asks for it (Ctrl+G). ``ValueError`` for a
        line outside the text."""
        if line is None:
            prog = self.program()
            if prog is None:
                return
            line = dialogs.goto_line_dialog(prog, self.row + 1, len(self.lines))
            if line is None:
                return
        if not 1 <= line <= len(self.lines):
            raise ValueError(f"the line must be between 1 and {len(self.lines)}")
        self._go(line - 1, 0)

    def _store(self) -> HistoryStore | None:
        return self.history_store

    def _handle_search_command(self, command: int) -> bool:
        """Run a find / replace / go-to-line command. True if it was one."""
        actions: dict[int, Callable[[], object]] = {
            Command.FIND: self.find, Command.REPLACE: self.replace,
            Command.SEARCH_AGAIN: self.search_again, Command.GOTO_LINE: self.goto_line}
        action = actions.get(command)
        if action is None:
            return False
        action()
        return True
