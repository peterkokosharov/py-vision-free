# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""Helpers for headless tests of py_vision_free applications.

``FakeClock`` replaces the program clock, so timers, double clicks, the busy
indicator and the input grace of a permission box move only when the test says
so::

    term = HeadlessTerminal(80, 25)
    app = MyApp(term)
    clock = FakeClock()
    app.clock = clock
    term.feed_script([clock.past_grace(), key_event("A", Mod.ALT)])
    assert ask_permission(app, "Run it?") is True

``step(seconds)`` and ``past_grace()`` return callables for
``HeadlessTerminal.feed_script``: the script runs them inside the modal loop of
the dialog that is open at that moment, which is where the time must move.
"""

from __future__ import annotations

from collections.abc import Callable

from .window import PERMISSION_GRACE_MS


class FakeClock:
    """A clock that stands still until ``advance`` (or a ``step`` item) moves it."""

    def __init__(self, start: float = 0.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the time on by ``seconds`` (never back)."""
        if seconds < 0:
            raise ValueError("a clock does not go back")
        self.now += seconds

    def step(self, seconds: float) -> Callable[[], None]:
        """A ``feed_script`` item that advances the clock by ``seconds`` when it runs."""
        return lambda: self.advance(seconds)

    def past_grace(self, grace_ms: int = PERMISSION_GRACE_MS) -> Callable[[], None]:
        """A ``feed_script`` item that moves the clock past an input grace of
        ``grace_ms`` (default: the permission box's)."""
        return self.step(grace_ms / 1000.0 + 0.001)


__all__ = ["FakeClock"]
