# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Frames, windows and dialogs.

A window is a group with a box frame and a title; the active window gets a
double-line frame, inactive windows a single line. A dialog is a window that
runs modally: Esc cancels, Enter fires the default button, and the standard
OK/Cancel commands end the modal loop with that result.

A dialog that asks for a decision the user must not give by accident (a
permission question) passes ``default_command=None`` (Enter fires nothing
unless a button has the focus) and ``input_grace_ms`` (keys and clicks are
dropped for that long after it opens, and type-ahead is discarded; see
``Program.exec_view``). ``PERMISSION_GRACE_MS`` is the documented value.
"""

from __future__ import annotations

from .events import Command, Event, EventKind, Mod, broadcast_event
from .frame import CLOSE, GROW, GROW_LEFT, TITLE, ZOOM, Frame
from .geometry import Rect
from .screen import DrawContext
from .text import BOX_ASCII, BOX_DOUBLE, BOX_SINGLE
from .views import Group, Option, State

# Input grace for questions that grant something. A permission prompt must be
# built with widgets.msgbox.build_permission_box (Deny first and focused, no
# default button, this grace window), and Program.ask_from_thread must get
# default=msgbox.PERMISSION_DENY, so that a cancel, a timeout or the end of the
# loop refuses too. Any answer other than Allow is a refusal (Esc gives CANCEL).
PERMISSION_GRACE_MS = 400


class Window(Group):
    """A framed group that can be moved, resized, zoomed and closed.

    Mouse: drag the title bar to move, a bottom corner to resize, click the
    close or zoom icon. Keyboard: Ctrl-F5 starts a move/resize mode (arrows
    move, Shift+arrows resize, Ctrl+arrows step further, Home/End/PageUp/
    PageDown jump to an edge, Enter accepts, Esc restores), F5 zooms. A window
    always stays inside its owner (the desktop).

    A resize (or a tile/cascade) while zoomed ends the zoomed state and keeps
    the new size: F5 then zooms again, and the next F5 restores the size the
    user chose. A move cannot change a full-size window, so it never un-zooms.
    A window has a shadow (drawn by the desktop) unless ``shadow=False``, and
    the tile/cascade commands arrange it unless ``tileable=False``.
    """

    MIN_WIDTH = 16
    MIN_HEIGHT = 6

    def __init__(self, bounds: Rect, title: str = "", closeable: bool = True,
                 ascii_box: bool = False, *, zoomable: bool = True,
                 resizable: bool = True, movable: bool = True,
                 tileable: bool = True, shadow: bool = True):
        super().__init__(bounds)
        self.title = title
        self.closeable = closeable
        self.ascii_box = ascii_box
        self.zoomable = zoomable
        self.resizable = resizable
        self.movable = movable
        self.number = 0  # window-list number, 0 = none
        self.options |= Option.SELECTABLE
        if tileable:
            self.options |= Option.TILEABLE
        self.shadow = shadow
        self.frame = Frame(self)
        self._zoom_restore: Rect | None = None
        self._grab: dict | None = None  # active mouse drag or keyboard mode

    @property
    def zoomed(self) -> bool:
        """True while the window is zoomed to full size."""
        return self._zoom_restore is not None

    def interior(self) -> Rect:
        """The drawable area inside the frame, in local coordinates."""
        return Rect(1, 1, self.bounds.width - 1, self.bounds.height - 1)

    def _box(self) -> dict[str, str]:
        if self.ascii_box:
            return BOX_ASCII
        return BOX_DOUBLE if (self.state & State.ACTIVE) else BOX_SINGLE

    def draw_background(self, ctx: DrawContext) -> None:
        body = self.get_style("dialog.body" if self._is_dialog() else "window")
        self.frame.draw(ctx, self._box(), bool(self.state & State.ACTIVE), body)

    def _is_dialog(self) -> bool:
        return isinstance(self, Dialog)

    # -- geometry helpers ---------------------------------------------------

    def _limits(self) -> tuple[int, int] | None:
        """Width and height of the area the window must stay in."""
        owner = self.owner
        if owner is None:
            return None
        return owner.bounds.width, owner.bounds.height

    @staticmethod
    def _clamp(value: int, low: int, high: int) -> int:
        return max(low, min(value, high))

    def _commit(self, x: int, y: int, w: int, h: int) -> None:
        lim = self._limits()
        if lim is None:
            return
        x = self._clamp(x, 0, max(0, lim[0] - w))
        y = self._clamp(y, 0, max(0, lim[1] - h))
        new = Rect(x, y, x + w, y + h)
        if new != self.bounds:
            self._zoom_restore = None  # a real change ends the zoomed state
            self.change_bounds(new)

    def locate(self, rect: Rect) -> None:
        """Place the window at ``rect``: the size is limited to the minimum
        and the owner's size, the position kept inside the owner. Used by the
        desktop's tile and cascade; ignores the movable/resizable flags."""
        lim = self._limits()
        if lim is None:
            return
        min_w, min_h = self._min_size(lim)
        w = self._clamp(rect.width, min_w, lim[0])
        h = self._clamp(rect.height, min_h, lim[1])
        self._commit(rect.x1, rect.y1, w, h)

    def _min_size(self, lim: tuple[int, int]) -> tuple[int, int]:
        return min(self.MIN_WIDTH, lim[0]), min(self.MIN_HEIGHT, lim[1])

    def _move_to(self, x: int, y: int) -> None:
        if self.movable:
            self._commit(x, y, self.bounds.width, self.bounds.height)

    def _grow_right(self, x: int, y: int, w: int, h: int) -> None:
        """Resize keeping the top-left corner at (x, y); the new size is w x h."""
        lim = self._limits()
        if lim is None or not self.resizable:
            return
        min_w, min_h = self._min_size(lim)
        w = self._clamp(w, min_w, max(min_w, lim[0] - x))
        h = self._clamp(h, min_h, max(min_h, lim[1] - y))
        self._commit(x, y, w, h)

    def _grow_left(self, right: int, y: int, w: int, h: int) -> None:
        """Resize keeping the right edge at ``right``."""
        lim = self._limits()
        if lim is None or not self.resizable:
            return
        min_w, min_h = self._min_size(lim)
        w = self._clamp(w, min_w, max(min_w, right))
        h = self._clamp(h, min_h, max(min_h, lim[1] - y))
        self._commit(right - w, y, w, h)

    def zoom(self) -> None:
        """Toggle between the full desktop and the remembered size."""
        lim = self._limits()
        if lim is None or not self.zoomable:
            return
        if self._zoom_restore is not None:
            old, self._zoom_restore = self._zoom_restore, None
            self.change_bounds(old)
        else:
            self._zoom_restore = self.bounds
            self.change_bounds(Rect(0, 0, lim[0], lim[1]))

    # -- drag state ---------------------------------------------------------

    def end_grab(self, accept: bool = True) -> None:
        """Finish a move/resize grab; with ``accept`` False the old bounds are restored."""
        g, self._grab = self._grab, None
        if g is not None and not accept:
            self.change_bounds(g["saved"])
            self._zoom_restore = g["zoom"]  # cancelling also cancels an un-zoom

    def in_keyboard_mode(self) -> bool:
        """True while the window is being moved or resized with the keyboard."""
        return self._grab is not None and self._grab["kind"] == "key"

    def start_keyboard_mode(self) -> None:
        """Enter the keyboard move/resize mode (Ctrl-F5)."""
        if (self.movable or self.resizable) and self.owner is not None:
            self._grab = {"kind": "key", "saved": self.bounds,
                          "zoom": self._zoom_restore}
            self.draw_view()

    def _begin_mouse_grab(self, kind: str, ev: Event) -> None:
        if self.owner is None:
            return  # a window on no desktop has nothing to drag on
        origin = self.owner.abs_origin()
        self._grab = {"kind": kind, "saved": self.bounds, "zoom": self._zoom_restore,
                      "px": ev.mouse.x - origin.x, "py": ev.mouse.y - origin.y}

    _MOUSE_KINDS = (EventKind.MOUSE_DOWN, EventKind.MOUSE_UP, EventKind.MOUSE_MOVE,
                    EventKind.MOUSE_AUTO)

    def _grab_event(self, ev: Event) -> bool:
        """Feed an event to the drag in progress. True when it was consumed."""
        g = self._grab
        if g is None:
            return False
        if g["kind"] == "key":
            if ev.kind == EventKind.KEY:
                self._keyboard_step(ev)
                ev.clear()
                return True
            return False
        if ev.kind not in self._MOUSE_KINDS:
            return False
        prog = self.program()
        stale = (hasattr(prog, "_mouse_capture") and prog._mouse_capture is not self
                 and ev.kind != EventKind.MOUSE_DOWN)
        if (stale or ev.kind == EventKind.MOUSE_DOWN
                or (ev.kind != EventKind.MOUSE_UP and not ev.buttons)):
            self._grab = None  # lost release, new press, or button no longer held
            return False
        if self.owner is None:
            self._grab = None  # the window was removed from its desktop mid-drag
            return False
        origin = self.owner.abs_origin()
        dx = ev.mouse.x - origin.x - g["px"]
        dy = ev.mouse.y - origin.y - g["py"]
        s = g["saved"]
        if g["kind"] == "move":
            self._move_to(s.x1 + dx, s.y1 + dy)
        elif g["kind"] == "grow":
            self._grow_right(s.x1, s.y1, s.width + dx, s.height + dy)
        else:
            self._grow_left(s.x2, s.y1, s.width - dx, s.height + dy)
        if ev.kind == EventKind.MOUSE_UP:
            self._grab = None
        ev.clear()
        return True

    _STEPS = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}

    def _keyboard_step(self, ev: Event) -> None:
        key = ev.key
        if key == "Enter":
            self.end_grab(accept=True)
            return
        if key == "Esc":
            self.end_grab(accept=False)
            return
        b = self.bounds
        lim = self._limits()
        if lim is None:
            return
        if key in self._STEPS:
            dx, dy = self._STEPS[key]
            if ev.mods & Mod.CTRL:
                dx, dy = dx * 8, dy * 4  # wider steps horizontally than vertically
            if ev.mods & Mod.SHIFT:
                self._grow_right(b.x1, b.y1, b.width + dx, b.height + dy)
            else:
                self._move_to(b.x1 + dx, b.y1 + dy)
        elif key == "Home":
            self._move_to(0, b.y1)
        elif key == "End":
            self._move_to(lim[0] - b.width, b.y1)
        elif key in ("PgUp", "PageUp"):
            self._move_to(b.x1, 0)
        elif key in ("PgDn", "PageDown"):
            self._move_to(b.x1, lim[1] - b.height)

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if self._grab_event(ev):
            return
        super().handle_event(ev)
        if ev.kind == EventKind.KEY and not ev.handled and ev.key == "F5":
            if ev.mods == Mod.NONE and self.zoomable:
                self.zoom()
                ev.clear()
            elif ev.mods == Mod.CTRL:
                self.start_keyboard_mode()
                ev.clear()

    def handle_own_mouse(self, ev: Event) -> None:
        if ev.kind != EventKind.MOUSE_DOWN:
            return
        o = self.abs_origin()
        part = self.frame.hit(ev.mouse.x - o.x, ev.mouse.y - o.y)
        if part == CLOSE:
            self._on_close()
        elif part == ZOOM:
            self.zoom()
        elif part == TITLE and ev.double_click and self.zoomable and self.owner is not None:
            self.zoom()  # a double click on the title zooms, as in Turbo Vision
        elif part == TITLE and self.movable and self.owner is not None:
            self._begin_mouse_grab("move", ev)
        elif part in (GROW, GROW_LEFT) and self.owner is not None:
            self._begin_mouse_grab("grow" if part == GROW else "grow_left", ev)
        else:
            return
        ev.clear()

    def _on_close(self) -> None:
        if self.owner is not None:
            self.owner.remove(self)
            self.draw_view()


class Dialog(Window):
    """A window run modally: Esc cancels, Enter fires the focused or default button,
    OK/Cancel/Yes/No end it (see the module)."""

    def __init__(self, bounds: Rect, title: str = "", closeable: bool = True,
                 enter_to_next: bool = False, *, input_grace_ms: int = 0,
                 default_command: int | None = Command.OK):
        super().__init__(bounds, title, closeable, zoomable=False, resizable=False,
                         tileable=False)
        if input_grace_ms < 0:
            raise ValueError("an input grace cannot be negative")
        self.enter_to_next = enter_to_next
        self.state |= State.MODAL
        self._modal_result: int | None = None
        self.default_command: int | None = default_command
        self.input_grace_ms = input_grace_ms

    def end_modal(self, command: int) -> None:
        """End the modal loop with ``command``; only the first result is kept."""
        # The first result wins: events still queued after Esc (or OK) must not
        # overwrite it.
        if self._modal_result is None:
            self._modal_result = command

    def handle_event(self, ev: Event) -> None:
        # A running move/resize owns the keys: Esc and Enter end it; they do
        # not close the dialog or fire the default button.
        if self._grab_event(ev):
            return
        # Pre-empt Esc and the default-button Enter before children.
        if ev.kind == EventKind.KEY:
            if ev.key == "Esc" and ev.mods == Mod.NONE:
                self.end_modal(Command.CANCEL)
                ev.clear()
                return
            if ev.key == "Enter" and ev.mods == Mod.NONE:
                # Let a focused button take Enter first; otherwise fire default.
                super().handle_event(ev)
                if not ev.handled:
                    from .events import command_event
                    from .widgets.button import Button

                    # Enter on a trailing Button never reaches here (the button
                    # took it); a current view outside `data` is a no-op advance.
                    data = [v for v in self._form_fields()
                            if not isinstance(v, Button)]
                    cur = self._focused_leaf()
                    if (self.enter_to_next and data
                            and cur is not data[-1]
                            and cur in data):
                        self._advance_field(cur, data)
                    elif self.default_command is not None:
                        self.handle_event_command(command_event(self.default_command))
                    ev.clear()
                return
        # Commands and broadcasts reach handle_own_command through the Group
        # routing (exactly once); do not call it again here.
        super().handle_event(ev)

    def handle_event_command(self, ev: Event) -> None:
        """Handle a command event by passing it to ``handle_event``."""
        self.handle_event(ev)

    # -- hooks for dialogs whose controls live in nested groups (TabDialog) --

    def _form_fields(self) -> list:
        """The controls Enter-to-next walks, in order."""
        return self._tab_order()

    def _focused_leaf(self):
        """The view that has the focus, whatever the nesting."""
        return self.current

    def _advance_field(self, cur, fields: list) -> None:
        """Move the focus from ``cur`` to the next of ``fields``."""
        self.focus_next()

    def handle_own_command(self, ev: Event) -> None:
        if ev.command in (Command.OK, Command.CANCEL, Command.YES, Command.NO):
            # Affirmative answers need every field to validate first; on
            # failure the dialog stays open and the bad field has focus.
            if ev.command in (Command.OK, Command.YES) and not self.valid(ev.command):
                ev.clear()
                return
            if ev.command in (Command.OK, Command.YES):
                # Accepted: History views next to input lines record their text.
                self.handle_event(broadcast_event(Command.RECORD_HISTORY))
            self.end_modal(ev.command)
            ev.clear()

    def _on_close(self) -> None:
        self.end_modal(Command.CANCEL)
