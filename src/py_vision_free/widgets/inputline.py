# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""Single-line text input with horizontal scrolling and a simple selection."""

from __future__ import annotations

from ..events import Command, Event, EventKind, Mod, broadcast_event
from ..geometry import Point, Rect
from ..screen import DrawContext
from ..text import cut_to_width, str_width
from ..validate import Validator
from ..views import Option, State, View


def _clean_paste(text: str) -> str:
    """Make pasted text safe for a single line: newline and TAB become a
    space; every other C0 control, DEL and C1 control is dropped."""
    out = []
    for ch in text:
        if ch in "\n\t":
            out.append(" ")
        elif ch < " " or "\x7f" <= ch <= "\x9f":
            continue
        else:
            out.append(ch)
    return "".join(out)


class InputLine(View):
    """A one-line text field with an optional validator, password mode and clipboard."""

    def __init__(self, bounds: Rect, max_length: int = 255, text: str = "",
                 password: bool = False, mask: str = "•",
                 validator: Validator | None = None):
        super().__init__(bounds)
        self.validator = validator
        self.data = text
        self.max_length = max_length
        self.password = password
        self.mask = mask
        self.cursor_pos = len(text)  # index into data (characters)
        self.first = 0  # first visible character index
        self.sel_anchor: int | None = None
        self.options |= Option.SELECTABLE | Option.FIRST_CLICK

    def __repr__(self) -> str:
        # Never leak the secret in a debug string or a traceback.
        if self.password:
            return f"{type(self).__name__}(password, length={len(self.data)})"
        return f"{type(self).__name__}(data={self.data!r})"

    def _shown(self) -> str:
        """The string as drawn: the real data, or a mask in password mode."""
        return self.mask * len(self.data) if self.password else self.data

    # -- helpers ------------------------------------------------------------

    def _width(self) -> int:
        return max(1, self.bounds.width)

    def _selection(self) -> tuple[int, int] | None:
        if self.sel_anchor is None or self.sel_anchor == self.cursor_pos:
            return None
        a, b = sorted((self.sel_anchor, self.cursor_pos))
        return a, b

    def selected_text(self) -> str:
        """The currently selected text, or "" if nothing is selected."""
        sel = self._selection()
        if sel is None:
            return ""
        return self.data[sel[0]:sel[1]]

    def _apply_edit(self, new_data: str, new_cursor: int, suppress_fill: bool = False) -> bool:
        """Adopt an edited text if the validator allows it; True if adopted.

        The validator may return a corrected text (e.g. auto-filled literals);
        the cursor then moves to the end when it was at the end.
        """
        if self.validator is not None:
            ok, text = self.validator.is_valid_input(new_data, suppress_fill)
            if not ok:
                return False
            if text != new_data and len(text) <= self.max_length:
                if new_cursor >= len(new_data):
                    new_cursor = len(text)
                new_data = text
        self.data = new_data
        self.cursor_pos = max(0, min(len(new_data), new_cursor))
        self.sel_anchor = None
        return True

    def _delete_selection(self, suppress_fill: bool = True) -> bool:
        """Delete the selection; True if there was one (even if refused)."""
        sel = self._selection()
        if sel is None:
            return False
        self._apply_edit(self.data[:sel[0]] + self.data[sel[1]:], sel[0], suppress_fill)
        return True

    def get_value(self) -> str:
        """Return the current text."""
        return self.data

    def set_value(self, value: str) -> None:
        """Replace the text, put the cursor at its end and clear the selection."""
        self.data = str(value)
        self.cursor_pos = len(self.data)
        self.sel_anchor = None
        self.first = 0  # a new text is shown from its start, not from the old scroll
        self._scroll_into_view()

    def history_text(self) -> str:
        """The text a History view may record ("" records nothing). A
        password line never offers its content."""
        return "" if self.password else self.data

    def accept_text(self, text: str) -> bool:
        """Replace the whole content by ``text`` (a recalled history entry),
        subject to the same limits as typing: the length limit and the
        validator. True if the text was adopted; a refusal changes nothing.
        The adopted text ends up selected, so typing replaces it."""
        if len(text) > self.max_length:
            return False
        if not self._apply_edit(text, len(text)):
            return False
        if self.data != text:
            return False  # a validator that rewrites the entry: not what was recalled
        self.sel_anchor = 0
        self.first = 0  # show the recalled text from its start
        self._scroll_into_view()
        self.draw_view()
        return True

    def set_state(self, flag: State, on: bool) -> None:
        """Set a state flag; losing focus tells the owner so histories can record the text."""
        had_focus = bool(self.state & State.FOCUSED)
        super().set_state(flag, on)
        if flag & State.FOCUSED and had_focus and not on and self.owner is not None:
            # Like TV's cmReleasedFocus: History views record the text now.
            self.owner.handle_event(broadcast_event(Command.RELEASED_FOCUS, self))

    def valid(self, command: int) -> bool:
        """Ask the validator whether the content is acceptable (not on Cancel)."""
        if self.validator is None or command == Command.CANCEL:
            return True
        return self.validator.validate(self.data)

    def _scroll_into_view(self) -> None:
        if self.cursor_pos < self.first:
            self.first = self.cursor_pos
        width = self._width()
        # Advance first until the caret is visible.
        while str_width(self.data[self.first:self.cursor_pos]) >= width:
            self.first += 1

    def insert(self, text: str) -> None:
        """Insert ``text`` at the cursor, replacing any selection, within the maximum length."""
        sel = self._selection()
        a, b = sel if sel else (self.cursor_pos, self.cursor_pos)
        base = self.data[:a] + self.data[b:]
        text = text[:max(0, self.max_length - len(base))]
        if not text and sel is None:
            return
        if self._apply_edit(base[:a] + text + base[a:], a + len(text)):
            self._scroll_into_view()
            self.draw_view()

    # -- drawing ------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        focused = bool(self.state & State.FOCUSED)
        base = self.get_style("input.focused" if focused else "input")
        sel_style = self.get_style("input.selected")
        width = self._width()
        ctx.fill(Rect(0, 0, width, 1), " ", base)

        shown = self._shown()
        visible = cut_to_width(shown[self.first:], width)
        sel = self._selection()
        col = 0
        for i, ch in enumerate(visible):
            idx = self.first + i
            style = sel_style if (sel and sel[0] <= idx < sel[1]) else base
            ctx.write_text(col, 0, ch, style)
            col += str_width(ch)

        if focused:
            caret = str_width(shown[self.first:self.cursor_pos])
            self.cursor = Point(min(caret, width - 1), 0)
        else:
            self.cursor = None

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.PASTE:
            self.insert(_clean_paste(ev.text))
            ev.clear()
            return
        if ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            ox = self.abs_origin().x
            target = ev.mouse.x - ox + self.first
            self.cursor_pos = max(0, min(len(self.data), target))
            self.sel_anchor = None
            self._scroll_into_view()
            ev.clear()
            return
        if ev.kind != EventKind.KEY:
            return
        shift = bool(ev.mods & Mod.SHIFT)
        if ev.mods & Mod.CTRL and ev.key in ("C", "V", "X"):
            self._clipboard_key(ev.key)
            ev.clear()
            return
        handled = True
        if ev.key == "Left" and ev.mods in (Mod.NONE, Mod.SHIFT):
            self._move(self.cursor_pos - 1, shift)
        elif ev.key == "Right" and ev.mods in (Mod.NONE, Mod.SHIFT):
            self._move(self.cursor_pos + 1, shift)
        elif ev.key == "Home":
            self._move(0, shift)
        elif ev.key == "End":
            self._move(len(self.data), shift)
        elif ev.key == "Backspace":
            if not self._delete_selection() and self.cursor_pos > 0:
                c = self.cursor_pos
                self._apply_edit(self.data[:c - 1] + self.data[c:], c - 1, True)
        elif ev.key == "Delete":
            if not self._delete_selection() and self.cursor_pos < len(self.data):
                c = self.cursor_pos
                self._apply_edit(self.data[:c] + self.data[c + 1:], c, True)
        elif ev.text and len(ev.text) >= 1 and not (ev.mods & (Mod.CTRL | Mod.ALT)) and ev.text >= " ":
            self.insert(ev.text)
        else:
            handled = False
        if handled:
            self._scroll_into_view()
            self.draw_view()
            ev.clear()

    def _move(self, new_pos: int, extend: bool) -> None:
        new_pos = max(0, min(len(self.data), new_pos))
        if extend:
            if self.sel_anchor is None:
                self.sel_anchor = self.cursor_pos
        else:
            self.sel_anchor = None
        self.cursor_pos = new_pos

    def _clipboard_key(self, key: str) -> None:
        prog = self.program()
        if self.password and key in ("C", "X"):
            # A password must never reach the clipboard; copy/cut are inert.
            # Paste stays allowed (e.g. from a password manager).
            return
        if key in ("C", "X"):
            text = self.selected_text() or self.data
            setter = getattr(prog, "set_clipboard", None)
            if setter is not None:
                setter(text)
            if key == "X":
                self._delete_selection()
                self.draw_view()
        elif key == "V":
            getter = getattr(prog, "get_clipboard", None)
            if getter is not None:
                self.insert(_clean_paste(getter() or ""))
