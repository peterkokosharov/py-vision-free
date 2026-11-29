# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The window frame: border, title, icons, number and hit testing.

A :class:`Frame` is a helper owned by a window, not a child view, so a
window's child coordinates stay relative to its own top-left corner. It
knows where the close icon, the zoom icon, the title bar and the two bottom
resize corners are, draws them, and tells the window what a click hit.
"""

from __future__ import annotations

from .geometry import Rect
from .screen import DrawContext
from .text import BOX_ASCII, cut_to_width, str_width

# Hit-test results.
CLOSE = "close"
ZOOM = "zoom"
TITLE = "title"
GROW = "grow"  # bottom-right corner: resize keeping the top-left corner
GROW_LEFT = "grow_left"  # bottom-left corner: resize keeping the right edge


class Frame:
    """The box frame of a window: draws border, title and icons and says where a click hit (close,
    zoom, title bar, resize corner)."""

    def __init__(self, window):
        self.window = window

    # -- geometry (window-local coordinates) ---------------------------------

    def has_close(self) -> bool:
        """True if the window is closeable and wide enough to show the close button."""
        return bool(self.window.closeable) and self.window.bounds.width > 6

    def has_zoom(self) -> bool:
        """True if the window is zoomable and wide enough to show the zoom button."""
        return bool(self.window.zoomable) and self.window.bounds.width >= 12

    def has_grow(self) -> bool:
        """True if the window is resizable and big enough to show the resize corner."""
        w = self.window
        return bool(w.resizable) and w.bounds.width >= 6 and w.bounds.height >= 3

    def hit(self, x: int, y: int) -> str | None:
        """What a local point hits: an icon, the title bar, a resize corner, or
        None for the rest of the frame and the interior."""
        w, h = self.window.bounds.width, self.window.bounds.height
        if y == 0 and 1 <= x <= w - 2:
            if self.has_close() and 2 <= x <= 4:
                return CLOSE
            if self.has_zoom() and w - 5 <= x <= w - 3:
                return ZOOM
            return TITLE
        if y == h - 1 and self.has_grow():
            if x >= w - 2:
                return GROW
            if x <= 1:
                return GROW_LEFT
        return None

    # -- drawing ------------------------------------------------------------

    def draw(self, ctx: DrawContext, box: dict[str, str], active: bool, body) -> None:
        """Draw the border, title area and buttons of the window into ``ctx``."""
        win = self.window
        w, h = win.bounds.width, win.bounds.height
        frame = win.get_style("window.frame.active" if active else "window.frame")
        icon = win.get_style("frame.icon")
        ascii_box = box is BOX_ASCII

        ctx.fill(Rect(1, 1, w - 1, h - 1), " ", body)
        ctx.put(0, 0, box["tl"], frame)
        ctx.put(w - 1, 0, box["tr"], frame)
        ctx.put(0, h - 1, box["bl"], frame)
        ctx.put(w - 1, h - 1, box["br"], frame)
        ctx.hline(1, 0, w - 2, box["h"], frame)
        ctx.hline(1, h - 1, w - 2, box["h"], frame)
        ctx.vline(0, 1, h - 2, box["v"], frame)
        ctx.vline(w - 1, 1, h - 2, box["v"], frame)

        # The resize corner shows in the icon style so it can be found.
        if active and self.has_grow():
            ctx.put(w - 1, h - 1, box["br"], icon)

        if self.has_close():
            ctx.write_text(2, 0, "[", frame)
            ctx.put(3, 0, "x" if ascii_box else "■", icon)
            ctx.write_text(4, 0, "]", frame)

        right = w - 2  # first column right of the title area
        if self.has_zoom():
            glyph = ("=" if win.zoomed else "^") if ascii_box else ("↕" if win.zoomed else "↑")
            ctx.write_text(w - 5, 0, "[", frame)
            ctx.put(w - 4, 0, glyph, icon)
            ctx.write_text(w - 3, 0, "]", frame)
            right = w - 6
        if win.number > 0:
            text = str(win.number)
            nx = right - str_width(text)
            ctx.write_text(nx, 0, text, frame)
            right = nx - 1

        if win.title:
            title_style = win.get_style("window.title")
            room = max(0, min(w - 6, right - 4))
            text = cut_to_width(win.title, room)
            tw = str_width(text)
            tx = max(1, (w - tw) // 2)
            tx = min(tx, max(1, right - tw))
            ctx.write_text(tx - 1, 0, " ", frame)
            ctx.write_text(tx, 0, text, title_style)
            ctx.write_text(tx + tw, 0, " ", frame)
