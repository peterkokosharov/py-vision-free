# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The read-only Keys screen (``Command.KEYS``, ``show_keys(program)``).

It shows which key profile is active and why, the Esc-prefix hold, a table *command | TV key | press
here* built from the status line, the menus and the library's own keys, and the keys this terminal
grabs with the notes on how to free them. Everything is generated from the active profile, so it is
always the truth for the terminal in use. :func:`keys_report` returns the lines as plain text.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .. import keys
from ..events import Command, Event, EventKind, Mod
from ..geometry import Rect
from ..platform.keyprofile import norm_spec
from ..screen import DrawContext
from ..window import Dialog
from .scrollbar import ScrollBar
from .scroller import Scroller

if TYPE_CHECKING:
    from ..app import Program

_ENV_SHOWN = ("TERM", "TERM_PROGRAM", "WT_SESSION", "VTE_VERSION", "KONSOLE_VERSION", "TMUX", "STY",
              "SSH_TTY", "PYVISION_KEYS")


def _command_name(command: int) -> str:
    try:
        return Command(command).name.replace("_", " ").title()
    except ValueError:
        return f"Command {command}"


def collect_bindings(program: Program) -> list[tuple[str, str]]:
    """``(command name, logical key)`` for every key the program shows: status items, menu items
    with a key shortcut, then the library's own keys; each pair once, in that order."""
    found: list[tuple[str, str]] = []

    def add(name: str, logical: str) -> None:
        spec = norm_spec(logical)
        if spec and (name, spec) not in found:
            found.append((name, spec))

    line = program.status_line
    for d in getattr(line, "defs", []):
        for it in d.items:
            if it.key:
                add(_plain(it.raw_label, it.command), it.key)
    bar = program.menubar
    for sub in getattr(bar, "submenus", []):
        _walk_menu(sub.items, add)
    for command, logical in keys.LIBRARY_KEYS:
        add(_command_name(command), logical)
    return found


def _plain(label: str, command: int) -> str:
    if command in Command._value2member_map_:
        return _command_name(command)
    text = label.replace("~", "")
    return text.split(" ", 1)[1] if label.startswith("~") and " " in text else text


def _walk_menu(items, add) -> None:
    for it in items:
        if it.submenu is not None:
            _walk_menu(it.submenu.items, add)
        elif not it.is_separator and it.shortcut:
            name = _command_name(it.command) if it.command in Command._value2member_map_ \
                else it.display
            add(name, it.shortcut)


def _esc_text(hold: int) -> str:
    if not hold:
        return "off"
    return (f"a lone Esc waits {hold} ms for a digit (F1..F10) or a letter (Alt+letter); "
            "Esc Esc is one Esc")


def keys_report(program: Program) -> list[str]:
    """The text of the Keys screen, one string per line."""
    det = keys.active_detection()
    prof = det.profile
    overlays = f" + {', '.join(det.overlays)}" if det.overlays else ""
    env = ", ".join(f"{n}={os.environ[n]}" for n in _ENV_SHOWN if os.environ.get(n)) or "none set"
    hold = keys.esc_prefix_ms()
    lines = [
        f"Key profile: {det.base}{overlays}   (family {prof.family})",
        f"Chosen: {'; '.join(det.reasons) or det.source}",
        f"Environment: {env}",
        f"Esc fallback: {_esc_text(hold)}",
    ]
    if det.user_file:
        lines.append(f"User keys file: {det.user_file}")
    lines += ["", f"{'Command':<24}{'TV key':<12}Press here", "-" * 60]
    for name, logical in collect_bindings(program):
        press = " / ".join(keys.key_labels(logical)) or "(menu only)"
        lines.append(f"{name:<24}{logical:<12}{press}")
    grabbed = sorted(prof.grabs | keys.unavailable_keys())
    lines += ["", "Keys this terminal or window manager takes:",
              "  " + (", ".join(grabbed) if grabbed else "none known")]
    lines += [f"  Note: {n}" for n in prof.notes]
    return lines


class KeysView(Scroller):
    """The report text with scrolling."""

    def __init__(self, bounds: Rect, lines: list[str], h_bar: ScrollBar, v_bar: ScrollBar):
        super().__init__(bounds, h_bar, v_bar)
        self.lines = lines
        self.set_limit(max((len(s) for s in lines), default=0), len(lines))

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style("window")
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", style)
        for row in range(self.bounds.height):
            i = self.delta.y + row
            if i < len(self.lines):
                ctx.write_text(0, row, self.lines[i][self.delta.x:], style)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE and ev.key == "Enter":
            self.emit_command(Command.CANCEL)
            ev.clear()
            return
        super().handle_event(ev)


def show_keys(program: Program) -> None:
    """Open the Keys screen and run it modally (Esc or Enter closes it)."""
    lines = keys_report(program)
    dw, dh = program.desktop.bounds.width, program.desktop.bounds.height
    w, h = min(76, dw), min(max(8, len(lines) + 2), dh)
    x, y = (dw - w) // 2, (dh - h) // 2
    dlg = Dialog(Rect(x, y, x + w, y + h), "Keys")
    dlg.default_command = None
    v_bar = ScrollBar(Rect(w - 1, 1, w, h - 2), ScrollBar.VERTICAL)
    h_bar = ScrollBar(Rect(1, h - 1, w - 1, h), ScrollBar.HORIZONTAL)
    view = KeysView(Rect(1, 1, w - 1, h - 1), lines, h_bar, v_bar)
    for child in (v_bar, h_bar, view):
        dlg.insert(child)
    dlg.focus_child(view)
    program.exec_view(dlg)
