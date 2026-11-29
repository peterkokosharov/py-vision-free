# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The F-key multi-screen pattern: a few full-size screens, one shown at a time.

A :class:`ScreenSwitcher` owns one group per screen. An F-key from the keymap
shows its screen and hides the others; a hidden screen keeps its widgets, so
its focus and field contents are exactly as they were when it comes back. Each
screen may bring its own status-line items. Every screen has a command id
(:meth:`ScreenSwitcher.screen_command`); disabling it makes the F-key inert.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .commands import CMD_SCREEN_BASE
from .events import Event, EventKind, Mod, key_spec
from .geometry import Rect
from .screen import DrawContext
from .views import Group, Option, State

if TYPE_CHECKING:
    from .widgets.menu import StatusLine


class _Screen(Group):
    """One screen: a filled page with a title on its top row."""

    def __init__(self, bounds: Rect, title: str):
        super().__init__(bounds)
        self.title = title
        self.options |= Option.SELECTABLE

    def draw_background(self, ctx: DrawContext) -> None:
        body = self.get_style("window")
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", body)
        if self.title:
            ctx.write_text(1, 0, self.title, self.get_style("window.title"))


class ScreenSwitcher(Group):
    """Show one named screen at a time; F-keys from ``keymap`` switch.

    ``screens`` maps a name to ``{"title": str, "status_items": [StatusItem],
    "widgets": [View], "command": int}`` (all optional). ``keymap`` maps a key
    spec such as ``"F2"`` to a screen name; Alt+F1..F6 are reserved by many
    terminals and may not be bound. With ``esc_to_main`` Esc on any other
    screen returns to ``main_screen``. ``status_line`` (optional) is a
    :class:`StatusLine` that follows the active screen's items.
    """

    wants_global_keys = True  # the program offers keys when no modal view runs

    def __init__(self, bounds: Rect, screens: dict[str, dict],
                 keymap: dict[str, str] | None = None, main_screen: str | None = None,
                 esc_to_main: bool = False, status_line: StatusLine | None = None):
        super().__init__(bounds)
        if not screens:
            raise ValueError("a ScreenSwitcher needs at least one screen")
        self.main_screen = main_screen if main_screen is not None else next(iter(screens))
        if self.main_screen not in screens:
            raise ValueError(f"unknown main screen: {self.main_screen!r}")
        self.esc_to_main = esc_to_main
        self.status_line = status_line
        self.options |= Option.SELECTABLE

        self._keys: list[tuple[str, Mod, str]] = []
        for combo, name in (keymap or {}).items():
            key, mods = key_spec(combo)
            if mods & Mod.ALT and key in ("F1", "F2", "F3", "F4", "F5", "F6"):
                raise ValueError(f"Alt+F1..F6 must not be bound: {combo!r}")
            if name not in screens:
                raise ValueError(f"key {combo!r} maps to unknown screen {name!r}")
            self._keys.append((key, mods, name))

        self._groups: dict[str, _Screen] = {}
        self._status_items: dict[str, list] = {}
        self._commands: dict[str, int] = {}
        local = Rect(0, 0, bounds.width, bounds.height)
        for i, (name, spec) in enumerate(screens.items()):
            self._commands[name] = spec.get("command", CMD_SCREEN_BASE + i)
            self._status_items[name] = list(spec.get("status_items", []))
            group = _Screen(local, spec.get("title", name))
            if name != self.main_screen:
                group.state &= ~State.VISIBLE  # hidden screens are not selectable
            for widget in spec.get("widgets", []):
                group.insert(widget)
            self._groups[name] = group
            self.insert(group)
        self.active_screen = self.main_screen
        self.focus_child(self._groups[self.main_screen])
        if status_line is not None:
            status_line.set_items(self.active_status_items)

    # -- API ----------------------------------------------------------------

    @property
    def active_status_items(self) -> list:
        """The status-line items of the screen now shown."""
        return list(self._status_items[self.active_screen])

    def screen_command(self, name: str) -> int:
        """The command id that switches to screen ``name``."""
        return self._commands[name]

    def switch_to(self, name: str) -> bool:
        """Show screen ``name``. Inert (False) if its command is disabled."""
        if name not in self._groups:
            raise KeyError(name)
        if not self.command_enabled(self._commands[name]):
            return False
        if name != self.active_screen:
            old = self._groups[self.active_screen]
            new = self._groups[name]
            old.state &= ~State.VISIBLE  # its widgets and focus stay as they are
            new.state |= State.VISIBLE
            self.focus_child(new)
            self.active_screen = name
            self.draw_view()
        if self.status_line is not None:
            self.status_line.set_items(self.active_status_items)
        return True

    # -- events -------------------------------------------------------------

    def handle_global_key(self, ev: Event) -> None:
        """F-keys of the keymap and Esc-to-main; they fire only when no modal runs."""
        if ev.kind != EventKind.KEY:
            return
        for key, mods, name in self._keys:
            if ev.key == key and ev.mods == mods:
                if self.switch_to(name):
                    ev.clear()
                return  # a disabled screen's key is inert
        if (self.esc_to_main and ev.key == "Esc" and ev.mods == Mod.NONE
                and self.active_screen != self.main_screen):
            if self.switch_to(self.main_screen):
                ev.clear()

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            self.handle_global_key(ev)
            if ev.handled:
                return
        elif ev.kind == EventKind.COMMAND:
            for name, cmd in self._commands.items():
                if ev.command == cmd:
                    self.switch_to(name)
                    ev.clear()
                    return
        super().handle_event(ev)
