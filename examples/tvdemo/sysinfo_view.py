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
from py_vision_free.widgets import Button, ListBox, ScrollBar
from py_vision_free.window import Dialog


def load_sibling(name: str):
    """Import ``<name>.py`` from this folder by path (cached in ``sys.modules``)."""
    key = f"_tvdemo_{name}"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, Path(__file__).with_name(f"{name}.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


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
    """Collect the system information (or use ``info``) and show it modally."""
    sysinfo = load_sibling("sysinfo")
    info = info if info is not None else sysinfo.sysinfo()
    dlg = build_sysinfo_dialog(program.screen.width, program.screen.height,
                               sysinfo.summary_lines(info))
    return program.exec_view(dlg)


def about_line() -> str:
    """``User: <name>  ·  OS: <os>`` for the About box (no slow hardware queries)."""
    sysinfo = load_sibling("sysinfo")
    import os
    import platform

    info = {"user": sysinfo.user_name(os.environ), "os": sysinfo.os_label(platform.system())}
    return sysinfo.about_line(info)
