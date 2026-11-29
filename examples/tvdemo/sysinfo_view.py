# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""The System info dialog: the lines of ``sysinfo.summary_lines`` in a scrolling list.

Shared by tvdemo and hello. Only absolute imports, so hello can load this file by path
without importing the tvdemo package (see ``load_sibling``).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from py_vision_free.events import Command
from py_vision_free.geometry import Rect
from py_vision_free.widgets import Button, ListBox, ScrollBar, message_box
from py_vision_free.window import Dialog

# What a missing or broken sibling module raises while it is loaded.
LOAD_ERRORS = (OSError, ImportError, SyntaxError)


def load_sibling(name: str):
    """Import ``<name>.py`` from this folder by path (cached in ``sys.modules``).

    Raises one of :data:`LOAD_ERRORS` when the file is missing or does not load; a
    failed load is not cached, so a restored file works on the next call."""
    key = f"_tvdemo_{name}"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, Path(__file__).with_name(f"{name}.py"))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[key]
        raise
    return module


def show_load_error(program, name: str, exc: BaseException) -> int:
    """Tell the user that the demo module ``name`` could not be loaded (no crash)."""
    reason = getattr(exc, "strerror", None) or exc
    return message_box(program, f"Cannot load the demo module {name}.py:\n{reason}",
                       "System info")


def build_sysinfo_dialog(screen_w: int, screen_h: int, lines: list[str]) -> Dialog:
    """A dialog with ``lines`` in a list box (arrows, PgUp/PgDn, mouse wheel) and OK."""
    w, h = min(78, screen_w), min(22, screen_h)
    x, y = max(0, (screen_w - w) // 2), max(0, (screen_h - h) // 2)
    dlg = Dialog(Rect(x, y, x + w, y + h), "System info")
    bar = ScrollBar(Rect(w - 3, 1, w - 2, h - 4))
    box = ListBox(Rect(2, 1, w - 3, h - 4), lines, bar)
    dlg.insert(box)
    dlg.insert(bar)
    dlg.insert(Button(Rect(w // 2 - 5, h - 3, w // 2 + 5, h - 2), "O~K~", Command.OK,
                      default=True))
    dlg.focus_child(box)
    return dlg


def show_sysinfo(program, info: dict | None = None) -> int:
    """Collect the system information (or use ``info``) and show it modally.

    When ``sysinfo.py`` is missing or broken an error box is shown instead."""
    try:
        sysinfo = load_sibling("sysinfo")
    except LOAD_ERRORS as exc:
        return show_load_error(program, "sysinfo", exc)
    info = info if info is not None else sysinfo.sysinfo()
    dlg = build_sysinfo_dialog(program.screen.width, program.screen.height,
                               sysinfo.summary_lines(info))
    return program.exec_view(dlg)


def about_line() -> str:
    """``User: <name>  ·  OS: <os>`` for the About box (no slow hardware queries); a
    short note instead when ``sysinfo.py`` cannot be loaded."""
    try:
        sysinfo = load_sibling("sysinfo")
    except LOAD_ERRORS:
        return "(system information not available)"
    import os
    import platform

    info = {"user": sysinfo.user_name(os.environ), "os": sysinfo.os_label(platform.system())}
    return sysinfo.about_line(info)
