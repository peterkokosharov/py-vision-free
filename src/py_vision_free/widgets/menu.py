# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Menu bar, pull-down and popup menus, status line and info line.

A menu is a list of :class:`MenuItem`. An item is a command, a separator
(``"-"``) or the head of a nested submenu (``submenu=[...]``); an optional
``shortcut`` text is shown right-aligned and only reminds, it binds no key.
The open boxes (pull-down plus any nested submenus) are drawn by the program
on top of everything, each with a shadow.

The status line (the bottom row, as in Turbo Vision) shows key hints on the
left and, after them, named *segments*: short indicators such as
``model │ ctx 42% │ link ● │ busy``, packed against the right edge (or placed
after the hints with ``align="left"``). See :meth:`StatusLine.set_segment`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..events import Command, Event, EventKind, Mod, key_spec
from ..geometry import Rect
from ..icons import expand_icons
from ..screen import DrawContext
from ..text import ARROW_RIGHT, BOX_SINGLE, cut_to_width, parse_hotkey, str_width
from ..views import Option, View

if TYPE_CHECKING:
    from ..app import Program


class SubMenu:
    """A titled list of menu items: a pull-down of the menu bar or a submenu."""

    def __init__(self, title: str, items: list[MenuItem]):
        self.display, self.hotkey, self.hot_index = parse_hotkey(title)
        self.items = items


class MenuItem:
    """One menu line: a command, a separator, or the head of a submenu.

    ``shortcut`` is a right-aligned reminder such as ``"Ctrl-S"``. ``submenu``
    is a list of items (or a :class:`SubMenu`); such an item opens that menu to
    its right and carries no command of its own. ``help_ctx`` is the help context
    id that F1 uses while the item is highlighted (0 = none).
    """

    def __init__(self, text: str, command: int = 0, enabled: bool = True, *,
                 shortcut: str = "", submenu: list[MenuItem] | SubMenu | None = None,
                 help_ctx: int = 0):
        self.display, self.hotkey, self.hot_index = parse_hotkey(text)
        self.command = command
        self._enabled = enabled
        self.command_off = False  # set from the program's command set
        self.is_separator = text == "-"
        self.shortcut = shortcut
        self.help_ctx = help_ctx  # F1 on this item opens the help topic of this context
        if submenu is None or isinstance(submenu, SubMenu):
            self.submenu: SubMenu | None = submenu
        else:
            self.submenu = SubMenu(text, list(submenu))

    @property
    def has_submenu(self) -> bool:
        """Return True if the item opens a submenu."""
        return self.submenu is not None

    @property
    def suffix(self) -> str:
        """The right-hand text: an arrow for a submenu, else the shortcut."""
        return ARROW_RIGHT if self.submenu is not None else self.shortcut

    @property
    def enabled(self) -> bool:
        """Usable: not disabled by hand and its command is not switched off. A
        submenu head is usable only while something in its submenu is."""
        if not self._enabled or self.command_off:
            return False
        if self.submenu is not None:
            return any(not it.is_separator and it.enabled for it in self.submenu.items)
        return True

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value


def _walk(items: list[MenuItem]):
    """Every item, nested submenu items included."""
    for it in items:
        yield it
        if it.submenu is not None:
            yield from _walk(it.submenu.items)


class MenuBox(View):
    """A list of items, drawn as a framed box (the program adds the shadow)."""

    def __init__(self, submenu: SubMenu, x: int, y: int):
        items = submenu.items
        label_w = max((str_width(it.display) for it in items if not it.is_separator),
                      default=4)
        suffix_w = max((str_width(it.suffix) for it in items if not it.is_separator),
                       default=0)
        width = label_w + (2 + suffix_w if suffix_w else 0) + 4
        height = len(items) + 2
        super().__init__(Rect(x, y, x + width, y + height))
        self.submenu = submenu
        self.sub: MenuBox | None = None  # the nested box open from this one
        self.focused = self._first_enabled()

    def _first_enabled(self) -> int:
        for i, it in enumerate(self.submenu.items):
            if it.enabled and not it.is_separator:
                return i
        return 0

    def move(self, delta: int) -> None:
        """Move focus by ``delta`` items, wrapping and skipping disabled items and separators."""
        n = len(self.submenu.items)
        i = self.focused
        for _ in range(n):
            i = (i + delta) % n
            it = self.submenu.items[i]
            if it.enabled and not it.is_separator:
                self.focused = i
                return

    def current_item(self) -> MenuItem | None:
        """The focused menu item, or None."""
        if 0 <= self.focused < len(self.submenu.items):
            return self.submenu.items[self.focused]
        return None

    def get_help_ctx(self) -> int:
        """The help context of the highlighted item."""
        item = self.current_item()
        return item.help_ctx if item is not None else 0

    def draw(self, ctx: DrawContext) -> None:
        body = self.get_style("menubox")
        sel = self.get_style("menubox.selected")
        hot = self.get_style("menu.hotkey")
        disabled = self.get_style("menu.disabled")
        frame = self.get_style("window.frame")
        box = BOX_SINGLE
        w, h = self.bounds.width, self.bounds.height
        ctx.fill(Rect(1, 1, w - 1, h - 1), " ", body)
        ctx.put(0, 0, box["tl"], frame)
        ctx.put(w - 1, 0, box["tr"], frame)
        ctx.put(0, h - 1, box["bl"], frame)
        ctx.put(w - 1, h - 1, box["br"], frame)
        ctx.hline(1, 0, w - 2, box["h"], frame)
        ctx.hline(1, h - 1, w - 2, box["h"], frame)
        ctx.vline(0, 1, h - 2, box["v"], frame)
        ctx.vline(w - 1, 1, h - 2, box["v"], frame)
        for i, item in enumerate(self.submenu.items):
            row = 1 + i
            if item.is_separator:
                ctx.hline(1, row, w - 2, box["h"], frame)
                continue
            style = sel if i == self.focused else (body if item.enabled else disabled)
            ctx.fill(Rect(1, row, w - 1, row + 1), " ", style)
            ctx.write_text(2, row, item.display, style)
            suffix = item.suffix
            if suffix:  # right-aligned, one blank column before the frame
                ctx.write_text(w - 2 - str_width(suffix), row, suffix, style)
            if item.hotkey is not None and item.enabled and i != self.focused:
                if 0 <= item.hot_index < len(item.display):
                    ctx.put(2 + item.hot_index, row, item.display[item.hot_index], hot)


class _MenuChain:
    """The open boxes of a menu (a pull-down and its nested submenus) and the
    keys and clicks that drive them. The program draws ``boxes[0]`` and its
    ``sub`` chain; a subclass says what choosing, closing and Left/Right at
    the first level mean."""

    boxes: list[MenuBox]
    # Supplied by View, the class this mixin is combined with (annotations only).
    program: Callable[[], Program]
    draw_view: Callable[[], None]
    command_enabled: Callable[[int], bool]
    handle_event: Callable[[Event], None]

    # -- hooks --------------------------------------------------------------

    def _chosen(self, item: MenuItem) -> None:
        raise NotImplementedError

    def _closed(self) -> None:
        raise NotImplementedError

    def _horizontal(self, delta: int) -> None:
        """Left or Right at the first level."""

    # -- geometry -----------------------------------------------------------

    def _make_box(self, submenu: SubMenu, x: int, y: int) -> MenuBox:
        box = MenuBox(submenu, x, y)
        box.owner = self.program()  # absolute coordinates; theme lookup
        return box

    def _fit(self, box: MenuBox, x: int, y: int) -> None:
        """Place ``box`` at (x, y), moved so it lies on the screen."""
        prog = self.program()
        b = box.bounds
        sw, sh = prog.bounds.width, prog.bounds.height
        x = max(0, min(x, sw - b.width))
        y = max(0, min(y, sh - b.height))
        box.bounds = Rect(x, y, x + b.width, y + b.height)

    def _publish(self) -> None:
        prog = self.program()
        if prog is not None and hasattr(prog, "menu_popup"):
            prog.menu_popup = self.boxes[0] if self.boxes else None
        self.draw_view()

    # -- opening and closing boxes ------------------------------------------

    def _open_root(self, submenu: SubMenu, x: int, y: int) -> None:
        box = self._make_box(submenu, x, y)
        self._fit(box, x, y)
        self.boxes = [box]
        self._publish()

    def _open_sub(self) -> bool:
        """Open the submenu of the focused item to its right (or to its left
        when there is no room). False if the item has none or is disabled."""
        box = self.boxes[-1]
        item = box.current_item()
        if item is None or item.submenu is None or not item.enabled:
            return False
        r = box.abs_bounds()
        sub = self._make_box(item.submenu, r.x2, r.y1 + box.focused)
        sw = self.program().bounds.width
        x = r.x2 if r.x2 + sub.bounds.width <= sw else r.x1 - sub.bounds.width
        self._fit(sub, x, r.y1 + box.focused)  # first item on the parent item's row
        box.sub = sub
        self.boxes.append(sub)
        self._publish()
        return True

    def _pop(self) -> None:
        """Close the innermost box (the whole menu if it is the only one)."""
        self.boxes.pop()
        if not self.boxes:
            self._closed()
            return
        self.boxes[-1].sub = None
        self._publish()

    def _truncate(self, count: int) -> None:
        del self.boxes[count:]
        self.boxes[-1].sub = None

    def _activate(self, item: MenuItem | None) -> None:
        if item is None or item.is_separator or not item.enabled:
            self._closed()  # a disabled item never acts; the menu just closes
            return
        if item.submenu is not None:
            self._open_sub()
        elif item.command and self.command_enabled(item.command):
            self._chosen(item)

    # -- input --------------------------------------------------------------

    def _chain_key(self, ev: Event) -> None:
        """Handle a key while boxes are open; the key is always consumed."""
        box = self.boxes[-1]
        key = ev.key
        if key == "Esc":
            self._pop()
        elif key == "Down":
            box.move(1)
            box.draw_view()
        elif key == "Up":
            box.move(-1)
            box.draw_view()
        elif key == "Left":
            if len(self.boxes) > 1:
                self._pop()
            else:
                self._horizontal(-1)
        elif key == "Right":
            if not self._open_sub():
                self._horizontal(1)
        elif key == "Enter":
            self._activate(box.current_item())
        else:
            for i, item in enumerate(box.submenu.items):
                if (item.enabled and not item.is_separator and item.hotkey is not None
                        and key == item.hotkey):
                    box.focused = i
                    self._activate(item)
                    break
        ev.clear()

    def _chain_mouse(self, ev: Event) -> bool:
        """A press inside one of the boxes (the topmost wins): True if used."""
        for idx in range(len(self.boxes) - 1, -1, -1):
            box = self.boxes[idx]
            if not box.abs_bounds().contains(ev.mouse):
                continue
            row = ev.mouse.y - box.abs_origin().y - 1
            items = box.submenu.items
            if 0 <= row < len(items):
                item = items[row]
                if item.is_separator or not item.enabled:
                    self._closed()  # a disabled item never acts; the menu just closes
                    return True
                self._truncate(idx + 1)
                box.focused = row
                self._publish()
                self._activate(item)
            return True
        return False


class MenuBar(_MenuChain, View):
    """The menu bar. Its entries are :class:`SubMenu` titles that drop down, or
    plain :class:`MenuItem` entries that run a command when chosen."""

    def __init__(self, bounds: Rect, submenus: list[SubMenu | MenuItem]):
        super().__init__(bounds)
        self.submenus = submenus
        self.options |= Option.PRE_PROCESS
        self.active = False
        self.open_index = -1
        self.boxes = []

    @property
    def box(self) -> MenuBox | None:
        """The pull-down box, or None."""
        return self.boxes[0] if self.boxes else None

    # -- geometry of the titles --------------------------------------------

    def _title_positions(self) -> list[tuple[int, int, SubMenu | MenuItem]]:
        out: list[tuple[int, int, SubMenu | MenuItem]] = []
        x = 1
        for sm in self.submenus:
            tw = str_width(sm.display) + 2
            out.append((x, tw, sm))
            x += tw + 1
        return out

    def draw(self, ctx: DrawContext) -> None:
        base = self.get_style("menu")
        sel = self.get_style("menu.selected")
        hot = self.get_style("menu.hotkey")
        grey = self.get_style("menu.disabled")
        ctx.fill(Rect(0, 0, self.bounds.width, 1), " ", base)
        for i, (x, tw, sm) in enumerate(self._title_positions()):
            current = self.active and i == self.open_index
            off = isinstance(sm, MenuItem) and not sm.enabled
            style = sel if current else (grey if off else base)
            ctx.fill(Rect(x, 0, x + tw, 1), " ", style)
            ctx.write_text(x + 1, 0, sm.display, style)
            if sm.hotkey is not None and not current and not off:
                if 0 <= sm.hot_index < len(sm.display):
                    ctx.put(x + 1 + sm.hot_index, 0, sm.display[sm.hot_index], hot)

    # -- open / close -------------------------------------------------------

    def sync_commands(self) -> None:
        """Copy the program's command set into the items (nested ones too);
        redraw on change."""
        changed = False
        for sm in self.submenus:
            for it in (_walk(sm.items) if isinstance(sm, SubMenu) else (sm,)):
                if it.command:
                    off = not self.command_enabled(it.command)
                    if off != it.command_off:
                        it.command_off = off
                        changed = True
        if changed:
            self.draw_view()

    def open(self, index: int) -> None:
        """Open the menu at ``index`` (wrapping round the titles)."""
        if not self.submenus:
            return
        self.sync_commands()
        index %= len(self.submenus)
        x, _, entry = self._title_positions()[index]
        self.active = True
        self.open_index = index
        prog = self.program()
        if hasattr(prog, "menu_controller"):
            prog.menu_controller = self
        if isinstance(entry, SubMenu):
            self._open_root(entry, x, 1)
        else:
            self.boxes = []  # a command entry: highlighted, nothing drops down
            self._publish()

    def close(self) -> None:
        """Close all open menus and deactivate the bar."""
        self.active = False
        self.open_index = -1
        self.boxes = []
        prog = self.program()
        if hasattr(prog, "menu_controller"):
            prog.menu_controller = None
        self._publish()

    # -- _MenuChain hooks ---------------------------------------------------

    def _chosen(self, item: MenuItem) -> None:
        cmd = item.command
        self.close()
        self.emit_command(cmd)

    def _closed(self) -> None:
        self.close()

    def _horizontal(self, delta: int) -> None:
        self.open(self.open_index + delta)

    # -- events -------------------------------------------------------------

    def _run_entry(self, entry: MenuItem) -> None:
        """A command entry of the bar was picked by hot key or mouse."""
        self.sync_commands()
        if entry.enabled and entry.command and self.command_enabled(entry.command):
            self.emit_command(entry.command)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.BROADCAST and ev.command == Command.COMMAND_SET_CHANGED:
            self.sync_commands()
            return
        if self.active:
            self._handle_active(ev)
            return
        if ev.kind == EventKind.KEY:
            if ev.key == "F10" and ev.mods == Mod.NONE:
                self.open(0)
                ev.clear()
                return
            if ev.mods & Mod.ALT:
                for i, sm in enumerate(self.submenus):
                    if sm.hotkey is not None and ev.key == sm.hotkey:
                        if isinstance(sm, SubMenu):
                            self.open(i)
                        else:
                            self._run_entry(sm)
                        ev.clear()
                        return
        elif ev.kind == EventKind.MOUSE_DOWN and ev.mouse.y == self.abs_origin().y:
            ox = self.abs_origin().x
            for i, (x, tw, sm) in enumerate(self._title_positions()):
                if ox + x <= ev.mouse.x < ox + x + tw:
                    if isinstance(sm, SubMenu):
                        self.open(i)
                    else:
                        self._run_entry(sm)
                    ev.clear()
                    return

    def _handle_active(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY:
            if self.boxes:
                self._chain_key(ev)
                return
            # A command entry is highlighted: Enter runs it, Left/Right move on.
            entry = self.submenus[self.open_index]
            if ev.key == "Esc":
                self.close()
            elif ev.key == "Left":
                self.open(self.open_index - 1)
            elif ev.key == "Right":
                self.open(self.open_index + 1)
            elif ev.key == "Enter" and isinstance(entry, MenuItem):
                if entry.enabled and entry.command and self.command_enabled(entry.command):
                    self._chosen(entry)
            ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN:
            if not self._chain_mouse(ev):
                self.close()  # a press outside every box closes the menu
            ev.clear()


class MenuPopup(_MenuChain, View):
    """A menu box shown at a point that answers with the chosen command.

    Use :meth:`py_vision_free.app.Program.popup_menu`; this class is the state it
    drives. While it is open it takes every key and mouse press (the program
    hands them to it first), so nothing behind it, not even a modal view or
    the menu bar, sees them.
    """

    def __init__(self, program, at, items: list[MenuItem]):
        super().__init__(Rect(0, 0, 0, 0))
        self.owner = program  # theme and command-set lookups; not in the tree
        self.items = items
        self.at_x, self.at_y = (at.x, at.y) if hasattr(at, "x") else at
        self.boxes = []
        self.result: int | None = None
        self.done = False

    def start(self) -> None:
        """Refresh the enabled state of the commands and open the popup at its position."""
        for it in _walk(self.items):
            if it.command:
                it.command_off = not self.command_enabled(it.command)
        self._open_root(SubMenu("", self.items), self.at_x, self.at_y)

    # -- _MenuChain hooks ---------------------------------------------------

    def _chosen(self, item: MenuItem) -> None:
        self.result = item.command
        self._closed()

    def _closed(self) -> None:
        self.boxes = []
        self.done = True
        self._publish()

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if self.done or not self.boxes:
            return
        if ev.kind == EventKind.KEY:
            self._chain_key(ev)
        elif ev.kind == EventKind.MOUSE_DOWN:
            if not self._chain_mouse(ev):
                self._closed()  # a press outside closes the popup, nothing else sees it
            ev.clear()
        elif ev.kind in (EventKind.MOUSE_UP, EventKind.MOUSE_MOVE, EventKind.MOUSE_WHEEL,
                         EventKind.MOUSE_AUTO):
            ev.clear()


class StatusItem:
    """One status-line hint: a label, the key that fires it (e.g. ``"Alt+X"``) and its command."""

    def __init__(self, label: str, key: str, command: int):
        self.label = expand_icons(label)
        self.key_name, self.key_mods = key_spec(key) if key else ("", Mod.NONE)
        self.command = command


class StatusDef:
    """Status items shown while the focused help context is in
    ``min_ctx..max_ctx`` (inclusive)."""

    def __init__(self, min_ctx: int, max_ctx: int, items: list[StatusItem]):
        self.min_ctx = min_ctx
        self.max_ctx = max_ctx
        self.items = items


class StatusSegment:
    """A named indicator on the status line; read it, change it through
    :meth:`StatusLine.set_segment`. ``parts`` are ``(text, role)`` pairs."""

    __slots__ = ("name", "parts", "align", "priority", "min_width", "command")

    def __init__(self, name: str, parts: list[tuple[str, str]], align: str, priority: int,
                 min_width: int, command: int):
        self.name = name
        self.parts = parts
        self.align = align
        self.priority = priority
        self.min_width = min_width
        self.command = command

    @property
    def text(self) -> str:
        """The plain text of the segment, all parts joined."""
        return "".join(t for t, _r in self.parts)

    @property
    def width(self) -> int:
        """The display width of the segment's text."""
        return str_width(self.text)

    def _key(self) -> tuple:
        return (self.parts, self.align, self.priority, self.min_width, self.command)


def _cut_parts(parts: list[tuple[str, str]], width: int) -> list[tuple[str, str]]:
    """``parts`` cut to ``width`` columns, the last of them an ellipsis."""
    out: list[tuple[str, str]] = []
    room = width - 1
    for text, role in parts:
        if room <= 0:
            break
        piece = cut_to_width(text, room)
        if piece:
            out.append((piece, role))
        room -= str_width(piece)
        if piece != text:
            break
    role = out[-1][1] if out else (parts[0][1] if parts else "status")
    return out + [("…", role)]


class StatusLine(View):
    """A status line. ``items`` is either a plain list of :class:`StatusItem`
    (always shown) or a list of :class:`StatusDef` ranges; the first range
    that covers the focused help context wins (none matching = empty line).

    Segments (see :meth:`set_segment`) follow the items: left ones right after
    them, right ones packed against the right edge, each padded by a blank on
    both sides, neighbours on a side separated by ``│``. When the row is too
    narrow, the segment with the lowest priority (the later one on a tie) is
    cut to fit when it has a ``min_width`` it can keep, else dropped, until the
    row fits. Items are never dropped (they are cut at the edge)."""

    def __init__(self, bounds: Rect, items: list[StatusItem] | list[StatusDef]):
        super().__init__(bounds)
        if items and isinstance(items[0], StatusDef):
            self.defs: list[StatusDef] = list(items)
        else:
            self.defs = [StatusDef(0, 0xFFFF, list(items))]  # type: ignore[arg-type]
        self.help_ctx = 0  # the context the current items were chosen for
        self.items: list[StatusItem] = self._find_items(self.help_ctx)
        self._segments: dict[str, StatusSegment] = {}  # in order of first insertion
        self.options |= Option.POST_PROCESS  # F-keys after the focus chain

    # -- segments -------------------------------------------------------------

    def set_segment(self, name: str, text: str | list[tuple[str, str]], role: str = "status",
                    *, align: str = "right", priority: int = 0, min_width: int = 0,
                    command: int = 0) -> None:
        """Add or change the segment ``name``. ``text`` is a string shown in
        ``role``, or a list of ``(text, role)`` parts (``[("link ", "status"),
        ("●", "status.ok")]``). ``align`` is ``"right"`` or ``"left"``; a higher
        ``priority`` survives a narrow row longer; ``min_width`` > 0 lets the
        segment be cut (with ``…``) down to that many columns instead of being
        dropped; a click on it emits ``command`` (0: none). A changed segment
        keeps its place; nothing is redrawn when nothing changed. Text is
        outside data: controls become a placeholder, line breaks blanks."""
        from .transcript import sanitise  # local: transcript pulls in more widgets

        if align not in ("left", "right"):
            raise ValueError(f"align must be 'left' or 'right', not {align!r}")
        raw = [(text, role)] if isinstance(text, str) else list(text)
        parts = [(sanitise(t, single_line=True), r) for t, r in raw]
        parts = [p for p in parts if p[0]]
        seg = StatusSegment(name, parts, align, priority, min_width, command)
        old = self._segments.get(name)
        if old is not None and old._key() == seg._key():
            return
        self._segments[name] = seg  # an existing key keeps its position
        self.draw_view()

    def remove_segment(self, name: str) -> bool:
        """Remove a segment; False when there is none of that name."""
        if self._segments.pop(name, None) is None:
            return False
        self.draw_view()
        return True

    def segment(self, name: str) -> StatusSegment | None:
        """The segment called ``name``, or None."""
        return self._segments.get(name)

    def segment_names(self) -> list[str]:
        """The names of all segments, in order."""
        return list(self._segments)

    def _segment_layout(self) -> list[tuple[int, int, StatusSegment, list[tuple[str, str]]]]:
        """``(x, width, segment, parts to draw)`` for every segment shown;
        ``width`` includes the blank on each side."""
        items = self._layout()
        used = items[-1][0] + items[-1][1] if items else 0
        segs = [s for s in self._segments.values() if s.parts]
        shown = {s.name: s.width for s in segs}

        def side(align: str) -> list[StatusSegment]:
            return [s for s in segs if s.align == align and s.name in shown]

        def needed() -> int:
            total = used
            left, right = side("left"), side("right")
            total += sum(shown[s.name] + 3 for s in left)  # "│" + blank + text + blank
            if left and not used:
                total -= 1  # nothing before the first: no separator
            if right:
                total += sum(shown[s.name] + 2 for s in right) + len(right) - 1
            return total

        order = sorted(range(len(segs)), key=lambda k: (segs[k].priority, -k))
        for k in order:
            excess = needed() - self.bounds.width
            if excess <= 0:
                break
            seg = segs[k]
            target = shown[seg.name] - excess
            if seg.min_width > 0 and target >= seg.min_width:
                shown[seg.name] = target
            else:
                del shown[seg.name]

        def parts_of(seg: StatusSegment) -> list[tuple[str, str]]:
            if shown[seg.name] >= seg.width:
                return seg.parts
            return _cut_parts(seg.parts, shown[seg.name])

        out = []
        x = used
        for seg in side("left"):
            if x > 0:
                x += 1  # the separator
            parts = parts_of(seg)
            w = sum(str_width(t) for t, _r in parts) + 2
            out.append((x, w, seg, parts))
            x += w
        right = [(seg, parts_of(seg)) for seg in side("right")]
        widths = [sum(str_width(t) for t, _r in p) + 2 for _s, p in right]
        x = self.bounds.width - (sum(widths) + max(0, len(right) - 1))
        for (seg, parts), w in zip(right, widths, strict=True):
            out.append((x, w, seg, parts))
            x += w + 1
        return out

    def _find_items(self, ctx: int) -> list[StatusItem]:
        for d in self.defs:
            if d.min_ctx <= ctx <= d.max_ctx:
                return d.items
        return []

    def set_items(self, items: list[StatusItem]) -> None:
        """Replace the items (a screen switch); redraw if they differ."""
        items = list(items)
        if items != self.items or len(self.defs) != 1:
            self.defs = [StatusDef(0, 0xFFFF, items)]
            self.items = items
            self.draw_view()

    def update(self) -> None:
        """Re-pick the items for the focused help context; redraw on change."""
        prog = self.program()
        get = getattr(prog, "get_help_ctx", None)
        ctx = get() if get is not None else 0
        if ctx != self.help_ctx:
            self.help_ctx = ctx
            self.items = self._find_items(ctx)
            self.draw_view()

    def _layout(self) -> list[tuple[int, int, StatusItem]]:
        out: list[tuple[int, int, StatusItem]] = []
        x = 0
        for it in self.items or []:
            w = str_width(it.label) + 2
            out.append((x, w, it))
            x += w
        return out

    def draw(self, ctx: DrawContext) -> None:
        base = self.get_style("status")
        hot = self.get_style("status.hotkey")
        grey = self.get_style("status.disabled")
        ctx.fill(Rect(0, 0, self.bounds.width, 1), " ", base)
        for x, _w, it in self._layout():
            disp, hotkey, hidx = parse_hotkey(it.label)
            off = not self.command_enabled(it.command)
            ctx.write_text(x + 1, 0, cut_to_width(disp, self.bounds.width - x - 1),
                           grey if off else base)
            if hotkey is not None and not off and 0 <= hidx < len(disp):
                ctx.put(x + 1 + hidx, 0, disp[hidx], hot)
        first_right = True
        for x, _w, seg, parts in self._segment_layout():
            if seg.align == "left" and x > 0 or seg.align == "right" and not first_right:
                ctx.put(x - 1, 0, "│", base)
            first_right = first_right and seg.align != "right"
            col = x + 1
            for text, role in parts:
                col += ctx.write_text(col, 0, text, self.get_style(role))

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.BROADCAST and ev.command == Command.COMMAND_SET_CHANGED:
            self.draw_view()  # redraw the items with their new grey/normal look
        elif ev.kind == EventKind.KEY:
            for it in self.items or []:
                if it.key_name and ev.key == it.key_name and ev.mods == it.key_mods:
                    if self.command_enabled(it.command):
                        self.emit_command(it.command)
                        ev.clear()
                    return  # a disabled item's key is inert
        elif ev.kind == EventKind.MOUSE_DOWN and ev.mouse.y == self.abs_origin().y:
            ox = self.abs_origin().x
            for x, w, it in self._layout():
                if ox + x <= ev.mouse.x < ox + x + w:
                    if self.command_enabled(it.command):
                        self.emit_command(it.command)
                    ev.clear()
                    return
            for x, w, seg, _parts in self._segment_layout():
                if ox + x <= ev.mouse.x < ox + x + w:
                    if seg.command and self.command_enabled(seg.command):
                        self.emit_command(seg.command)
                    ev.clear()
                    return


class InfoLine(View):
    """A one-line information bar (a menu bar with no menu)."""

    def __init__(self, bounds: Rect, text: str = "", role: str = "menu"):
        super().__init__(bounds)
        self.text = text
        self.role = role

    def set_text(self, text: str) -> None:
        """Set the text shown and redraw."""
        self.text = text
        self.draw_view()

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style(self.role)
        ctx.fill(Rect(0, 0, self.bounds.width, 1), " ", style)
        ctx.write_text(1, 0, cut_to_width(self.text, self.bounds.width - 1), style)


def key_conflicts(menu_bar: MenuBar, status_line: StatusLine) -> list[str]:
    """The status-line keys that the menu bar takes first, one line of text each.

    The menu bar pre-processes Alt+letter for its top-level titles before the
    focused view and the status line see the key (see ``docs/KEYS.md``), so a
    status item on ``Alt+C`` never fires when a title is ``~C~hat``. An empty
    list means no clash."""
    titles = {sm.hotkey: sm.display for sm in menu_bar.submenus if sm.hotkey is not None}
    found = []
    for item in status_line.items:
        if item.key_mods & Mod.ALT and item.key_name in titles:
            found.append(f"Alt+{item.key_name}: the menu {titles[item.key_name]!r} takes it "
                         f"before the status item {item.label!r}")
    return found
