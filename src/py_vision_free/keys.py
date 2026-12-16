# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The keys the user presses, shown as labels: nothing in an application hard-codes them.

Applications bind the classic Turbo Vision key names (``"F1"``, ``"F10"``, ``"Alt+X"``) as *logical*
keys. This module knows the active key profile (:mod:`py_vision_free.platform.keyprofile`) and turns a
logical key or a command into what the user presses in this terminal::

    key_label("F1")                 # "F1" on Windows, "Esc 1" in a VTE terminal
    command_label(Command.QUIT)     # "Alt+X"
    StatusItem("Exit", "Alt+X", Command.QUIT)   # drawn as "~Alt+X~ Exit"

``key_label`` gives the first alias that the terminal does not grab; else the logical key when it is
usable; else ``Esc n`` for F1..F10; else ``""`` (the command is reachable by menu only). The profile
is chosen once per program (:func:`configure`); :func:`set_profile`, :func:`mark_unavailable` and
:func:`mark_available` change it later and broadcast ``Command.KEYS_CHANGED`` so the status line, the
menus and open help redraw. :func:`set_key_names` localises the words in a label. Standard library only.
"""

from __future__ import annotations

import os
import re
import weakref
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from .events import Command, Mod
from .platform.keyprofile import (
    BUILTIN,
    Detection,
    KeyProfile,
    detect,
    norm_spec,
    parse_spec,
    spec_of,
)

__all__ = [
    "LIBRARY_KEYS", "configure", "active_detection", "active_profile", "set_profile",
    "mark_available", "mark_unavailable", "unavailable_keys", "key_label", "key_labels", "logical_label",
    "command_label", "register_command_key", "set_key_names", "key_names", "take_keys_arg",
    "expand_placeholders", "revision", "add_listener", "default_command_for", "esc_prefix_ms",
    "env_esc_prefix_ms", "builtin_names", "command_keys", "clamp_esc_prefix",
    "DEFAULT_ESC_PREFIX_MS",
]

# The keys the library itself acts on, as (command, logical key). QUIT and CLOSE are defaults the
# program applies only when nothing else used the key (``Program(default_keys=False)`` opts out).
LIBRARY_KEYS: tuple[tuple[int, str], ...] = (
    (Command.QUIT, "Alt+X"), (Command.CLOSE, "Alt+F3"), (Command.MENU, "F10"),
    (Command.HELP, "F1"), (Command.NEXT, "F6"), (Command.PREV, "Shift+F6"),
    (Command.ZOOM, "F5"), (Command.RESIZE, "Ctrl+F5"),
)
DEFAULT_ESC_PREFIX_MS = 200
MAX_ESC_PREFIX_MS = 2000
_DEFAULT_KEYS = {"Alt+X": Command.QUIT, "Alt+F3": Command.CLOSE}
_NAME_DEFAULTS = {"Ctrl": "Ctrl", "Alt": "Alt", "Shift": "Shift", "Esc": "Esc", "sep": "+"}
_PLACEHOLDER = re.compile(r"\[\[(key|cmd):([^\[\]]+)\]\]")


class _State:
    """The process-wide key state (one program at a time is the normal case)."""

    def __init__(self) -> None:
        self.detection: Detection | None = None
        self.unavailable: set[str] = set()
        self.names: dict[str, str] = dict(_NAME_DEFAULTS)
        self.revision = 0
        self.default_override: str | None = None
        self.esc_prefix = DEFAULT_ESC_PREFIX_MS
        self.registry: dict[int, list[str]] = {}
        self.listeners: list[Any] = []


_S = _State()


def configure(override: str | None = None, *, headless: bool = False,
              environ: Mapping[str, str] | None = None, platform: str | None = None,
              esc_prefix_ms: int | None = None) -> Detection:
    """Choose the profile for a program (called by ``Program``); forgets earlier ``mark_*`` calls."""
    _S.unavailable = set()
    _S.registry = {}  # a new program registers its own status and menu keys
    _S.detection = detect(environ, platform, override or _S.default_override, headless)
    if esc_prefix_ms is not None:
        _S.esc_prefix = clamp_esc_prefix(esc_prefix_ms)
    _bump()
    return _S.detection


def esc_prefix_ms() -> int:
    """The configured Esc-prefix hold in milliseconds (0 = fallback switched off)."""
    return _S.esc_prefix


def active_detection() -> Detection:
    """The detection result in force (detected from the real environment on first use)."""
    if _S.detection is None:
        _S.detection = detect()
    return _S.detection


def active_profile() -> KeyProfile:
    """The key profile in force."""
    return active_detection().profile


def revision() -> int:
    """A counter that grows on every change of profile, availability or key names."""
    return _S.revision


def add_listener(fn: Callable[[], None]) -> None:
    """Call ``fn`` on every change (a bound method is held weakly, so a finished program drops out)."""
    ref = weakref.WeakMethod(fn) if hasattr(fn, "__self__") else weakref.ref(fn)
    _S.listeners.append(ref)


def _bump() -> None:
    _S.revision += 1
    alive = []
    for ref in _S.listeners:
        fn = ref()
        if fn is not None:
            alive.append(ref)
            fn()
    _S.listeners = alive


def set_profile(profile: str | KeyProfile | Detection) -> Detection:
    """Switch to a built-in profile name, a ``KeyProfile`` or a ``Detection``; labels redraw."""
    if isinstance(profile, str):
        det = detect(override=profile)
    elif isinstance(profile, KeyProfile):
        det = Detection(profile, profile.name, (), "set_profile", ("set by the application",))
    else:
        det = profile
    _S.detection = det
    _bump()
    return det


def mark_unavailable(physical: str) -> None:
    """Remember that ``physical`` does not reach the program (a key test found it)."""
    spec = norm_spec(physical)
    if spec and spec not in _S.unavailable:
        _S.unavailable.add(spec)
        _bump()


def mark_available(physical: str) -> None:
    """Forget an earlier :func:`mark_unavailable`, and a profile grab, for ``physical``."""
    spec = norm_spec(physical)
    if spec is None:
        return
    changed = spec in _S.unavailable
    _S.unavailable.discard(spec)
    prof = active_profile()
    if spec in prof.grabs:
        _S.detection = replace(active_detection(), profile=replace(prof, grabs=prof.grabs - {spec}))
        changed = True
    if changed:
        _bump()


def unavailable_keys() -> frozenset[str]:
    """The physical keys marked unavailable."""
    return frozenset(_S.unavailable)


def set_key_names(names: Mapping[str, str]) -> None:
    """Rename words in labels, e.g. ``{"Ctrl": "Strg", "PageUp": "Bild↑", "sep": "+"}``."""
    _S.names.update(names)
    _bump()


def key_names() -> dict[str, str]:
    """The current word table (defaults plus ``set_key_names``)."""
    return dict(_S.names)


def _display(spec: str) -> str:
    names = _S.names
    if spec.startswith("Esc ") and len(spec) == 5:
        return f"{names.get('Esc', 'Esc')} {spec[4:]}"
    parsed = parse_spec(spec)
    if parsed is None:
        return spec
    key, mods = parsed
    parts = [names.get(w, w) for w in ("Ctrl", "Alt", "Shift") if mods & getattr(Mod, w.upper())]
    return names.get("sep", "+").join([*parts, names.get(key, key)])


def _esc_digit(spec: str) -> str:
    m = re.fullmatch(r"F([1-9]|10)", spec)
    return "" if m is None else f"Esc {int(m.group(1)) % 10}"


def key_labels(logical: str) -> list[str]:
    """Every usable physical name of ``logical``, best first (empty: menu only)."""
    spec = norm_spec(logical)
    if spec is None:
        return [logical]
    prof = active_profile()
    blocked = prof.grabs | _S.unavailable
    out = [a for a in prof.aliases.get(spec, ()) if a not in blocked]
    if spec not in blocked:
        out.append(spec)
    esc = _esc_digit(spec)
    if esc and esc not in out:
        out.append(esc)
    return [_display(s) for s in dict.fromkeys(out)]


def logical_label(logical: str) -> str:
    """The logical key itself in canonical spelling and the current key names (``"Alt-X"`` ->
    ``"Alt+X"``); what ``key_label`` gives when the profile changes nothing."""
    spec = norm_spec(logical)
    return _display(spec) if spec else logical


def key_label(logical: str) -> str:
    """What to press for ``logical`` in this terminal; ``""`` when only a menu reaches it."""
    labels = key_labels(logical)
    return labels[0] if labels else ""


def register_command_key(command: int, logical: str) -> None:
    """Record that ``logical`` fires ``command`` (status items and menus do this themselves)."""
    spec = norm_spec(logical)
    if spec and command:
        keys = _S.registry.setdefault(int(command), [])
        if spec not in keys:
            keys.append(spec)


def command_keys(command: int) -> list[str]:
    """The logical keys known for ``command``: registered by the application, then the library's."""
    own = list(_S.registry.get(int(command), []))
    return own + [k for c, k in LIBRARY_KEYS if c == command and k not in own]


def command_label(command: int) -> str:
    """The label of the first key bound to ``command`` that is usable here, else ``""``."""
    for logical in command_keys(command):
        label = key_label(logical)
        if label:
            return label
    return ""


def default_command_for(key: str, mods: Mod) -> int:
    """The library default command for a key nothing else used (Alt+X, Alt+F3), or 0."""
    return int(_DEFAULT_KEYS.get(spec_of(key, mods), 0))


def expand_placeholders(text: str) -> str:
    """Replace ``[[key:F1]]`` and ``[[cmd:QUIT]]`` in help text by the labels of the active profile
    (square brackets: braces are the help format's cross references)."""
    if "[[" not in text:
        return text

    def repl(m: re.Match) -> str:
        arg = m.group(2).strip()
        if m.group(1) == "key":
            return key_label(arg) or arg
        cmd = Command.__members__.get(arg.upper())
        return (command_label(cmd) if cmd is not None else "") or arg.title()

    return _PLACEHOLDER.sub(repl, text)


def take_keys_arg(args: list[str]) -> str | None:
    """Remove ``--keys NAME`` / ``--keys=NAME`` from ``args`` and use it as the profile override of
    every program started later (the demos' ``--keys`` flag)."""
    for i, a in enumerate(args):
        value = None
        if a == "--keys" and i + 1 < len(args):
            value = args[i + 1]
            del args[i:i + 2]
        elif a.startswith("--keys="):
            value = a[7:]
            del args[i]
        if value is not None:
            _S.default_override = value
            return value
    return None


def builtin_names() -> list[str]:
    """The names of the built-in profiles."""
    return [n for n in BUILTIN if n != "headless"]


def env_esc_prefix_ms(environ: Mapping[str, str] | None = None) -> int | None:
    """``PYVISION_ESC_PREFIX_MS`` as an int, or None when unset or not a number."""
    raw = (os.environ if environ is None else environ).get("PYVISION_ESC_PREFIX_MS", "").strip()
    try:
        return clamp_esc_prefix(int(raw)) if raw.isdecimal() else None
    except ValueError:
        return None


def clamp_esc_prefix(ms: int) -> int:
    """``ms`` limited to 0..2000 (0 switches the Esc fallback off)."""
    return max(0, min(MAX_ESC_PREFIX_MS, int(ms)))
