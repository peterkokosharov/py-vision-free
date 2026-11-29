# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The dialogs of the editor: find, replace, replace prompt, go to line.

Each dialog is a plain :class:`~py_vision_free.window.Dialog` built from the stock
widgets, with a small function that runs it modally and returns the answer (or
``None`` when it was cancelled), so the editor never touches the controls:

* :class:`FindDialog`: the search text (with a history button) and the two
  options "Case sensitive" and "Whole words only". An empty text is refused.
* :class:`ReplaceDialog`: the same plus the replacement text and the options
  "Prompt on replace" and "Replace all".
* :class:`ConfirmReplaceDialog`: "Replace this occurrence?" with Yes, No,
  Cancel and All. Turbo Vision's box has no "All"; here it replaces this match
  and every later one without asking again.
* :class:`GotoLineDialog`: one number, accepted only from 1 to the line count;
  a refused number shows a message and the dialog stays open.

The find and the replace text keep separate history ids (``FIND_HISTORY``,
``REPLACE_HISTORY``); the find line of the replace dialog shares the find id.
A search text is one line: the input lines turn pasted line breaks into
spaces, so a search can never cross a line end.
"""

from __future__ import annotations

from ..events import Command, Event
from ..geometry import Rect
from ..text import str_width
from ..validate import RangeValidator, RuleValidator
from ..widgets.button import Button
from ..widgets.cluster import CheckBoxes
from ..widgets.history import History, HistoryStore, default_store
from ..widgets.inputline import InputLine
from ..widgets.msgbox import message_box
from ..widgets.static import Label, StaticText
from ..window import Dialog

FIND_HISTORY = "editor.find"
REPLACE_HISTORY = "editor.replace"

CASE_SENSITIVE, WHOLE_WORDS, PROMPT_ON_REPLACE, REPLACE_ALL = 0, 1, 2, 3

_LINE_MAX = 255  # the longest text a history keeps (see widgets/history.py)
_WIDTH = 50


def _centered(program, width: int, height: int, avoid_row: int | None = None) -> Rect:
    """A rectangle centered on the screen. With ``avoid_row`` (a screen row the
    user must still see) the box moves to the top or bottom part of the screen,
    whichever is farther from that row."""
    sw, sh = program.screen.width, program.screen.height
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2)
    if avoid_row is not None and y <= avoid_row < y + height + 1:
        y = max(0, sh - height - 1) if avoid_row < sh // 2 else 1
    return Rect(x, y, x + width, y + height)


def _text_line(dlg: Dialog, label: str, y: int, text: str, history_id: str,
               store: HistoryStore, required: bool = False) -> InputLine:
    """A labelled input line with its history button, at row ``y + 1``."""
    line = InputLine(Rect(2, y + 1, _WIDTH - 6, y + 2), max_length=_LINE_MAX, text=text)
    if required:  # the OK button of the dialog refuses an empty text
        line.validator = RuleValidator(lambda t: bool(t))
    line.sel_anchor = 0 if text else None  # the offered text is selected: typing replaces it
    dlg.insert(Label(Rect(2, y, _WIDTH - 2, y + 1), label, line))
    dlg.insert(line)
    dlg.insert(History(Rect(_WIDTH - 6, y + 1, _WIDTH - 3, y + 2), line, history_id,
                       store=store))
    return line


def _ok_cancel(dlg: Dialog, y: int) -> None:
    dlg.insert(Button(Rect(_WIDTH // 2 - 11, y, _WIDTH // 2 - 1, y + 1), "O~K~",
                      Command.OK, default=True))
    dlg.insert(Button(Rect(_WIDTH // 2 + 1, y, _WIDTH // 2 + 11, y + 1), "Cancel",
                      Command.CANCEL))


class FindDialog(Dialog):
    """Search text and the case / whole-word options."""

    def __init__(self, bounds: Rect, text: str = "", case_sensitive: bool = False,
                 whole_words: bool = False, store: HistoryStore | None = None):
        super().__init__(bounds, "Find")
        store = store if store is not None else default_store()
        self.find = _text_line(self, "~F~ind:", 1, text, FIND_HISTORY, store, required=True)
        checked = ({CASE_SENSITIVE} if case_sensitive else set()) | (
            {WHOLE_WORDS} if whole_words else set())
        self.checks = CheckBoxes(Rect(2, 4, 30, 6),
                                  ["~C~ase sensitive", "~W~hole words only"], checked)
        self.insert(self.checks)
        _ok_cancel(self, 7)
        self.focus_child(self.find)

    @property
    def case_sensitive(self) -> bool:
        """Whether the "Case sensitive" box is checked."""
        return self.checks.is_checked(CASE_SENSITIVE)

    @property
    def whole_words(self) -> bool:
        """Whether the "Whole words only" box is checked."""
        return self.checks.is_checked(WHOLE_WORDS)


class ReplaceDialog(Dialog):
    """Search text, replacement text and the four options."""

    def __init__(self, bounds: Rect, text: str = "", replacement: str = "",
                 case_sensitive: bool = False, whole_words: bool = False,
                 prompt: bool = False, replace_all: bool = False,
                 store: HistoryStore | None = None):
        super().__init__(bounds, "Replace")
        store = store if store is not None else default_store()
        self.find = _text_line(self, "~F~ind:", 1, text, FIND_HISTORY, store, required=True)
        self.replacement = _text_line(self, "~R~eplace with:", 4, replacement,
                                      REPLACE_HISTORY, store)
        flags = (case_sensitive, whole_words, prompt, replace_all)
        self.checks = CheckBoxes(
            Rect(2, 7, 30, 11),
            ["~C~ase sensitive", "~W~hole words only", "~P~rompt on replace", "Replace ~a~ll"],
            {i for i, on in enumerate(flags) if on})
        self.insert(self.checks)
        _ok_cancel(self, 12)
        self.focus_child(self.find)

    def flag(self, index: int) -> bool:
        """Whether the check box at ``index`` is checked."""
        return self.checks.is_checked(index)


class ConfirmReplaceDialog(Dialog):
    """"Replace this occurrence?" Result: YES, NO, CANCEL or ALL."""

    def __init__(self, bounds: Rect):
        super().__init__(bounds, "Replace")
        self.default_command = Command.YES
        text = "Replace this occurrence?"
        self.insert(StaticText(Rect(2, 1, bounds.width - 2, 2), text, role="dialog.body"))
        x = 2
        for label, command in (("~Y~es", Command.YES), ("~N~o", Command.NO),
                               ("~C~ancel", Command.CANCEL), ("~A~ll", Command.ALL)):
            width = str_width(label.replace("~", "")) + 4
            self.insert(Button(Rect(x, 3, x + width, 4), label, command,
                               default=command == Command.YES))
            x += width + 1

    def handle_own_command(self, ev: Event) -> None:
        if ev.command == Command.ALL:
            self.end_modal(Command.ALL)
            ev.clear()
            return
        super().handle_own_command(ev)


class _LineNumber(RangeValidator):
    """A line number from 1 to the line count; a refusal tells the user why."""

    def __init__(self, count: int, program):
        super().__init__(1, count)
        self._program = program

    def error(self) -> None:
        message_box(self._program, f"The line number must be between 1 and {self.max}.",
                    "Go to line")


class GotoLineDialog(Dialog):
    """One line number, validated against the line count."""

    def __init__(self, bounds: Rect, current: int, count: int, program):
        super().__init__(bounds, "Go to line")
        self.line_number = InputLine(Rect(2, 2, _WIDTH - 2, 3), max_length=len(str(count)),
                                text=str(current), validator=_LineNumber(count, program))
        self.line_number.sel_anchor = 0
        self.insert(Label(Rect(2, 1, _WIDTH - 2, 2), f"~L~ine number (1..{count}):",
                          self.line_number))
        self.insert(self.line_number)
        _ok_cancel(self, 4)
        self.focus_child(self.line_number)


# -- running the dialogs --------------------------------------------------------

def find_dialog(program, text: str, case_sensitive: bool, whole_words: bool,
                store: HistoryStore | None = None) -> tuple[str, bool, bool] | None:
    """Ask what to find. Returns (text, case_sensitive, whole_words) or None."""
    dlg = FindDialog(_centered(program, _WIDTH, 10), text, case_sensitive, whole_words, store)
    if program.exec_view(dlg) != Command.OK:
        return None
    return dlg.find.data, dlg.case_sensitive, dlg.whole_words


def replace_dialog(program, text: str, replacement: str, case_sensitive: bool,
                   whole_words: bool, prompt: bool, replace_all: bool,
                   store: HistoryStore | None = None
                   ) -> tuple[str, str, bool, bool, bool, bool] | None:
    """Ask what to replace. Returns (find, replacement, case_sensitive,
    whole_words, prompt, replace_all) or None."""
    dlg = ReplaceDialog(_centered(program, _WIDTH, 15), text, replacement, case_sensitive,
                        whole_words, prompt, replace_all, store)
    if program.exec_view(dlg) != Command.OK:
        return None
    return (dlg.find.data, dlg.replacement.data, dlg.flag(CASE_SENSITIVE),
            dlg.flag(WHOLE_WORDS), dlg.flag(PROMPT_ON_REPLACE), dlg.flag(REPLACE_ALL))


def confirm_replace(program, avoid_row: int | None = None) -> int:
    """Ask "Replace this occurrence?"; returns YES, NO, CANCEL or ALL. The box
    stays clear of ``avoid_row`` (the screen row of the selected match)."""
    return program.exec_view(ConfirmReplaceDialog(_centered(program, 44, 6, avoid_row)))


def goto_line_dialog(program, current: int, count: int) -> int | None:
    """Ask for a line number from 1 to ``count``; None when cancelled."""
    dlg = GotoLineDialog(_centered(program, _WIDTH, 7), current, count, program)
    if program.exec_view(dlg) != Command.OK:
        return None
    return int(dlg.line_number.data)
