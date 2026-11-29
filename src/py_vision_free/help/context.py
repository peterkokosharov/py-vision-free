# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Context help: F1 on the focused view, language choice, language comparison.

``install_help(app, help_file)`` sets ``app.help_file``. From then on the program maps
F1 to ``Command.HELP`` before any routing (so it also works inside a modal dialog and
over an open menu); ``show_help`` reads the context id of the focused chain, opens a
:class:`~py_vision_free.help.viewer.HelpWindow` on its topic and runs it modally. While the
window is open ``app.help_in_use`` is set and further F1 presses are ignored, as Turbo
Vision's ``helpInUse`` does. An open menu is parked while the window runs and comes back
when it closes.

The language of a help file is part of its name: ``base.<lang>.help.txt``.
``help_path_for`` tries the languages in order (``bg_BG`` then ``bg``) and always ends
with ``en``. The fallback is per file: a topic missing from the Bulgarian file is never
filled in from the English one (``compare_languages`` lists such gaps for a test).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..geometry import Rect
from .model import HelpFile, HelpTopic
from .viewer import HelpWindow

if TYPE_CHECKING:
    from ..app import Program

WINDOW_SIZE = (64, 20)  # the preferred help window size
_LANG_RE = re.compile(r"[A-Za-z]{1,8}([_-][A-Za-z0-9]{1,8})?")
_ENV_ORDER = ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")


def install_help(app: Program, help_file: HelpFile) -> None:
    """Turn F1 into context help for ``app``."""
    app.help_file = help_file


def _window_bounds(app: Program) -> Rect:
    """A help window centered on the desktop, as large as fits."""
    dw, dh = app.desktop.bounds.width, app.desktop.bounds.height
    w, h = min(WINDOW_SIZE[0], dw), min(WINDOW_SIZE[1], dh)
    x, y = (dw - w) // 2, (dh - h) // 2
    return Rect(x, y, x + w, y + h)


def show_help(app: Program, ctx: int = 0, *, topic: HelpTopic | str | None = None) -> None:
    """Open the help window and run it until it closes.

    The topic is ``topic`` (a topic or its name) when given, else the one of context id
    ``ctx``. Does nothing when no help file is installed or help is already open."""
    help_file = app.help_file
    if help_file is None or app.help_in_use:
        return
    shown = help_file.topic(topic) if isinstance(topic, str) else topic
    if shown is None:
        shown = help_file.for_ctx(ctx)
    window = HelpWindow(_window_bounds(app), help_file, shown)
    app.help_window = window
    app.help_in_use = True
    parked = (app.menu_controller, app.menu_popup)
    app.menu_controller, app.menu_popup = None, None
    try:
        app.exec_view(window)
    finally:
        app.help_in_use = False
        app.menu_controller, app.menu_popup = parked
        app.help_last = window.viewer.topic
        app.screen.dirty = True


# -- language ---------------------------------------------------------------------

def languages_from_env(environ: Mapping[str, str] | None = None) -> list[str]:
    """The preferred languages: the first of ``LANGUAGE`` (colon separated),
    ``LC_ALL``, ``LC_MESSAGES`` and ``LANG`` that names a language. ``C`` and ``POSIX``
    do not. ``environ`` is injectable; ``locale.setlocale`` is never called."""
    env = os.environ if environ is None else environ
    for name in _ENV_ORDER:
        names = [n for n in env.get(name, "").split(":") if n and n not in ("C", "POSIX")]
        if names:
            return names
    return []


def _candidates(language: str) -> list[str]:
    """``bg_BG.UTF-8@euro`` gives ``bg_BG`` then ``bg``; anything odd gives nothing
    (the name becomes part of a file name, so it must be plain letters and digits)."""
    base = language.split(".", 1)[0].split("@", 1)[0]
    if not _LANG_RE.fullmatch(base):
        return []
    short = re.split(r"[_-]", base, maxsplit=1)[0]
    return [base, short] if short != base else [base]


def help_path_for(folder: str | os.PathLike, base: str,
                  languages: list[str] | None = None) -> Path | None:
    """The help file of the best language: ``folder/base.<lang>.help.txt`` for each
    language in turn (default: from the environment), then ``en``. None if none exists."""
    wanted = languages_from_env() if languages is None else languages
    tried: list[str] = []
    for language in wanted:
        tried.extend(_candidates(language))
    tried.append("en")
    for lang in tried:
        path = Path(folder) / f"{base}.{lang}.help.txt"
        if path.is_file():
            return path
    return None


@dataclass
class LanguageDiff:
    """Topics and context ids that only one of two help files has."""

    only_first_topics: list[str]
    only_second_topics: list[str]
    only_first_ctx: list[int]
    only_second_ctx: list[int]


def compare_languages(first: HelpFile, second: HelpFile) -> LanguageDiff:
    """Compare two languages of the same help (for a parity test, not a runtime merge)."""
    names_a = {t.name.casefold(): t.name for t in first.topics}
    names_b = {t.name.casefold(): t.name for t in second.topics}
    ctx_a = {c for t in first.topics for c in t.ctx_ids}
    ctx_b = {c for t in second.topics for c in t.ctx_ids}
    return LanguageDiff(
        sorted(v for k, v in names_a.items() if k not in names_b),
        sorted(v for k, v in names_b.items() if k not in names_a),
        sorted(ctx_a - ctx_b), sorted(ctx_b - ctx_a))
