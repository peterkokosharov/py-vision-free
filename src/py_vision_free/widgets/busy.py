# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""BusyIndicator: a spinner with the time elapsed, ``⠹ thinking 12s``.

A small view (one row) or, after :meth:`BusyIndicator.attach`, a segment of
the status line. ``start(label)`` begins the animation, ``stop()`` ends it and
clears the cells (or removes the segment).

It animates the safe way: a repeating program timer (``Program.every``) works
out the text from the program clock and, only when the text changed, asks for
a redraw (``draw_view``) or updates the segment. The frame is painted by the
normal draw cycle and the screen diff sends only the cells that changed. It
never writes to the terminal itself - no carriage return, no erase-line, no
cursor save / restore - so it cannot break terminals that handle those
differently (JetBrains JediTerm, GNOME Terminal, a resized window).

Frames are braille dots on a unicode terminal and ``|/-\\`` when the terminal
profile's glyph set is not unicode (or pass your own ``frames``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..geometry import Rect
from ..screen import DrawContext
from ..text import cut_to_width
from ..views import View

if TYPE_CHECKING:
    from .menu import StatusLine

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
ASCII_FRAMES = "|/-\\"
_EPS = 1e-6  # clock values like 100.1 - 100 fall just short of a step


def format_elapsed(seconds: float) -> str:
    """``12s``, or ``1m05s`` from one minute on."""
    s = int(seconds + _EPS)
    return f"{s}s" if s < 60 else f"{s // 60}m{s % 60:02d}s"


class BusyIndicator(View):
    """An animated busy mark with an elapsed time, drawn in its own cells or in a status-line
    segment (``attach``)."""

    def __init__(self, bounds: Rect | None = None, *, frames: str | None = None,
                 interval: float = 0.1, role: str = "status.busy", show_elapsed: bool = True):
        super().__init__(bounds if bounds is not None else Rect(0, 0, 20, 1))
        if interval <= 0:
            raise ValueError("interval must be positive")
        if frames is not None and not frames:
            raise ValueError("frames must not be empty")
        self.frames = frames
        self.interval = interval
        self.role = role
        self.show_elapsed = show_elapsed
        self.label = ""
        self.running = False
        self._frames = frames or SPINNER_FRAMES
        self._prog: Any = None
        self._timer: list | None = None
        self._start = 0.0
        self._shown = ""  # the text last drawn
        self._target: tuple[StatusLine, str, int, str] | None = None

    def attach(self, status_line: StatusLine, name: str, priority: int = 0,
               align: str = "right") -> None:
        """Show the indicator as the segment ``name`` of ``status_line`` instead
        of in its own cells (the view then need not be inserted anywhere)."""
        self._target = (status_line, name, priority, align)

    def _program(self) -> Any:
        for view in ((self._target[0],) if self._target else ()) + (self,):
            root = view.program()
            if hasattr(root, "every"):
                return root
        return None

    def start(self, label: str = "") -> None:
        """Start (or restart) the animation, showing ``label`` after the frame."""
        prog = self._program()
        if prog is None:
            raise RuntimeError("BusyIndicator.start: not on a program (insert or attach it)")
        if self._timer is not None and self._prog is not None:
            self._prog.cancel_every(self._timer)
        self._prog = prog
        self.label = label
        self.running = True
        self._start = prog.clock()
        profile = getattr(prog.screen, "profile", None)
        unicode = profile is None or getattr(profile, "glyph_set", "unicode") == "unicode"
        self._frames = self.frames or (SPINNER_FRAMES if unicode else ASCII_FRAMES)
        self._timer = prog.every(self.interval, self._tick)
        self._tick()

    def stop(self) -> None:
        """Stop the animation and clear the cells (or remove the segment)."""
        if self._timer is not None and self._prog is not None:
            self._prog.cancel_every(self._timer)
        self._timer = None
        was_running, self.running = self.running, False
        self._shown = ""
        if not was_running:
            return
        if self._target is not None:
            self._target[0].remove_segment(self._target[1])
        else:
            self.draw_view()

    def elapsed(self) -> float:
        """Seconds since ``start`` on the program clock (0 when stopped)."""
        if not self.running or self._prog is None:
            return 0.0
        return self._prog.clock() - self._start

    def text(self) -> str:
        """What the indicator shows now (empty when stopped)."""
        if not self.running:
            return ""
        e = self.elapsed()
        parts = [self._frames[int(e / self.interval + _EPS) % len(self._frames)]]
        if self.label:
            parts.append(self.label)
        if self.show_elapsed:
            parts.append(format_elapsed(e))
        return " ".join(parts)

    def _tick(self) -> None:
        text = self.text()
        if text == self._shown:
            return
        self._shown = text
        if self._target is not None:
            line, name, priority, align = self._target
            line.set_segment(name, text, self.role, priority=priority, align=align)
        else:
            self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style(self.role)
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", style)
        ctx.write_text(0, 0, cut_to_width(self._shown, self.bounds.width), style)


__all__ = ["BusyIndicator", "SPINNER_FRAMES", "ASCII_FRAMES", "format_elapsed"]
