# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""Multi-line text field for forms (like an HTML ``<textarea>``).

A thin subclass of :class:`~py_vision_free.editors.editor.Editor`: the same buffer,
selection, clipboard, undo and drawing, with the form-friendly defaults of a text
area: no autoindent, ``Tab`` moves the focus to the next field instead of
inserting a tab, and a total ``max_length`` (65535 characters, a line break
counts as one) caps the text. ``v_bar`` and ``h_bar`` are the linked scroll bars
(``vscrollbar`` / ``hscrollbar`` are their deprecated names). ``value`` is the whole text with ``"\n"`` between lines. Colours use
the ``input`` theme roles.
"""

from __future__ import annotations

from .._compat import UNSET, renamed_arg, renamed_attr
from ..editors.editor import Editor
from ..geometry import Rect
from .scrollbar import ScrollBar


class Memo(Editor):
    """A multi-line form field: an :class:`Editor` with form defaults (see the module)."""

    accept_tab = False

    def __init__(self, bounds: Rect, text: str = "", max_length: int = 65535,
                 v_bar: ScrollBar | None = None, h_bar: ScrollBar | None = None, *,
                 vscrollbar: object = UNSET, hscrollbar: object = UNSET):
        owner = type(self).__name__
        v_bar = renamed_arg(owner, "vscrollbar", "v_bar", vscrollbar, v_bar)
        h_bar = renamed_arg(owner, "hscrollbar", "h_bar", hscrollbar, h_bar)
        super().__init__(bounds, h_bar, v_bar, None, text,
                         max_length=max_length, autoindent=False)

    vscrollbar = renamed_attr("Memo", "vscrollbar", "v_bar")
    hscrollbar = renamed_attr("Memo", "hscrollbar", "h_bar")

    def set_text(self, text: str) -> None:
        """Replace the text. Unlike :meth:`Editor.set_text` the caret stays where
        it was, clamped to the new text (a form re-fill must not throw the user
        back to the top)."""
        row, col = self.row, self.col
        super().set_text(text)
        self.row = min(row, len(self.lines) - 1)
        self.col = min(col, len(self.lines[self.row]))
        self._changed()
