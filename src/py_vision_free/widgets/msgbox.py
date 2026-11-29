# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Modal message boxes, the input box, and the permission box.

Permission prompts (a question whose Yes grants something) must use
``build_permission_box`` (or ``ask_permission``, which runs it and returns a
bool): Deny is the first button and has the focus, no button is the default,
and keys and clicks are ignored for ``PERMISSION_GRACE_MS`` (400 ms) after it
opens. When the prompt is asked from a worker thread, pass
``default=PERMISSION_DENY`` to ``Program.ask_from_thread``; treat every result
other than ``PERMISSION_ALLOW`` (Esc gives ``Command.CANCEL``) as a refusal.

Keys in a permission box, after the grace window:

- Enter presses the *focused* button: Deny when the box opens, Allow only after
  Tab (or a click) moved the focus there. Because no button is the default,
  Enter never means Allow by itself;
- Space presses the focused button too; the hotkeys (Alt+D, Alt+A) press their
  button wherever the focus is; Esc cancels (a refusal).

Headless tests: the grace runs on the program clock, so a key fed right away is
dropped. Install ``py_vision_free.testing.FakeClock`` as ``program.clock`` and put
``clock.past_grace()`` in the ``feed_script`` before the answer key, or build
the box with ``input_grace_ms=0``.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..events import Command
from ..geometry import Rect
from ..text import parse_hotkey, str_width
from ..window import PERMISSION_GRACE_MS, Dialog
from .button import Button
from .inputline import InputLine
from .static import Label, StaticText

OK = [("O~K~", Command.OK)]
OK_CANCEL = [("O~K~", Command.OK), ("~C~ancel", Command.CANCEL)]
YES_NO = [("~Y~es", Command.YES), ("~N~o", Command.NO)]
PERMISSION_DENY = Command.NO
PERMISSION_ALLOW = Command.YES
PERMISSION_BUTTONS = [("~D~eny", PERMISSION_DENY), ("~A~llow", PERMISSION_ALLOW)]


def build_message_box(screen_w: int, screen_h: int, text: str, title: str,
                      buttons: Sequence[tuple[str, int]], *, default: bool = True,
                      input_grace_ms: int = 0) -> Dialog:
    """Build (but do not run) a message-box dialog. Useful for snapshot tests.

    ``default=False``: no button is the default and Enter fires only the
    focused button (the first one, so put the safe answer first).
    ``input_grace_ms``: see :class:`~py_vision_free.window.Dialog`."""
    lines = text.split("\n")
    text_w = max((str_width(line) for line in lines), default=0)
    btn_labels = [parse_hotkey(b[0])[0] for b in buttons]
    btn_w = sum(str_width(lbl) + 4 for lbl in btn_labels) + 2
    width = max(text_w + 6, btn_w + 4, str_width(title) + 6, 24)
    width = min(width, screen_w)
    height = len(lines) + 6
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    dlg = Dialog(Rect(x, y, x + width, y + height), title, input_grace_ms=input_grace_ms,
                 default_command=Command.OK if default else None)

    for i, line in enumerate(lines):
        dlg.insert(StaticText(Rect(2, 1 + i, width - 2, 2 + i), line, role="dialog.body"))

    # Lay the buttons out centred on the second-to-last row.
    total = sum(str_width(lbl) + 4 for lbl in btn_labels) + (len(buttons) - 1)
    bx = max(2, (width - total) // 2)
    by = height - 2
    for (label, command), disp in zip(buttons, btn_labels, strict=False):
        bw = str_width(disp) + 4
        dlg.insert(Button(Rect(bx, by, bx + bw, by + 1), label, command,
                          default=default and command in (Command.OK, Command.YES)))
        bx += bw + 1
    return dlg


def build_permission_box(screen_w: int, screen_h: int, text: str,
                         title: str = "Permission",
                         buttons: Sequence[tuple[str, int]] = PERMISSION_BUTTONS, *,
                         input_grace_ms: int = PERMISSION_GRACE_MS) -> Dialog:
    """Build the standard permission prompt: Deny first and focused, no default
    button, ``input_grace_ms`` of input grace (``PERMISSION_GRACE_MS`` unless
    told otherwise; 0 turns it off, which only a test should do). Extra answers
    (Allow always, ...) go after Deny in ``buttons``."""
    if not buttons or buttons[0][1] != PERMISSION_DENY:
        raise ValueError("a permission box must start with the deny button")
    return build_message_box(screen_w, screen_h, text, title, buttons, default=False,
                             input_grace_ms=input_grace_ms)


def ask_permission(program, text: str, title: str = "Permission") -> bool:
    """Show the standard permission box modally; True only when Allow was pressed.
    Deny, Esc, a closed box or a headless run that ran out of input all give False."""
    dlg = build_permission_box(program.screen.width, program.screen.height, text, title)
    return program.exec_view(dlg) == PERMISSION_ALLOW


def message_box(program, text: str, title: str = "Message",
                buttons: Sequence[tuple[str, int]] | None = None, *, default: bool = True,
                input_grace_ms: int = 0) -> int:
    """Show a modal message box and return the command that closed it."""
    w, h = program.screen.width, program.screen.height
    dlg = build_message_box(w, h, text, title, buttons or OK, default=default,
                            input_grace_ms=input_grace_ms)
    return program.exec_view(dlg)


# Turbo Vision message-box flags (msgbox.h values).
MF_WARNING = 0x0000
MF_ERROR = 0x0001
MF_INFORMATION = 0x0002
MF_CONFIRMATION = 0x0003
MF_YES_BUTTON = 0x0100
MF_NO_BUTTON = 0x0200
MF_OK_BUTTON = 0x0400
MF_CANCEL_BUTTON = 0x0800

_FLAG_TITLES = ("Warning", "Error", "Information", "Confirm")
_FLAG_BUTTONS = (
    (MF_YES_BUTTON, "~Y~es", Command.YES),
    (MF_NO_BUTTON, "~N~o", Command.NO),
    (MF_OK_BUTTON, "O~K~", Command.OK),
    (MF_CANCEL_BUTTON, "~C~ancel", Command.CANCEL),
)


def build_message_box_flags(screen_w: int, screen_h: int, text: str, flags: int) -> Dialog:
    """Build (but do not run) a message box from ``MF_*`` flags.

    The title comes from the low two bits; buttons come from bits 8-11 in the
    order Yes, No, OK, Cancel. Enter fires the first button.
    """
    title = _FLAG_TITLES[flags & 0x3]
    buttons = [(label, cmd) for bit, label, cmd in _FLAG_BUTTONS if flags & bit]
    dlg = build_message_box(screen_w, screen_h, text, title, buttons)
    # No buttons means no default command: Enter does nothing, Esc still cancels.
    dlg.default_command = buttons[0][1] if buttons else None
    return dlg


def message_box_flags(program, text: str, flags: int) -> int:
    """Show a modal message box described by ``MF_*`` flags; return its command."""
    dlg = build_message_box_flags(program.screen.width, program.screen.height, text, flags)
    return program.exec_view(dlg)


def input_box(program, title: str, label: str, default: str = "",
              max_length: int = 255) -> str | None:
    """Ask for one line of text. Returns the text on OK, ``None`` on Cancel."""
    sw, sh = program.screen.width, program.screen.height
    label_w = str_width(parse_hotkey(label)[0])
    width = min(max(label_w + 6, str_width(title) + 6, 40), sw)
    height = 7
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2)
    dlg = Dialog(Rect(x, y, x + width, y + height), title)
    line = InputLine(Rect(2, 2, width - 2, 3), max_length=max_length, text=default)
    dlg.insert(Label(Rect(2, 1, width - 2, 2), label, line))
    dlg.insert(line)
    dlg.insert(Button(Rect(width // 2 - 11, 4, width // 2 - 1, 5), "O~K~",
                      Command.OK, default=True))
    dlg.insert(Button(Rect(width // 2 + 1, 4, width // 2 + 11, 5), "~C~ancel",
                      Command.CANCEL))
    result = program.exec_view(dlg)
    return line.data if result == Command.OK else None
