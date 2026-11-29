# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""Points and rectangles.

A ``Rect`` is half-open: it covers columns ``x`` in ``[x1, x2)`` and rows
``y`` in ``[y1, y2)``, so ``width == x2 - x1``. This matches how views lay
out their children and how the clip code tests membership.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    """A cell position: column ``x``, row ``y``."""

    x: int = 0
    y: int = 0

    def __add__(self, other: Point) -> Point:
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Point) -> Point:
        return Point(self.x - other.x, self.y - other.y)


@dataclass(frozen=True)
class Rect:
    """Two corners, half-open: ``Rect(x1, y1, x2, y2)`` covers columns ``x1 ..
    x2 - 1`` and rows ``y1 .. y2 - 1``; it is not x / y / width / height.

    ``Rect(2, 16, 12, 18)`` is 10 wide and 2 high. To give a size, use
    ``Rect.from_size(x, y, width, height)``: ``Rect.from_size(2, 16, 10, 2)``
    is the same rectangle. Bounds are relative to the owner view. Pictures and
    more examples: ``docs/COORDINATES.md``.
    """

    x1: int = 0
    y1: int = 0
    x2: int = 0
    y2: int = 0

    @classmethod
    def from_size(cls, x: int, y: int, width: int, height: int) -> Rect:
        """The rectangle at ``(x, y)`` that is ``width`` columns by ``height`` rows."""
        return cls(x, y, x + width, y + height)

    @property
    def width(self) -> int:
        """Number of columns covered."""
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        """Number of rows covered."""
        return self.y2 - self.y1

    @property
    def origin(self) -> Point:
        """The top-left corner as a ``Point``."""
        return Point(self.x1, self.y1)

    def is_empty(self) -> bool:
        """True if the rectangle covers no cells."""
        return self.x2 <= self.x1 or self.y2 <= self.y1

    def move(self, dx: int, dy: int) -> Rect:
        """Return the rectangle shifted by ``dx`` columns and ``dy`` rows."""
        return Rect(self.x1 + dx, self.y1 + dy, self.x2 + dx, self.y2 + dy)

    def grow(self, dx: int, dy: int) -> Rect:
        """Grow (or shrink, for negative deltas) on every side."""
        return Rect(self.x1 - dx, self.y1 - dy, self.x2 + dx, self.y2 + dy)

    def intersect(self, other: Rect) -> Rect:
        """Return the overlap with ``other`` (empty if they do not meet)."""
        return Rect(
            max(self.x1, other.x1),
            max(self.y1, other.y1),
            min(self.x2, other.x2),
            min(self.y2, other.y2),
        )

    def union(self, other: Rect) -> Rect:
        """Return the smallest rectangle covering both; an empty one is ignored."""
        if self.is_empty():
            return other
        if other.is_empty():
            return self
        return Rect(
            min(self.x1, other.x1),
            min(self.y1, other.y1),
            max(self.x2, other.x2),
            max(self.y2, other.y2),
        )

    def contains(self, p: Point) -> bool:
        """True if the cell at point ``p`` lies inside the rectangle."""
        return self.x1 <= p.x < self.x2 and self.y1 <= p.y < self.y2

    def contains_xy(self, x: int, y: int) -> bool:
        """True if the cell at column ``x``, row ``y`` lies inside the rectangle."""
        return self.x1 <= x < self.x2 and self.y1 <= y < self.y2
