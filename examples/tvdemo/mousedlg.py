# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The mouse dialog: swap the buttons and set the double-click speed.

``MouseSettings`` holds the two choices. ``double_click_level`` runs from 0 (slowest, 800
ms between the two presses) to 9 (fastest, 260 ms); the default 6 is the library's own 440
ms. ``swap_buttons`` exchanges the left and right button bits of a mouse event.
``ask_mouse_settings`` shows the dialog and returns the new settings on OK, or None on
Cancel. The demo program applies the result: it swaps the buttons of every mouse event when
``reverse`` is set and copies the time into the program's ``DOUBLE_CLICK_TIME``.
"""

from __future__ import annotations

from dataclasses import dataclass

from py_vision_free.events import MB_LEFT, MB_RIGHT, Command
from py_vision_free.geometry import Rect
from py_vision_free.widgets import Button, CheckBoxes, Label, Spinner
from py_vision_free.window import Dialog

MAX_LEVEL = 9


@dataclass(frozen=True)
class MouseSettings:
    reverse: bool = False
    double_click_level: int = 6

    def __post_init__(self) -> None:
        if not 0 <= self.double_click_level <= MAX_LEVEL:
            raise ValueError("double_click_level must be 0 to 9")

    @property
    def double_click_ms(self) -> int:
        return 800 - 60 * self.double_click_level


def swap_buttons(buttons: int) -> int:
    """``buttons`` with the left and right bits exchanged (other bits stay)."""
    other = buttons & ~(MB_LEFT | MB_RIGHT)
    return other | (MB_RIGHT if buttons & MB_LEFT else 0) | (MB_LEFT if buttons & MB_RIGHT else 0)


def ask_mouse_settings(program, current: MouseSettings) -> MouseSettings | None:
    width, height = 46, 11
    sw, sh = program.screen.width, program.screen.height
    x, y = max(0, (sw - width) // 2), max(0, (sh - height) // 2)
    dlg = Dialog(Rect(x, y, x + width, y + height), "Mouse")
    reverse = CheckBoxes(Rect(3, 2, width - 3, 3), ["~R~everse the buttons"],
                         checked={0} if current.reverse else set())
    speed = Spinner(Rect(3, 5, 8, 6), value=current.double_click_level, minimum=0,
                    maximum=MAX_LEVEL)
    dlg.insert(reverse)
    dlg.insert(Label(Rect(3, 4, width - 3, 5), "Double-click ~s~peed, 0 slow to 9 fast", speed))
    dlg.insert(speed)
    dlg.insert(Button(Rect(width // 2 - 11, 8, width // 2 - 1, 9), "O~K~", Command.OK,
                      default=True))
    dlg.insert(Button(Rect(width // 2 + 1, 8, width // 2 + 11, 9), "~C~ancel", Command.CANCEL))
    if program.exec_view(dlg) != Command.OK:
        return None
    return MouseSettings(reverse=reverse.is_checked(0), double_click_level=int(speed.value))
