# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""py_vision_free - a small, standard-library text-UI toolkit.

Independent design inspired by Turbo Vision (see ``docs/DESIGN.md``); it is
not a translation of Borland-origin tvision code. The package provides the
screen buffer with diffing, the view/group model, windows and dialogs, the
event loop, cross-platform rendering and input, and the widgets.
"""

from __future__ import annotations

from . import keys
from .app import Application, Desktop, Program
from .commands import CMD_SCREEN_BASE, COMMAND_SET_CHANGED
from .events import (
    CMD_USER,
    Command,
    Event,
    EventKind,
    Mod,
    broadcast_event,
    command_event,
    key_event,
    key_spec,
    mouse_event,
    paste_event,
    resize_event,
)
from .geometry import Point, Rect
from .screen import Buffer, DrawContext, Screen
from .screens import ScreenSwitcher
from .theme import Style, Theme, get_theme
from .validate import (
    FilterValidator,
    LookupValidator,
    PXPictureValidator,
    RangeValidator,
    StringLookupValidator,
    Validator,
)
from .views import Group, Grow, Option, State, View
from .window import Dialog, Window

__version__ = "1.0.1"  # equal to pyproject.toml and the release tag (publish.yml checks)

__all__ = [
    "__version__", "keys",
    "Point", "Rect",
    "Style", "Theme", "get_theme",
    "Buffer", "DrawContext", "Screen",
    "Event", "EventKind", "Mod", "Command", "CMD_USER",
    "key_event", "command_event", "broadcast_event", "mouse_event",
    "paste_event", "resize_event", "key_spec",
    "View", "Group", "State", "Option", "Grow",
    "Window", "Dialog",
    "Program", "Application", "Desktop",
    "COMMAND_SET_CHANGED", "CMD_SCREEN_BASE", "ScreenSwitcher",
    "Validator", "FilterValidator", "RangeValidator", "LookupValidator",
    "StringLookupValidator", "PXPictureValidator",
]
