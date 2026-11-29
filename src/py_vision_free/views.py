# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Views and groups: the tree, drawing, focus and event routing.

Every visible thing is a :class:`View` with bounds relative to its owner. A
:class:`Group` owns children in z-order, draws them back to front with
clipping, and routes events. Key events take three phases (pre-process,
focused chain, post-process) so a button reacts to its Alt-hotkey and a
status line to an F-key even when neither is focused; mouse events go to the
top-most view under the pointer; commands broadcast to every child. The menu
bar is a pre-process view, so its Alt+letter titles win over a status-line key
on the same letter (``docs/KEYS.md``, ``widgets.menu.key_conflicts``).
"""

from __future__ import annotations

from enum import Enum, IntFlag
from typing import TYPE_CHECKING, cast

from .events import Event, EventKind, Mod
from .geometry import Point, Rect
from .screen import DrawContext
from .theme import Style, Theme

if TYPE_CHECKING:
    from .app import Program


class State(IntFlag):
    """State flags of a view (visible, focused, active, disabled, modal, ...)."""

    NONE = 0
    VISIBLE = 1
    FOCUSED = 2
    SELECTED = 4
    ACTIVE = 8
    DISABLED = 16
    MODAL = 32
    CURSOR_VIS = 64


class Option(IntFlag):
    """Option flags of a view (selectable, pre/post-process keys, first click, ...)."""

    NONE = 0
    SELECTABLE = 1
    PRE_PROCESS = 2
    POST_PROCESS = 4
    FIRST_CLICK = 8
    CENTERED = 16
    TILEABLE = 32  # the desktop tile/cascade commands arrange this view


class Phase(Enum):
    """Which pass of a group's event dispatch is running (read by children)."""

    FOCUSED = 0
    PRE_PROCESS = 1
    POST_PROCESS = 2


class Grow(IntFlag):
    """How a view's edges follow its owner when the owner is resized."""

    NONE = 0
    LO_X = 1  # left edge tracks the right side
    LO_Y = 2
    HI_X = 4  # right edge tracks the right side
    HI_Y = 8
    REL = 16  # keep proportional (used for centred dialogs)


class View:
    """Anything drawn on the screen: bounds relative to the owner, state, options, a theme role
    lookup, ``draw`` and ``handle_event``."""

    def __init__(self, bounds: Rect):
        self.owner: Group | None = None
        self.bounds = bounds
        self.state: State = State.VISIBLE
        self.options: Option = Option.NONE
        self.grow_mode: Grow = Grow.NONE
        self.cursor: Point | None = None  # local cursor position, if any
        self.help_ctx: int = 0  # 0 = no specific help context
        self.name: str | None = None  # key in Group.get_data()/set_data()
        self._role_overrides: dict[str, Style] = {}

    # -- tree / geometry ----------------------------------------------------

    @property
    def size(self) -> Point:
        """The view size as a ``Point`` of width and height."""
        return Point(self.bounds.width, self.bounds.height)

    def abs_origin(self) -> Point:
        """Top-left corner in screen coordinates, summed up through the owners."""
        x, y = self.bounds.x1, self.bounds.y1
        owner = self.owner
        while owner is not None:
            x += owner.bounds.x1
            y += owner.bounds.y1
            owner = owner.owner
        return Point(x, y)

    def abs_bounds(self) -> Rect:
        """The view bounds in screen coordinates."""
        o = self.abs_origin()
        return Rect(o.x, o.y, o.x + self.bounds.width, o.y + self.bounds.height)

    def program(self) -> Program:
        """The root of this view's tree. For a view that is not on a program
        (a bare group in a test) the root is the view itself, so the result
        is never None; it is typed as Program because that is the real root."""
        node: View = self
        while node.owner is not None:
            node = node.owner
        return cast("Program", node)

    def command_enabled(self, command: int) -> bool:
        """Is ``command`` enabled on the program this view belongs to? A view
        outside any program sees every command as enabled."""
        check = getattr(self.program(), "command_enabled", None)
        return True if check is None else bool(check(command))

    # -- state --------------------------------------------------------------

    def set_state(self, flag: State, on: bool) -> None:
        """Set or clear a state flag and redraw the view."""
        if on:
            self.state |= flag
        else:
            self.state &= ~flag
        self.draw_view()

    def get_state(self, flag: State) -> bool:
        """True if the given state flag is set."""
        return bool(self.state & flag)

    def is_selectable(self) -> bool:
        """True if the view can take focus: selectable, visible and not disabled."""
        return (
            bool(self.options & Option.SELECTABLE)
            and bool(self.state & State.VISIBLE)
            and not (self.state & State.DISABLED)
        )

    # -- theme / style ------------------------------------------------------

    def theme(self) -> Theme | None:
        """The program theme, or None if the view is not attached to a program."""
        prog = self.program()
        return getattr(prog, "the_theme", None)

    def set_role(self, role: str, style: Style) -> None:
        """Override the style used for ``role`` in this view only."""
        self._role_overrides[role] = style

    def get_style(self, role: str) -> Style:
        """Return the style for ``role``: the override, else the theme, else the default."""
        if role in self._role_overrides:
            return self._role_overrides[role]
        th = self.theme()
        if th is not None:
            return th.style(role)
        return Style()

    # -- drawing ------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        """Draw this view into its clipped context. Override in subclasses."""

    def draw_view(self) -> None:
        """Mark the screen dirty so the loop repaints this turn."""
        prog = self.program()
        screen = getattr(prog, "screen", None)
        if screen is not None:
            screen.dirty = True

    def put_event(self, ev: Event) -> None:
        """Hand an event to the program's queue (processed next loop turn)."""
        prog = self.program()
        put = getattr(prog, "put_event", None)
        if put is not None:
            put(ev)

    def emit_command(self, command: int, info: object | None = None) -> None:
        """Post a command event; ``info`` defaults to this view."""
        from .events import command_event

        self.put_event(command_event(command, info if info is not None else self))

    # -- focus --------------------------------------------------------------

    def focus(self) -> None:
        """Make this view the focused one in all of its owners."""
        if self.owner is not None:
            self.owner.focus_child(self)
            self.owner.focus()

    # -- help context -------------------------------------------------------

    def get_help_ctx(self) -> int:
        """The help context of this view (a group asks its focused child)."""
        return self.help_ctx

    # -- grow / resize ------------------------------------------------------

    def calc_bounds(self, old_owner: Point, new_owner: Point) -> Rect:
        """Compute new bounds when the owner grows from ``old`` to ``new`` size."""
        dx = new_owner.x - old_owner.x
        dy = new_owner.y - old_owner.y
        g = self.grow_mode
        x1, y1, x2, y2 = self.bounds.x1, self.bounds.y1, self.bounds.x2, self.bounds.y2
        if g & Grow.REL:
            if old_owner.x:
                x1 = round(x1 * new_owner.x / old_owner.x)
                x2 = round(x2 * new_owner.x / old_owner.x)
            if old_owner.y:
                y1 = round(y1 * new_owner.y / old_owner.y)
                y2 = round(y2 * new_owner.y / old_owner.y)
            return Rect(x1, y1, x2, y2)
        if g & Grow.LO_X:
            x1 += dx
        if g & Grow.HI_X:
            x2 += dx
        if g & Grow.LO_Y:
            y1 += dy
        if g & Grow.HI_Y:
            y2 += dy
        return Rect(x1, y1, x2, y2)

    def change_bounds(self, new_bounds: Rect) -> None:
        """Set new bounds and redraw."""
        self.bounds = new_bounds
        self.draw_view()

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        """Default view handles nothing."""

    def valid(self, command: int) -> bool:
        """May the owner act on ``command`` (e.g. close with OK)? Default yes."""
        return True


def _value_property(view: View) -> property | None:
    """The ``value`` property of the view's class, if it has one (a plain
    attribute named ``value`` does not make a form field)."""
    attr = getattr(type(view), "value", None)
    return attr if isinstance(attr, property) else None


class Group(View):
    """A view that owns child views in z-order, draws them clipped and routes events to them (three
    key phases, see the module)."""

    def __init__(self, bounds: Rect):
        super().__init__(bounds)
        self.children: list[View] = []
        self.current: View | None = None
        self.phase: Phase = Phase.FOCUSED  # pass of the dispatch in progress

    # -- insertion ----------------------------------------------------------

    def insert(self, view: View) -> None:
        """Add a view in front; it takes focus if it is selectable and nothing else has it."""
        if view in self.children:
            return  # already a child: a second copy would draw and handle twice
        view.owner = self
        self.children.insert(0, view)  # front of z-order
        if view.is_selectable() and self.current is None:
            self.focus_child(view)

    def remove(self, view: View) -> None:
        """Remove a child; if it was current, focus moves to the first selectable child."""
        if view in self.children:
            self.children.remove(view)
            view.owner = None
            if self.current is view:
                self.current = self._first_selectable()
                if self.current is not None and self.get_state(State.FOCUSED):
                    self.current.set_state(State.FOCUSED, True)

    def _first_selectable(self) -> View | None:
        for c in reversed(self.children):  # draw/tab order
            if c.is_selectable():
                return c
        return None

    # -- focus --------------------------------------------------------------

    def focus_child(self, child: View) -> None:
        """Make ``child`` the current child and move the focused state to it."""
        if child is self.current:
            if self.get_state(State.FOCUSED):
                child.set_state(State.FOCUSED, True)
            return
        if self.current is not None and self.get_state(State.FOCUSED):
            self.current.set_state(State.FOCUSED, False)
        self.current = child
        if child is not None and self.get_state(State.FOCUSED):
            child.set_state(State.FOCUSED, True)

    def set_state(self, flag: State, on: bool) -> None:
        """Set a state flag; a focus change is passed on to the current child."""
        super().set_state(flag, on)
        if flag & State.FOCUSED and self.current is not None:
            self.current.set_state(State.FOCUSED, on)

    def _tab_order(self) -> list[View]:
        # Visual/tab order is the reverse of the z-order list.
        return [c for c in reversed(self.children) if c.is_selectable()]

    def focus_next(self, backward: bool = False) -> None:
        """Move focus to the next (or previous) selectable child in tab order."""
        order = self._tab_order()
        if not order:
            return
        if self.current in order:
            i = order.index(self.current)
            i = (i - 1 if backward else i + 1) % len(order)
        else:
            i = 0
        self.focus_child(order[i])

    # -- drawing ------------------------------------------------------------

    def draw_background(self, ctx: DrawContext) -> None:
        """Groups with their own backdrop override this."""

    def draw(self, ctx: DrawContext) -> None:
        self.draw_background(ctx)
        for child in reversed(self.children):  # back to front
            if not (child.state & State.VISIBLE):
                continue
            corigin = Point(ctx.origin.x + child.bounds.x1, ctx.origin.y + child.bounds.y1)
            cbounds = Rect(corigin.x, corigin.y,
                           corigin.x + child.bounds.width, corigin.y + child.bounds.height)
            cclip = cbounds.intersect(ctx.clip)
            if cclip.is_empty():
                continue
            child.draw(DrawContext(ctx.buffer, corigin, cclip))

    # -- mouse hit test -----------------------------------------------------

    def _child_at(self, p: Point) -> View | None:
        for child in self.children:  # front to back
            if not (child.state & State.VISIBLE):
                continue
            if child.abs_bounds().contains(p):
                return child
        return None

    # -- event routing ------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind in (EventKind.KEY, EventKind.PASTE, EventKind.COMMAND):
            self._route_focused(ev)
        elif ev.kind == EventKind.BROADCAST:
            self._route_broadcast(ev)
        elif ev.kind in (EventKind.MOUSE_DOWN, EventKind.MOUSE_UP,
                         EventKind.MOUSE_MOVE, EventKind.MOUSE_WHEEL,
                         EventKind.MOUSE_AUTO):
            self._route_mouse(ev)

    def _route_focused(self, ev: Event) -> None:
        """Key and command events: pre-process views, the current view, then
        post-process views; stop as soon as one handles the event. The phase
        is left at the last pass visited."""
        self.phase = Phase.PRE_PROCESS
        for c in list(self.children):
            if c.options & Option.PRE_PROCESS and not c.state & State.DISABLED:
                c.handle_event(ev)
                if ev.handled:
                    return
        self.phase = Phase.FOCUSED
        cur = self.current
        if cur is not None and not cur.state & State.DISABLED:
            cur.handle_event(ev)
            if ev.handled:
                return
        self.phase = Phase.POST_PROCESS
        for c in list(self.children):
            if c.options & Option.POST_PROCESS and not c.state & State.DISABLED:
                c.handle_event(ev)
                if ev.handled:
                    return
        if ev.kind == EventKind.COMMAND:
            self.handle_own_command(ev)
        # Group-level Tab focus movement.
        elif ev.kind == EventKind.KEY and ev.key == "Tab":
            self.focus_next(backward=bool(ev.mods & Mod.SHIFT))
            ev.clear()

    def _route_broadcast(self, ev: Event) -> None:
        """Broadcasts reach every child (even disabled ones) in the focused
        phase, whatever their pre/post-process options."""
        self.phase = Phase.FOCUSED
        for c in list(self.children):
            c.handle_event(ev)
            if ev.handled:
                return
        self.handle_own_command(ev)

    def _route_mouse(self, ev: Event) -> None:
        self.phase = Phase.FOCUSED
        target = self._child_at(ev.mouse)
        if target is not None and not target.state & State.DISABLED:
            if (ev.kind == EventKind.MOUSE_DOWN and target.is_selectable()
                    and target is not self.current):
                self.focus_child(target)
            target.handle_event(ev)
            if ev.handled:
                return
        self.handle_own_mouse(ev)

    def get_help_ctx(self) -> int:
        """The focused leaf's context; falls back to this group's own."""
        if self.current is not None:
            h = self.current.get_help_ctx()
            if h != 0:
                return h
        return self.help_ctx

    def valid(self, command: int) -> bool:
        """True if every child accepts ``command``; the first child that does
        not is focused and ends the walk."""
        for c in self._tab_order() + [c for c in self.children if not c.is_selectable()]:
            if not c.valid(command):
                if c.is_selectable():
                    self.focus_child(c)
                return False
        return True

    # -- form data ----------------------------------------------------------

    def _named_views(self) -> list[View]:
        found: list[View] = []
        for c in self._tab_order() + [c for c in self.children if not c.is_selectable()]:
            if c.name is not None:
                found.append(c)
            if isinstance(c, Group):
                found.extend(c._named_views())
        return found

    def _unique_named_views(self) -> list[View]:
        views = self._named_views()
        seen: set[str] = set()
        for v in views:
            if v.name is None:
                continue  # _named_views never returns an unnamed view
            if v.name in seen:
                raise ValueError(f"duplicate field name: {v.name!r}")
            seen.add(v.name)
        return views

    def get_data(self) -> dict[str, object]:
        """Map each named field's name to its value; unnamed views are skipped.
        A field is a view with ``get_value()`` or, failing that, a ``value``
        property (Memo, Editor, the clusters, ComboBox)."""
        data: dict[str, object] = {}
        for v in self._unique_named_views():
            getter = getattr(v, "get_value", None)
            if v.name is None:
                continue
            if callable(getter):
                data[v.name] = getter()
            elif _value_property(v) is not None:
                data[v.name] = v.value  # type: ignore[attr-defined]
        return data

    def set_data(self, data: dict[str, object]) -> None:
        """Fill named fields from ``data``; unknown keys are ignored. The
        counterpart of ``get_data``: ``set_value()`` or a writable ``value``."""
        for v in self._unique_named_views():
            if v.name not in data:
                continue
            setter = getattr(v, "set_value", None)
            prop = _value_property(v)
            if callable(setter):
                setter(data[v.name])
            elif prop is not None and prop.fset is not None:
                v.value = data[v.name]  # type: ignore[attr-defined]
            else:
                continue
            v.draw_view()

    def handle_own_command(self, ev: Event) -> None:
        """Override to react to a command no child consumed."""

    def handle_own_mouse(self, ev: Event) -> None:
        """Override to react to a mouse event no child consumed."""

    # -- resize -------------------------------------------------------------

    def change_bounds(self, new_bounds: Rect) -> None:
        """Set new bounds and, if the size changed, re-lay out the children."""
        old = Point(self.bounds.width, self.bounds.height)
        super().change_bounds(new_bounds)
        new = Point(new_bounds.width, new_bounds.height)
        if old != new:
            for child in self.children:
                child.change_bounds(child.calc_bounds(old, new))
