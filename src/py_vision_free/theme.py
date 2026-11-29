# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Styles, roles and built-in themes.

A ``Style`` is a frozen (hashable) value so screen rows can be compared with
a plain list equality in the diff, and so identical styles intern naturally.
A theme maps role names (strings) to styles; widgets ask for a role and may
override roles locally. Colour values here are our own, never copied from
Borland's palette byte strings.
"""

from __future__ import annotations

from dataclasses import dataclass

from .color import rgb


@dataclass(frozen=True)
class Style:
    fg: int = 0xC0C0C0
    bg: int = 0x000000
    bold: bool = False
    underline: bool = False

    def with_fg(self, fg: int) -> Style:
        """Return a copy with a different foreground color."""
        return Style(fg, self.bg, self.bold, self.underline)

    def with_bg(self, bg: int) -> Style:
        """Return a copy with a different background color."""
        return Style(self.fg, bg, self.bold, self.underline)


DEFAULT_STYLE = Style()


class Theme:
    """A named table of role -> Style with a safe fallback."""

    def __init__(self, name: str, roles: dict[str, Style], fallback: Style = DEFAULT_STYLE):
        self.name = name
        self.roles = dict(roles)
        self.fallback = fallback

    def style(self, role: str) -> Style:
        """Return the style for a role, falling back from ``a.b.c`` to ``a.b``.

        ``window.frame.active`` tries that exact role, then ``window.frame``,
        then ``window``, then the theme default.
        """
        parts = role.split(".")
        while parts:
            key = ".".join(parts)
            if key in self.roles:
                return self.roles[key]
            parts.pop()
        return self.fallback


# Roles used by RichView and DiffView (every built-in theme defines all of them).
RICH_ROLES = (
    "rich", "rich.heading", "rich.code", "rich.quote", "rich.bullet", "rich.selected",
    "rich.match", "rich.match.current",
    "rich.log.error", "rich.log.warn", "rich.log.info", "rich.log.debug",
    "diff.context", "diff.add", "diff.del", "diff.add.word", "diff.del.word",
    "diff.hunk", "diff.file", "diff.lineno", "diff.empty", "diff.sep",
)


# Roles used by the help viewer (every built-in theme defines all of them).
HELP_ROLES = ("help.text", "help.title", "help.pre", "help.ref", "help.ref.selected")


def _help_roles(text: Style, title: Style, pre: Style, ref: Style,
                selected: Style) -> dict[str, Style]:
    return dict(zip(HELP_ROLES, (text, title, pre, ref, selected), strict=True))


# Roles used by TranscriptView (every built-in theme defines all of them).
TRANSCRIPT_ROLES = ("transcript", "transcript.user", "transcript.assistant", "transcript.tool",
                    "transcript.notice", "transcript.current", "transcript.newmark")


def _transcript_roles(*styles: Style) -> dict[str, Style]:
    return dict(zip(TRANSCRIPT_ROLES, styles, strict=True))


# Roles used by the markdown renderer (every built-in theme defines all of them).
MARKDOWN_ROLES = ("rich.codeblock", "rich.codeblock.info", "rich.emphasis", "rich.link",
                  "rich.url", "rich.table", "rich.rule")


def _markdown_roles(*styles: Style) -> dict[str, Style]:
    return dict(zip(MARKDOWN_ROLES, styles, strict=True))


# Status line indicator roles (every built-in theme defines all of them).
STATUS_ROLES = ("status.ok", "status.warn", "status.error", "status.off", "status.busy")


def _status_roles(*styles: Style) -> dict[str, Style]:
    return dict(zip(STATUS_ROLES, styles, strict=True))


def _rich_roles(**s: Style) -> dict[str, Style]:
    """Map keyword names (``log_error`` -> ``rich.log.error``) to roles."""
    names = {r.replace(".", "_"): r for r in RICH_ROLES}
    unknown = set(s) - set(names)
    if unknown or set(names) - set(s):
        raise ValueError(f"rich roles mismatch: {sorted(unknown ^ set(names))}")
    return {names[k]: v for k, v in s.items()}


def _classic() -> Theme:
    blue = rgb(0, 0, 170)
    cyan = rgb(0, 170, 170)
    grey = rgb(170, 170, 170)
    dgrey = rgb(85, 85, 85)
    white = rgb(255, 255, 255)
    yellow = rgb(255, 255, 85)
    black = rgb(0, 0, 0)
    green = rgb(0, 170, 0)
    t = Theme(
        "classic",
        {
            "desktop": Style(cyan, blue),
            "window": Style(white, grey),
            "window.frame": Style(white, grey),
            "window.frame.active": Style(white, grey, bold=True),
            "window.title": Style(white, grey, bold=True),
            "dialog": Style(black, grey),
            "dialog.body": Style(black, grey),
            "label": Style(black, grey),
            "label.hotkey": Style(yellow, grey, bold=True),
            "static": Style(black, grey),
            "button": Style(white, green),
            "button.default": Style(white, green, bold=True),
            "button.focused": Style(black, rgb(0, 255, 0), bold=True),
            "button.hotkey": Style(yellow, green, bold=True),
            "button.shadow": Style(dgrey, black),
            "button.disabled": Style(dgrey, grey),
            "status.disabled": Style(dgrey, grey),
            "input": Style(black, white),
            "input.focused": Style(black, white),
            "input.selected": Style(white, blue),
            "input.arrow": Style(green, white),
            "list": Style(black, cyan),
            "list.focused": Style(white, blue, bold=True),
            "list.selected": Style(white, blue),
            "scrollbar": Style(black, cyan),
            "scrollbar.arrow": Style(white, cyan, bold=True),
            "menu": Style(black, grey),
            "menu.selected": Style(white, green),
            "menu.hotkey": Style(rgb(170, 0, 0), grey),
            "menu.disabled": Style(dgrey, grey),
            "menubox": Style(black, grey),
            "menubox.selected": Style(white, green),
            "status": Style(black, grey),
            "status.selected": Style(white, green),
            "status.hotkey": Style(rgb(170, 0, 0), grey),
            "shadow": Style(dgrey, black),
            "frame.icon": Style(white, grey, bold=True),
            "tab": Style(black, grey),
            "tab.active": Style(white, blue, bold=True),
            "tab.focused": Style(black, rgb(0, 255, 0), bold=True),
            "tab.disabled": Style(dgrey, grey),
        },
        fallback=Style(grey, blue),
    )
    lblue = rgb(0, 0, 120)
    t.roles.update(_rich_roles(
        rich=Style(white, blue), rich_heading=Style(yellow, blue, bold=True),
        rich_code=Style(rgb(85, 255, 85), blue), rich_quote=Style(cyan, blue),
        rich_bullet=Style(yellow, blue), rich_selected=Style(black, cyan),
        rich_match=Style(black, rgb(170, 170, 0)),
        rich_match_current=Style(black, yellow, bold=True),
        rich_log_error=Style(rgb(255, 85, 85), blue, bold=True),
        rich_log_warn=Style(yellow, blue), rich_log_info=Style(white, blue),
        rich_log_debug=Style(rgb(150, 150, 210), blue),
        diff_context=Style(white, blue), diff_add=Style(white, rgb(0, 100, 0)),
        diff_del=Style(white, rgb(130, 0, 0)),
        diff_add_word=Style(black, rgb(85, 255, 85), bold=True),
        diff_del_word=Style(black, rgb(255, 120, 120), bold=True),
        diff_hunk=Style(rgb(85, 255, 255), lblue), diff_file=Style(yellow, lblue, bold=True),
        diff_lineno=Style(rgb(150, 150, 150), blue), diff_empty=Style(dgrey, blue),
        diff_sep=Style(rgb(150, 150, 150), blue)))
    t.roles.update(_help_roles(
        Style(black, cyan), Style(white, cyan, bold=True), Style(blue, cyan),
        Style(white, cyan, bold=True), Style(white, green)))
    t.roles.update(_transcript_roles(
        Style(white, blue), Style(yellow, blue, bold=True), Style(rgb(85, 255, 255), blue, bold=True),
        Style(grey, blue), Style(rgb(85, 255, 85), blue), Style(black, cyan, bold=True),
        Style(black, yellow, bold=True)))
    t.roles.update(_status_roles(
        Style(rgb(0, 110, 0), grey, bold=True), Style(rgb(150, 75, 0), grey, bold=True),
        Style(rgb(170, 0, 0), grey, bold=True), Style(dgrey, grey), Style(blue, grey)))
    band = rgb(0, 0, 100)
    t.roles.update(_markdown_roles(
        Style(rgb(170, 255, 170), band), Style(rgb(85, 255, 255), band),
        Style(rgb(85, 255, 255), blue), Style(rgb(85, 255, 255), blue, underline=True),
        Style(rgb(150, 150, 210), blue), Style(cyan, blue), Style(cyan, blue)))
    return t


def _modern() -> Theme:
    slate = rgb(30, 34, 42)
    panel = rgb(44, 49, 60)
    text = rgb(220, 223, 228)
    dim = rgb(120, 126, 136)
    accent = rgb(80, 160, 250)
    accent_bg = rgb(0, 0, 175)
    white = rgb(255, 255, 255)
    yellow = rgb(240, 200, 90)
    black = rgb(0, 0, 0)
    sel = rgb(38, 79, 120)
    t = Theme(
        "modern",
        {
            "desktop": Style(dim, slate),
            "window": Style(text, panel),
            "window.frame": Style(dim, panel),
            "window.frame.active": Style(accent, panel, bold=True),
            "window.title": Style(text, panel, bold=True),
            "dialog": Style(text, panel),
            "dialog.body": Style(text, panel),
            "label": Style(text, panel),
            "label.hotkey": Style(yellow, panel, bold=True),
            "static": Style(text, panel),
            "button": Style(white, sel),
            "button.default": Style(white, accent_bg, bold=True),
            "button.focused": Style(black, accent, bold=True),
            "button.hotkey": Style(yellow, sel, bold=True),
            "button.shadow": Style(rgb(20, 22, 27), slate),
            "button.disabled": Style(dim, panel),
            "status.disabled": Style(dim, panel),
            "input": Style(white, accent_bg),
            "input.focused": Style(white, accent_bg),
            "input.selected": Style(black, text),
            "input.arrow": Style(accent, accent_bg),
            "list": Style(text, panel),
            "list.focused": Style(white, sel, bold=True),
            "list.selected": Style(white, sel),
            "scrollbar": Style(dim, panel),
            "scrollbar.arrow": Style(accent, panel, bold=True),
            "menu": Style(text, panel),
            "menu.selected": Style(black, accent),
            "menu.hotkey": Style(yellow, panel),
            "menu.disabled": Style(dim, panel),
            "menubox": Style(text, panel),
            "menubox.selected": Style(black, accent),
            "status": Style(text, panel),
            "status.selected": Style(black, accent),
            "status.hotkey": Style(yellow, panel),
            "shadow": Style(rgb(20, 22, 27), slate),
            "frame.icon": Style(accent, panel, bold=True),
            "tab": Style(dim, panel),
            "tab.active": Style(white, sel, bold=True),
            "tab.focused": Style(black, accent, bold=True),
            "tab.disabled": Style(rgb(80, 85, 95), panel),
        },
        fallback=Style(text, slate),
    )
    t.roles.update(_rich_roles(
        rich=Style(text, slate), rich_heading=Style(accent, slate, bold=True),
        rich_code=Style(rgb(152, 195, 121), slate), rich_quote=Style(dim, slate),
        rich_bullet=Style(yellow, slate), rich_selected=Style(white, sel),
        rich_match=Style(black, yellow),
        rich_match_current=Style(black, rgb(255, 160, 60), bold=True),
        rich_log_error=Style(rgb(240, 100, 100), slate, bold=True),
        rich_log_warn=Style(yellow, slate), rich_log_info=Style(rgb(130, 190, 250), slate),
        rich_log_debug=Style(dim, slate),
        diff_context=Style(text, slate), diff_add=Style(text, rgb(30, 70, 40)),
        diff_del=Style(text, rgb(80, 35, 40)),
        diff_add_word=Style(white, rgb(40, 130, 60), bold=True),
        diff_del_word=Style(white, rgb(160, 50, 60), bold=True),
        diff_hunk=Style(accent, rgb(36, 44, 60)),
        diff_file=Style(white, rgb(50, 60, 80), bold=True),
        diff_lineno=Style(dim, slate), diff_empty=Style(rgb(80, 85, 95), slate),
        diff_sep=Style(dim, slate)))
    t.roles.update(_help_roles(
        Style(text, panel), Style(accent, panel, bold=True), Style(rgb(152, 195, 121), panel),
        Style(accent, panel, underline=True), Style(black, accent)))
    t.roles.update(_transcript_roles(
        Style(text, slate), Style(yellow, slate, bold=True), Style(accent, slate, bold=True),
        Style(dim, slate), Style(rgb(152, 195, 121), slate), Style(white, sel, bold=True),
        Style(black, yellow, bold=True)))
    t.roles.update(_status_roles(
        Style(rgb(120, 200, 120), panel, bold=True), Style(rgb(240, 170, 60), panel, bold=True),
        Style(rgb(240, 100, 100), panel, bold=True), Style(dim, panel), Style(accent, panel)))
    band = rgb(20, 23, 29)
    t.roles.update(_markdown_roles(
        Style(rgb(152, 195, 121), band), Style(dim, band), Style(rgb(198, 160, 246), slate),
        Style(accent, slate, underline=True), Style(dim, slate), Style(dim, slate),
        Style(dim, slate)))
    return t


def _mono() -> Theme:
    white = rgb(255, 255, 255)
    black = rgb(0, 0, 0)
    t = Theme(
        "mono",
        {
            "desktop": Style(white, black),
            "window": Style(white, black),
            "window.frame.active": Style(white, black, bold=True),
            "window.title": Style(white, black, bold=True),
            "dialog": Style(white, black),
            "button.disabled": Style(rgb(128, 128, 128), black),
            "menu.disabled": Style(rgb(128, 128, 128), black),
            "status.disabled": Style(rgb(128, 128, 128), black),
            "button.focused": Style(black, white),
            "button.default": Style(white, black, bold=True),
            "input": Style(white, black, underline=True),
            "input.selected": Style(black, white),
            "list.focused": Style(black, white),
            "list.selected": Style(black, white, bold=True),
            "menu.selected": Style(black, white),
            "status.selected": Style(black, white),
            "label.hotkey": Style(white, black, bold=True),
            "button.hotkey": Style(white, black, bold=True),
            "menu.hotkey": Style(white, black, bold=True),
            "status.hotkey": Style(white, black, bold=True),
            "tab.active": Style(black, white),
            "tab.focused": Style(black, white, bold=True),
            "tab.disabled": Style(rgb(128, 128, 128), black),
        },
        fallback=Style(white, black),
    )
    grey = rgb(170, 170, 170)
    dim = rgb(128, 128, 128)
    t.roles.update(_rich_roles(
        rich=Style(white, black), rich_heading=Style(white, black, bold=True, underline=True),
        rich_code=Style(grey, black), rich_quote=Style(dim, black),
        rich_bullet=Style(white, black, bold=True), rich_selected=Style(black, white),
        rich_match=Style(white, black, bold=True, underline=True),
        rich_match_current=Style(black, white, bold=True),
        rich_log_error=Style(white, black, bold=True, underline=True),
        rich_log_warn=Style(white, black, bold=True), rich_log_info=Style(white, black),
        rich_log_debug=Style(dim, black),
        diff_context=Style(white, black), diff_add=Style(white, black, bold=True),
        diff_del=Style(grey, black, underline=True),
        diff_add_word=Style(black, white, bold=True),
        diff_del_word=Style(black, grey, underline=True),
        diff_hunk=Style(dim, black, underline=True),
        diff_file=Style(white, black, bold=True, underline=True),
        diff_lineno=Style(dim, black), diff_empty=Style(dim, black),
        diff_sep=Style(dim, black)))
    t.roles.update(_help_roles(
        Style(white, black), Style(white, black, bold=True, underline=True),
        Style(grey, black), Style(white, black, underline=True), Style(black, white)))
    t.roles.update(_transcript_roles(
        Style(white, black), Style(white, black, bold=True), Style(white, black, bold=True,
                                                                  underline=True),
        Style(grey, black), Style(grey, black, underline=True), Style(black, white, bold=True),
        Style(black, white, bold=True)))
    t.roles.update(_status_roles(
        Style(white, black, bold=True), Style(white, black, underline=True),
        Style(black, white, bold=True), Style(dim, black), Style(white, black)))
    t.roles.update(_markdown_roles(
        Style(grey, black), Style(dim, black), Style(white, black, underline=True),
        Style(white, black, bold=True, underline=True), Style(grey, black), Style(grey, black),
        Style(dim, black)))
    return t


THEMES = {"classic": _classic, "modern": _modern, "mono": _mono}


def get_theme(name: str) -> Theme:
    """A fresh :class:`Theme` by name (``classic``, ``modern``, ...); an unknown name gives
    ``classic``."""
    factory = THEMES.get(name, _classic)
    return factory()
