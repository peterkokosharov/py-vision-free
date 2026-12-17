# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Key profiles: which physical key the user presses for a classic Turbo Vision key.

Applications keep the classic key names (``"F1"``, ``"F10"``, ``"Alt+X"``) as *logical* keys. A
*physical* key is what is pressed in this terminal (``"Esc 1"``, ``"Ctrl+W"``, ``"F1"``). A
:class:`KeyProfile` belongs to one terminal and holds, in plain dicts, the physical aliases of each
logical key (first usable one is shown) and the set of physical keys the terminal or window manager
grabs. One table serves both directions: input (physical -> logical, see ``keytranslate``) and labels
(logical -> physical, see ``py_vision_free.keys``).

:func:`detect` picks the profile: an override (argument, ``PYVISION_KEYS``), then the terminal found
in the environment, overlays for multiplexers (tmux, screen, zellij), then the platform, then a generic
xterm profile; an optional ``keys.ini`` adds the user's aliases and confirmed keys. The universal
fallback (Esc then a digit is F1..F10, Esc then a letter is Alt+letter) is in every profile.
Standard library only.
"""

from __future__ import annotations

import configparser
import logging
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..events import Mod

_log = logging.getLogger("py_vision_free")
_MODS = (("ctrl", Mod.CTRL, "Ctrl"), ("alt", Mod.ALT, "Alt"), ("shift", Mod.SHIFT, "Shift"))
_NAMED = frozenset({"Enter", "Esc", "Tab", "Backspace", "Delete", "Insert", "Home", "End",
                    "PageUp", "PageDown", "Up", "Down", "Left", "Right", "Space"})
_FKEY = re.compile(r"F([1-9]|1[0-9]|2[0-4])$")
_MOD_PREFIX = re.compile(r"(ctrl|alt|shift)[-+]", re.IGNORECASE)


_CTRL_SYNONYMS = {"/": "_", "4": "\\", "5": "]", "6": "^", "7": "_"}


def canon_key(key: str, mods: Mod) -> str:
    """The one name of a key that terminals send as a control byte: plain ``Ctrl+/`` and ``Ctrl+7``
    both arrive as 0x1F, so both are ``Ctrl+_`` (likewise Ctrl+4/5/6 are Ctrl+\\, Ctrl+], Ctrl+^).
    Only an exact Ctrl (no Alt or Shift) is renamed."""
    if mods == Mod.CTRL:
        return _CTRL_SYNONYMS.get(key, key)
    return key


def parse_spec(text: str) -> tuple[str, Mod] | None:
    """``"Alt-F3"`` / ``"ctrl+o"`` -> ``("F3", Mod.ALT)``, or None when ``text`` is not a key.

    Both ``-`` and ``+`` separate the modifiers. ``"Esc 1"`` (an Esc-prefix key) is not a key."""
    text = text.strip()
    mods = Mod.NONE
    while True:
        m = _MOD_PREFIX.match(text)
        if m is None:
            break
        mods |= next(flag for word, flag, _n in _MODS if word == m.group(1).lower())
        text = text[m.end():]
    if len(text) == 1:
        return canon_key(text.upper() if text.isalpha() else text, mods), mods
    for name in _NAMED:
        if text.lower() == name.lower():
            return name, mods
    if _FKEY.match(text.upper()):
        return text.upper(), mods
    return None


def spec_of(key: str, mods: Mod = Mod.NONE) -> str:
    """The canonical spelling of a key: modifiers in the order Ctrl, Alt, Shift, then the key."""
    parts = [name for _w, flag, name in _MODS if mods & flag]
    return "+".join([*parts, key])


def norm_spec(text: str) -> str | None:
    """``parse_spec`` and back: the canonical spelling, ``"Esc 3"`` kept, None if not a key."""
    if re.fullmatch(r"Esc [0-9a-zA-Z]", text.strip()):
        return "Esc " + text.strip()[4:]
    parsed = parse_spec(text)
    return None if parsed is None else spec_of(*parsed)


def _range(prefix: str, lo: int, hi: int) -> frozenset[str]:
    return frozenset(f"{prefix}{n}" for n in range(lo, hi + 1))


def _esc_alts() -> dict[str, tuple[str, ...]]:
    return {f"Alt+{c}": (f"Esc {c.lower()}",) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}


def _esc_fkeys(*numbers: int) -> dict[str, tuple[str, ...]]:
    return {f"F{n}": (f"Esc {n % 10}",) for n in numbers}


@dataclass(frozen=True)
class KeyProfile:
    """The keys of one terminal: ``aliases`` maps a logical key to its physical keys (best first),
    ``grabs`` are the physical keys the terminal or window manager takes, ``notes`` say how to free
    them."""

    name: str
    family: str = "generic"
    aliases: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    grabs: frozenset[str] = frozenset()
    notes: tuple[str, ...] = ()


_PG = frozenset({"Shift+PageUp", "Shift+PageDown"})
_CTRL_SHIFT_LETTERS = frozenset(f"Ctrl+Shift+{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_CMD_KEYS = ("Terminal.app and iTerm2 keep the Cmd keys and Ctrl+arrows for macOS; the F-keys "
             "need the Fn key",)

BUILTIN: dict[str, KeyProfile] = {p.name: p for p in (
    KeyProfile("headless", "test"),
    KeyProfile("conhost", "windows", grabs=frozenset({"Alt+F4", "Alt+Enter"})),
    KeyProfile("windows-terminal", "windows",
               grabs=frozenset({"F11", "Alt+Enter", "Alt+F4", "Alt+Shift+D", "Alt+Left",
                                "Alt+Right", "Alt+Up", "Alt+Down", "Ctrl+V"})),
    KeyProfile("vte", "linux",
               aliases={"F1": ("Esc 1",), "F10": ("Esc 0",), "Alt+F3": ("Ctrl+W",)},
               grabs=frozenset({"F1", "F10", "F11", "Ctrl+PageUp", "Ctrl+PageDown",
                                "Shift+Insert"}) | _range("Alt+", 1, 9) | _PG | _CTRL_SHIFT_LETTERS,
               notes=("Preferences > Shortcuts: untick 'menu accelerator key (F10)'",)),
    KeyProfile("konsole", "linux", grabs=frozenset({"F11"}) | _PG | _CTRL_SHIFT_LETTERS),
    KeyProfile("xterm", "linux", grabs=_PG | {"Shift+Insert"}),
    KeyProfile("linux-console", "linux", aliases={"Alt+F3": ("Ctrl+W",)},
               grabs=_range("Alt+F", 1, 12) | _PG,
               notes=("The text console switches virtual terminals on Alt+F1..F12",)),
    KeyProfile("cons25", "bsd", aliases={"Alt+F3": ("Ctrl+W",)}, grabs=_range("Alt+F", 1, 12),
               notes=("FreeBSD syscons switches virtual terminals on Alt+F1..F12",)),
    KeyProfile("terminal-app", "macos",
               aliases={**_esc_fkeys(*range(1, 11)), **_esc_alts()},
               grabs=frozenset({"Ctrl+Left", "Ctrl+Right", "Ctrl+Up", "Ctrl+Down"}),
               notes=_CMD_KEYS + ("Option is not Meta by default: tick 'Use Option as Meta key'",)),
    KeyProfile("iterm2", "macos", aliases=_esc_alts(),
               grabs=frozenset({"Ctrl+Left", "Ctrl+Right", "Ctrl+Up", "Ctrl+Down"}),
               notes=_CMD_KEYS + ("Profiles > Keys: set Left Option key to 'Esc+'",)),
    KeyProfile("vscode", "ide",
               aliases=_esc_fkeys(1, *range(5, 11)),
               grabs=frozenset({"F1"}) | _range("F", 5, 12)
               | {"Ctrl+P", "Ctrl+B", "Ctrl+W", "Ctrl+E", "Ctrl+F", "Ctrl+Tab"},
               notes=("The VS Code terminal passes most keys to the shell; the editor takes the rest",)),
    KeyProfile("jetbrains", "ide", aliases={"F1": ("Esc 1",), "Alt+F3": ("Ctrl+W",)},
               grabs=frozenset({"F1", "F11"}) | _range("Alt+F", 1, 12)),
)}

OVERLAYS: dict[str, KeyProfile] = {p.name: p for p in (
    KeyProfile("tmux", "mux", grabs=frozenset({"Ctrl+B"}),
               notes=("tmux keeps Ctrl+B as its prefix; 'set -sg escape-time 10' makes Esc fast",)),
    KeyProfile("screen", "mux", grabs=frozenset({"Ctrl+A"}), notes=("GNU screen keeps Ctrl+A",)),
    KeyProfile("zellij", "mux", grabs=frozenset({"Ctrl+G", "Ctrl+P", "Ctrl+T", "Ctrl+N", "Ctrl+S"}),
               notes=("zellij keeps Ctrl+G and its mode keys",)),
)}

_TERM_PROGRAM = {"vscode": "vscode", "iTerm.app": "iterm2", "Apple_Terminal": "terminal-app"}


@dataclass(frozen=True)
class Detection:
    """What :func:`detect` decided: the merged ``profile``, its ``base`` name, the ``overlays`` added,
    the ``source`` of the choice and the human ``reasons`` the Keys screen shows."""

    profile: KeyProfile
    base: str
    overlays: tuple[str, ...] = ()
    source: str = "generic"
    reasons: tuple[str, ...] = ()
    user_file: str = ""


def _terminal_from_env(env: Mapping[str, str]) -> tuple[str, str] | None:
    """``(profile name, the variable that told)`` from the terminal environment, or None."""
    if env.get("WT_SESSION"):
        return "windows-terminal", "WT_SESSION"
    prog = env.get("TERM_PROGRAM", "")
    if prog in _TERM_PROGRAM:
        return _TERM_PROGRAM[prog], f"TERM_PROGRAM={prog}"
    if env.get("TERMINAL_EMULATOR") == "JetBrains-JediTerm":
        return "jetbrains", "TERMINAL_EMULATOR=JetBrains-JediTerm"
    if env.get("KONSOLE_VERSION"):
        return "konsole", f"KONSOLE_VERSION={env['KONSOLE_VERSION']}"
    if env.get("VTE_VERSION"):
        return "vte", f"VTE_VERSION={env['VTE_VERSION']}"
    term = env.get("TERM", "")
    if term == "linux":
        return "linux-console", "TERM=linux"
    if term.startswith("cons25"):
        return "cons25", f"TERM={term}"
    return None


def _overlay_names(env: Mapping[str, str]) -> list[tuple[str, str]]:
    found = []
    if env.get("TMUX"):
        found.append(("tmux", "TMUX"))
    if env.get("STY"):
        found.append(("screen", "STY"))
    if env.get("ZELLIJ"):
        found.append(("zellij", "ZELLIJ"))
    return found


def user_file_path(env: Mapping[str, str], platform: str) -> Path | None:
    """Where ``keys.ini`` lives: ``%APPDATA%\\py-vision`` on Windows, else ``$XDG_CONFIG_HOME`` or
    ``~/.config``; None when the environment names no home."""
    if platform == "win32":
        base = env.get("APPDATA")
    else:
        base = env.get("XDG_CONFIG_HOME") or (
            str(Path(env["HOME"]) / ".config") if env.get("HOME") else None)
    return Path(base) / "py-vision" / "keys.ini" if base else None


def _split(value: str) -> tuple[str, ...]:
    out = [norm_spec(v) for v in value.replace("\n", ",").split(",") if v.strip()]
    return tuple(v for v in out if v)


def read_user_file(path: Path, problems: list[str] | None = None) -> dict | None:
    """Read a ``keys.ini``: ``{"name", "aliases", "grabs", "available"}``, or None when the file is
    missing or broken. A broken file logs one warning and adds its reason to ``problems``."""
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    parser.optionxform = str  # type: ignore[assignment,method-assign]  # keys are case-sensitive
    try:
        if not parser.read(path, encoding="utf-8"):
            return None  # missing: nothing to say
    except (configparser.Error, OSError, UnicodeError) as exc:
        note = f"keys file {path} ignored: {type(exc).__name__}"
        _log.warning("py_vision_free: %s", note)
        if problems is not None:
            problems.append(note)
        return None
    aliases: dict[str, tuple[str, ...]] = {}
    for logical, physical in parser.items("aliases") if parser.has_section("aliases") else []:
        norm = norm_spec(logical)
        if norm:
            aliases[norm] = _split(physical)
    def keys_of(section: str) -> tuple[str, ...]:
        if not parser.has_section(section):
            return ()
        found = (norm_spec(k) or k for _o, v in parser.items(section) for k in _split(v))
        return tuple(found)  # spelled canonically, so ``ctrl-o`` blocks Ctrl+O and Ctrl+/ blocks Ctrl+_
    return {"name": parser.get("profile", "name", fallback=""), "aliases": aliases,
            "grabs": keys_of("grabs"), "available": keys_of("available")}


def merge(base: KeyProfile, *others: KeyProfile) -> KeyProfile:
    """``base`` plus overlays: aliases of the base come first, grabs and notes are joined."""
    aliases = dict(base.aliases)
    grabs, notes = set(base.grabs), list(base.notes)
    for other in others:
        for logical, phys in other.aliases.items():
            aliases[logical] = tuple(dict.fromkeys((*aliases.get(logical, ()), *phys)))
        grabs |= other.grabs
        notes += [n for n in other.notes if n not in notes]
    return replace(base, aliases=aliases, grabs=frozenset(grabs), notes=tuple(notes))


def _apply_user(profile: KeyProfile, user: dict) -> KeyProfile:
    aliases = dict(profile.aliases)
    for logical, phys in user["aliases"].items():
        aliases[logical] = tuple(dict.fromkeys((*phys, *aliases.get(logical, ()))))
    grabs = (set(profile.grabs) | set(user["grabs"])) - set(user["available"])
    return replace(profile, aliases=aliases, grabs=frozenset(grabs))


def _base_choice(override: str | None, env: Mapping[str, str], platform: str,
                 reasons: list[str]) -> tuple[str, str, dict | None]:
    """``(base name, source, user file data)`` from override, terminal, platform, else generic."""
    user = None
    if override:
        path = Path(override)
        if override in BUILTIN:
            reasons.append(f"chosen by override {override!r}")
            return override, "override", None
        if path.is_file():
            user = read_user_file(path, reasons)
            if user is not None:
                reasons.append(f"keys file {path}")
                if user["name"] in BUILTIN:
                    return user["name"], "override", user
                return _auto_base(env, platform, reasons)[0], "override", user
        reasons.append(f"override {override!r} is neither a profile nor a keys file: ignored")
    base, source = _auto_base(env, platform, reasons)
    return base, source, user


def _auto_base(env: Mapping[str, str], platform: str, reasons: list[str]) -> tuple[str, str]:
    found = _terminal_from_env(env)
    if found is not None:
        reasons.append(f"terminal found by {found[1]}")
        return found[0], "terminal"
    if platform == "win32":
        reasons.append("platform win32")
        return "conhost", "platform"
    if platform == "darwin":
        reasons.append("platform darwin")
        return "terminal-app", "platform"
    reasons.append("generic xterm" + (f" (TERM={env['TERM']})" if env.get("TERM") else ""))
    return "xterm", "generic"


def detect(environ: Mapping[str, str] | None = None, platform: str | None = None,
           override: str | None = None, headless: bool = False) -> Detection:
    """Choose the key profile (see the module). ``headless`` gives the identity profile unless
    ``override`` is given; ``environ`` and ``platform`` default to the real ones."""
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform
    reasons: list[str] = []
    override = override or env.get("PYVISION_KEYS") or None
    if headless and not override:
        return Detection(BUILTIN["headless"], "headless", (), "headless", ("headless backend",))
    base, source, user = _base_choice(override, env, plat, reasons)
    overlays = _overlay_names(env)
    for _name, var in overlays:
        reasons.append(f"overlay from {var}")
    if env.get("SSH_TTY"):
        reasons.append("SSH_TTY set: the Esc fallbacks stay visible, '~.' ends an ssh session")
    profile = merge(BUILTIN[base], *(OVERLAYS[n] for n, _v in overlays))
    path = user_file_path(env, plat)
    user_file = ""
    if user is None and path is not None:
        user = read_user_file(path, reasons)
        user_file = str(path) if user is not None else ""
    if user is not None:
        profile = _apply_user(profile, user)
    return Detection(profile, base, tuple(n for n, _v in overlays), source, tuple(reasons), user_file)
