# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""PromptMemo: a Memo that behaves like a chat prompt.

Keys (configurable with ``send_keys`` and ``newline_keys``, each a tuple of
``(key name, Mod)`` pairs)::

    Enter                                    send the text
    Shift+Enter, Alt+Enter, Ctrl+Enter       insert a line break
    Up on the first row                      the previous (older) history entry
    Down on the last row                     the next entry; past the newest the draft

Shift+Enter and Ctrl+Enter reach the program only on terminals that report
them (Windows console, kitty / CSI-u); Alt+Enter (ESC CR) works everywhere.
Ctrl+J is not a default: VT terminals send it as a plain Enter.

Sending calls ``on_submit(text)`` and, when ``submit_command`` is set, emits
that command with the text as ``info``; the text goes into ``history`` (a
``HistoryStore``) under ``history_id`` and the field is cleared. Blank text is
not sent. Everywhere else the field is a normal :class:`Memo`.
"""

from __future__ import annotations

from collections.abc import Callable

from .._compat import UNSET, renamed_arg
from ..events import Event, EventKind, Mod
from ..geometry import Rect
from .history import HistoryStore
from .memo import Memo
from .scrollbar import ScrollBar

KeySpec = tuple[str, Mod]
DEFAULT_SEND_KEYS: tuple[KeySpec, ...] = (("Enter", Mod.NONE),)
DEFAULT_NEWLINE_KEYS: tuple[KeySpec, ...] = (("Enter", Mod.SHIFT), ("Enter", Mod.ALT),
                                             ("Enter", Mod.CTRL))


class PromptMemo(Memo):
    """A multi-line prompt: Enter sends, Shift/Alt/Ctrl+Enter break the line, Up/Down walk the
    history (see the module)."""

    def __init__(self, bounds: Rect, text: str = "", *,
                 on_submit: Callable[[str], None] | None = None, submit_command: int = 0,
                 history: HistoryStore | None = None, history_id: int | str = "prompt",
                 send_keys: tuple[KeySpec, ...] = DEFAULT_SEND_KEYS,
                 newline_keys: tuple[KeySpec, ...] = DEFAULT_NEWLINE_KEYS,
                 max_length: int = 65535, v_bar: ScrollBar | None = None,
                 vscrollbar: object = UNSET):
        v_bar = renamed_arg(type(self).__name__, "vscrollbar", "v_bar", vscrollbar, v_bar)
        super().__init__(bounds, text, max_length=max_length, v_bar=v_bar)
        self.on_submit = on_submit
        self.submit_command = submit_command
        self.history = history
        self.history_id = history_id
        self.send_keys = tuple(send_keys)
        self.newline_keys = tuple(newline_keys)
        self._hist_pos = -1  # -1: the draft; 0: the newest history entry
        self._draft = ""

    def submit(self) -> bool:
        """Send the text (see the module docstring). False when it is blank."""
        text = self.value
        if not text.strip():
            return False
        if self.history is not None:
            self.history.add(self.history_id, text)
        self._hist_pos = -1
        self._draft = ""
        self.set_text("")
        if self.on_submit is not None:
            self.on_submit(text)
        if self.submit_command:
            self.emit_command(self.submit_command, text)
        return True

    def recall(self, step: int) -> bool:
        """Show the history entry ``step`` away (+1 older, -1 newer); the draft
        comes back past the newest. False when there is nothing to move to on
        that side (the key then goes to the Memo)."""
        items = self.history.get(self.history_id) if self.history is not None else []
        new = self._hist_pos + step
        if not items or new < -1:
            return False
        if new >= len(items):
            return True  # at the oldest: stay
        if self._hist_pos == -1:
            self._draft = self.value
        self._hist_pos = new
        self.set_text(self._draft if new == -1 else items[new])
        self._go(len(self.lines) - 1, len(self.lines[-1]))
        return True

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            key = (ev.key, ev.mods)
            if key in self.send_keys:
                self.submit()
                ev.clear()
                return
            if key in self.newline_keys:
                self.new_line()
                ev.clear()
                return
            if ev.mods == Mod.NONE:
                if ev.key == "Up" and self.row == 0 and self.recall(1):
                    ev.clear()
                    return
                if ev.key == "Down" and self.row == len(self.lines) - 1 and self.recall(-1):
                    ev.clear()
                    return
        super().handle_event(ev)


__all__ = ["PromptMemo", "DEFAULT_SEND_KEYS", "DEFAULT_NEWLINE_KEYS"]
