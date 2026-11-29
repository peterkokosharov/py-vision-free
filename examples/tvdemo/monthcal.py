# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The calendar gadget: a month grid, Sunday first, with today marked.

``month_layout(year, month)`` is the pure part: a list of weeks, each a list of seven day
numbers with ``0`` for a blank cell, as many weeks as the month needs (four to six).
``CalendarWindow`` draws it. Keys: PageUp / PageDown (or ``-`` / ``+``) step a month,
Ctrl+PageUp / Ctrl+PageDown step a year. The supported years are 1 to 9999. The date of
"today" comes from an injected clock, so tests are deterministic.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from datetime import date, datetime

from py_vision_free.events import Event, EventKind, Mod
from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.views import Option, View
from py_vision_free.window import Window

MIN_YEAR = 1
MAX_YEAR = 9999
_SUNDAY_FIRST = calendar.Calendar(firstweekday=6)
HEADER = "Su Mo Tu We Th Fr Sa"
WIDTH = len(HEADER)


def month_layout(year: int, month: int) -> list[list[int]]:
    """The weeks of a month, Sunday first; ``0`` marks a cell outside the month."""
    if not MIN_YEAR <= year <= MAX_YEAR or not 1 <= month <= 12:
        raise ValueError(f"no such month: {year}-{month}")
    return [list(week) for week in _SUNDAY_FIRST.monthdayscalendar(year, month)]


def step_month(year: int, month: int, delta: int) -> tuple[int, int]:
    """The month ``delta`` months away, stopped at the supported range."""
    index = year * 12 + (month - 1) + delta
    year, month = divmod(index, 12)
    if year < MIN_YEAR:
        return MIN_YEAR, 1
    if year > MAX_YEAR:
        return MAX_YEAR, 12
    return year, month + 1


class CalendarView(View):
    def __init__(self, bounds: Rect, today: date):
        super().__init__(bounds)
        self.options |= Option.SELECTABLE
        self.today = today
        self.year = today.year
        self.month = today.month

    def show(self, year: int, month: int) -> None:
        self.year, self.month = step_month(year, month, 0)
        self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        base = self.get_style("window")
        marked = self.get_style("list.focused")
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", base)
        title = f"{calendar.month_name[self.month]} {self.year}"
        ctx.write_text(max(0, (WIDTH - len(title)) // 2), 0, title, base)
        ctx.write_text(0, 1, HEADER, base)
        for row, week in enumerate(month_layout(self.year, self.month)):
            for col, day in enumerate(week):
                if not day:
                    continue
                is_today = (self.year, self.month, day) == (
                    self.today.year, self.today.month, self.today.day)
                ctx.write_text(col * 3, row + 2, f"{day:2d}", marked if is_today else base)

    def handle_event(self, ev: Event) -> None:
        if ev.kind != EventKind.KEY or ev.mods & Mod.ALT:
            return
        key, ctrl = ev.key, bool(ev.mods & Mod.CTRL)
        delta = {"PageDown": 1, "PgDn": 1, "PageUp": -1, "PgUp": -1}.get(key)
        if delta is None and ev.text in ("+", "-"):
            delta = 1 if ev.text == "+" else -1
        if delta is None:
            return
        self.show(*step_month(self.year, self.month, delta * (12 if ctrl else 1)))
        ev.clear()


class CalendarWindow(Window):
    TITLE = "Calendar"

    def __init__(self, x: int, y: int, now: Callable[[], datetime] = datetime.now):
        super().__init__(Rect(x, y, x + WIDTH + 4, y + 11), self.TITLE,
                         zoomable=False, resizable=False)
        self.view = CalendarView(Rect(2, 1, 2 + WIDTH, 10), now().date())
        self.insert(self.view)
        self.focus_child(self.view)

    @property
    def year(self) -> int:
        return self.view.year

    @property
    def month(self) -> int:
        return self.view.month

    @property
    def today(self) -> date:
        return self.view.today

    def show(self, year: int, month: int) -> None:
        self.view.show(year, month)
