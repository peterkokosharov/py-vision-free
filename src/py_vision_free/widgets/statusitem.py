# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The status-line item and the key-clash report (split from ``menu`` to keep both small)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .. import keys as _keys
from ..events import Mod, key_spec
from ..icons import expand_icons
from ..platform.keyprofile import norm_spec, spec_of
from ..platform.keytranslate import inverse_aliases

if TYPE_CHECKING:
    from .menu import MenuBar, StatusLine


_HOT = re.compile(r"~([^~]+)~ ?")


def _status_label(raw: str, key: str) -> str:
    """The text shown for a status item. ``"Exit"`` with key ``"Alt+X"`` is drawn ``"~<label>~ Exit"``
    with the key label of the active profile. The old form ``"~Alt-X~ Exit"`` (also after an icon) is
    migrated (replaced by the profile's label) when its ``~..~`` part spells the same key and the
    profile gives a different label; any other label is shown as given."""
    spec = norm_spec(key) if key else None
    if spec is None:
        return raw
    label = _keys.key_label(spec)
    found = _HOT.search(raw)
    if found is None:
        return f"~{label}~ {raw}" if label else raw
    if norm_spec(found.group(1)) != spec:
        return raw
    if label == _keys.logical_label(spec):
        return raw  # the profile changes nothing: an old label stays exactly as its author wrote it
    shown = f"~{label}~ " if label else ""
    return raw[:found.start()] + shown + raw[found.end():]


class StatusItem:
    """One status-line hint: a label, the key that fires it (e.g. ``"Alt+X"``) and its command.

    The label is written without the key (``StatusItem("Exit", "Alt+X", Command.QUIT)``); the key is
    shown as the active key profile names it (``"~Alt+X~ Exit"``, ``"~Esc 0~ Menu"``). The old form
    ``"~Alt-X~ Exit"`` still works and is shown the same way."""

    def __init__(self, label: str, key: str, command: int):
        self.raw_label = expand_icons(label)
        self.key = key
        self.key_name, self.key_mods = key_spec(key) if key else ("", Mod.NONE)
        self.command = command
        if key:
            _keys.register_command_key(command, key)

    @property
    def label(self) -> str:
        """The text drawn, with the key label of the active profile."""
        return _status_label(self.raw_label, self.key)

    @label.setter
    def label(self, value: str) -> None:
        self.raw_label = expand_icons(value)


def key_conflicts(menu_bar: MenuBar, status_line: StatusLine) -> list[str]:
    """The status-line keys that the menu bar takes first, one line of text each.

    The menu bar pre-processes Alt+letter for its top-level titles before the
    focused view and the status line see the key (see ``docs/KEYS.md``), so a
    status item on ``Alt+C`` never fires when a title is ``~C~hat``. An empty
    list means no clash. Also reported: a status key that the active key profile turns into another
    key before the item sees it (an alias such as ``Ctrl+W`` for ``Alt+F3``)."""
    titles = {sm.hotkey: sm.display for sm in menu_bar.submenus if sm.hotkey is not None}
    found = []
    for item in status_line.items:
        if item.key_mods & Mod.ALT and item.key_name in titles:
            found.append(f"Alt+{item.key_name}: the menu {titles[item.key_name]!r} takes it "
                         f"before the status item {item.label!r}")
    turned = inverse_aliases(_keys.active_profile())
    for item in status_line.items:
        spec = spec_of(item.key_name, item.key_mods) if item.key_name else ""
        if spec in turned and turned[spec] != spec:
            found.append(f"{spec}: the key profile turns it into {turned[spec]} before the "
                         f"status item {item.label!r}")
    return found
