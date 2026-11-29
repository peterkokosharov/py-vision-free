# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""A dialog with a strip of tabs and one page per tab (our own design).

Turbo Vision has no tab control. :class:`TabDialog` is a :class:`Dialog` with a
:class:`TabStrip` on top, one :class:`TabPage` (a group) per tab and the usual
buttons below, which the caller inserts into the dialog itself:

    dlg = TabDialog(Rect(5, 2, 65, 22), "Settings")
    general = dlg.add_page("General")
    general.insert(InputLine(Rect(1, 1, 30, 2)))   # page-local coordinates
    dlg.insert(Button(...))                        # below the pages

Switching: Ctrl+PgUp / Ctrl+PgDn (wrapping), Alt+1..9, a click on a tab, or
Tab / Shift+Tab into the strip and then Left / Right. Switching with the
keys or the mouse moves the focus into the page, to the control that page had
focused last; Left / Right on the strip keep the focus on the strip.

Decisions:

* Tab and Shift+Tab walk the strip, the controls of the shown page and the
  dialog's own buttons as one ring.
* Enter-to-next (``enter_to_next=True``) walks the data fields of every
  enabled page in page order, so Enter on the last field of a page shows the
  next page; Enter on the last field of the last page is OK.
* OK validates every enabled page in page order. The first invalid control
  makes its page the shown one and takes the focus. A disabled page is not
  validated; Cancel never validates.
* ``get_data`` / ``set_data`` use flat field names, as in a single-page
  dialog. The same name on two pages is a mistake and raises ValueError
  (the check runs when the data is read or written).
* A disabled page cannot be selected: its tab is greyed, the keys skip it and
  a click on it does nothing. The last enabled page cannot be disabled.
"""

from __future__ import annotations

from ..events import Event, EventKind, Mod
from ..geometry import Rect
from ..icons import expand_icons
from ..screen import DrawContext
from ..text import BOX_SINGLE, str_width
from ..views import Group, Option, State, View
from ..window import Dialog

_PAGE_KEYS = ("PageUp", "PgUp", "PageDown", "PgDn")


def _leaves(group: Group) -> list[View]:
    """Selectable non-group views of ``group`` in tab order, nested groups
    flattened."""
    out: list[View] = []
    for v in group._tab_order():
        if isinstance(v, Group):
            out.extend(_leaves(v))
        else:
            out.append(v)
    return out


def _remembered_leaf(group: Group) -> View | None:
    """The control ``group`` has focused (descending nested groups), else its
    first selectable control, else None."""
    v: View = group
    while isinstance(v, Group) and v.current is not None:
        v = v.current
    if v is not group and not isinstance(v, Group) and v.is_selectable():
        return v
    found = _leaves(group)
    return found[0] if found else None


class TabPage(Group):
    """One page of a :class:`TabDialog`. Controls inside use page-local
    coordinates; the page fills ``TabDialog.page_rect``."""

    def __init__(self, bounds: Rect, title: str):
        super().__init__(bounds)
        self.title = expand_icons(title)
        self.options |= Option.SELECTABLE

    @property
    def enabled(self) -> bool:
        """True unless the page is disabled."""
        return not self.state & State.DISABLED

    def focus_next(self, backward: bool = False) -> None:
        """Move focus to the next (or previous) control, walking the whole dialog's ring."""
        # Tab leaves the page: the dialog walks the whole ring.
        if isinstance(self.owner, TabDialog):
            self.owner.focus_next(backward)
        else:
            super().focus_next(backward)


class TabStrip(View):
    """The row of tab titles with a line under it."""

    HEIGHT = 2

    def __init__(self, bounds: Rect, dialog: TabDialog):
        super().__init__(bounds)
        self.dialog = dialog
        self.options |= Option.SELECTABLE
        self.first = 0  # index of the first tab shown (the strip scrolls)

    def _label(self, page: TabPage) -> str:
        return f" {page.title} "

    def layout(self) -> list[tuple[int, int] | None]:
        """Local (x_start, x_end_exclusive) of each tab, None when scrolled
        out. The strip scrolls so that the shown page's tab is visible."""
        pages = self.dialog.pages
        if not pages:
            return []
        width = self.bounds.width
        active = self.dialog.active_index
        if active < self.first:
            self.first = active
        while True:
            spans: list[tuple[int, int] | None] = [None] * len(pages)
            x = 0
            for i in range(self.first, len(pages)):
                w = str_width(self._label(pages[i]))
                spans[i] = (x, x + w)
                x += w + 1
            active_span = spans[active]
            end = active_span[1] if active_span else 0
            if end <= width or self.first >= active:
                return spans
            self.first += 1

    def tab_at(self, x: int) -> int | None:
        """The index of the tab under column ``x``, or None."""
        for i, span in enumerate(self.layout()):
            if span is not None and span[0] <= x < span[1]:
                return i
        return None

    # -- drawing ------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        w = self.bounds.width
        body = self.get_style("dialog.body")
        ctx.fill(Rect(0, 0, w, self.HEIGHT), " ", body)
        line = BOX_SINGLE["h"]
        ctx.hline(0, 1, w, line, body)
        focused = bool(self.state & State.FOCUSED)
        active = self.dialog.active_index
        for i, span in enumerate(self.layout()):
            if span is None:
                continue
            page = self.dialog.pages[i]
            if not page.enabled:
                style = self.get_style("tab.disabled")
            elif i == active:
                style = self.get_style("tab.focused" if focused else "tab.active")
            else:
                style = self.get_style("tab")
            x0, x1 = span
            ctx.write_text(x0, 0, self._label(page), style)
            if i == active:
                ctx.hline(x0, 1, x1 - x0, " ", body)  # open under the shown tab

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.MOUSE_DOWN:
            if not self.abs_bounds().contains(ev.mouse):
                return
            origin = self.abs_origin()
            index = self.tab_at(ev.mouse.x - origin.x)
            if index is not None:
                self.dialog.select_page(index, focus_page=True)
            ev.clear()
        elif ev.kind == EventKind.KEY and ev.mods == Mod.NONE:
            if ev.key == "Left":
                self.dialog.step_page(-1, focus_page=False)
                ev.clear()
            elif ev.key == "Right":
                self.dialog.step_page(1, focus_page=False)
                ev.clear()
            elif ev.key == "Enter":
                self.dialog.focus_page_control()
                ev.clear()


class TabDialog(Dialog):
    """A dialog with tabbed pages; see the module doc for the behaviour."""

    def __init__(self, bounds: Rect, title: str = "", closeable: bool = True,
                 enter_to_next: bool = False):
        super().__init__(bounds, title, closeable, enter_to_next)
        self.pages: list[TabPage] = []
        self._active: TabPage | None = None
        w = bounds.width
        self.strip = TabStrip(Rect(1, 1, w - 1, 1 + TabStrip.HEIGHT), self)
        self.insert(self.strip)

    # -- geometry -----------------------------------------------------------

    @property
    def page_rect(self) -> Rect:
        """Where a page sits in the dialog: below the strip, above the row
        for the buttons (the last interior row)."""
        return Rect(1, 1 + TabStrip.HEIGHT, self.bounds.width - 1, self.bounds.height - 3)

    # -- pages --------------------------------------------------------------

    def add_page(self, title: str, enabled: bool = True) -> TabPage:
        """Append a page and return it; the first page is the shown one."""
        page = TabPage(self.page_rect, title)
        first = not self.pages
        if not first:
            page.state &= ~State.VISIBLE
        if not enabled:
            page.state |= State.DISABLED
        self.pages.append(page)
        self.insert(page)
        if first:
            self._active = page
            self.focus_child(page)
        self.draw_view()
        return page

    @property
    def active_page(self) -> TabPage | None:
        """The shown page, or None."""
        return self._active

    @property
    def active_index(self) -> int:
        """The index of the shown page, or -1 if none."""
        return self.pages.index(self._active) if self._active is not None else -1

    @property
    def focused_control(self) -> View | None:
        """The control that has the focus, whatever the nesting."""
        return self._focused_leaf()

    def _resolve(self, page: TabPage | int) -> TabPage | None:
        if isinstance(page, TabPage):
            return page if page in self.pages else None
        return self.pages[page] if 0 <= page < len(self.pages) else None

    def select_page(self, page: TabPage | int, focus_page: bool = True) -> bool:
        """Show ``page`` (an index or a TabPage). False when it does not exist
        or is disabled. With ``focus_page`` the focus moves to the control the
        page remembers; without it the focus stays where it is (on the strip,
        or moves to the strip when the old page held it)."""
        target = self._resolve(page)
        if target is None or not target.enabled:
            return False
        old = self._active
        if target is not old:
            if old is not None:
                old.set_state(State.FOCUSED, False)  # the focused control leaves
                old.state &= ~State.VISIBLE
            target.state |= State.VISIBLE
            self._active = target
            if self.current is old:
                self.focus_child(self.strip)
            self.draw_view()
        if focus_page:
            self.focus_page_control()
        return True

    def step_page(self, delta: int, focus_page: bool = True) -> bool:
        """Show the next (+1) or previous (-1) enabled page, wrapping."""
        n = len(self.pages)
        for k in range(1, n + 1):
            candidate = self.pages[(self.active_index + delta * k) % n]
            if candidate.enabled:
                return self.select_page(candidate, focus_page)
        return False

    def set_page_enabled(self, page: TabPage | int, on: bool) -> None:
        """Enable or disable a page; the only enabled page cannot be disabled."""
        target = self._resolve(page)
        if target is None:
            raise ValueError("no such page")
        if on == target.enabled:
            return
        if not on:
            if not any(p.enabled for p in self.pages if p is not target):
                raise ValueError("the only enabled page cannot be disabled")
            if target is self._active:
                self.step_page(1, focus_page=self.current is target)
            target.state |= State.DISABLED
        else:
            target.state &= ~State.DISABLED
        self.draw_view()

    def focus_page_control(self) -> None:
        """Focus the control the shown page remembers (nothing if it has none)."""
        if self._active is not None:
            leaf = _remembered_leaf(self._active)
            if leaf is not None:
                self._focus_leaf(leaf)

    # -- focus --------------------------------------------------------------

    def _focused_leaf(self) -> View | None:
        v = self.current
        while isinstance(v, Group) and v.current is not None:
            v = v.current
        return v

    def _focus_leaf(self, leaf: View) -> None:
        """Focus ``leaf``, setting ``current`` from the inside out so a page
        that is not focused yet only remembers it."""
        node = leaf
        while node is not self and node.owner is not None:
            node.owner.focus_child(node)
            node = node.owner

    def _ring(self) -> list[View]:
        out: list[View] = []
        for v in self._tab_order():
            if isinstance(v, TabPage):
                out.extend(_leaves(v))
            else:
                out.append(v)
        return out

    def focus_next(self, backward: bool = False) -> None:
        """Move focus to the next (or previous) control across all enabled pages."""
        ring = self._ring()
        if not ring:
            return
        cur = self._focused_leaf()
        if cur in ring:
            i = (ring.index(cur) + (-1 if backward else 1)) % len(ring)
        else:
            i = 0
        self._focus_leaf(ring[i])

    # Enter-to-next hooks used by Dialog.handle_event.

    def _form_fields(self) -> list[View]:
        """The data fields of every enabled page in page order, then the
        dialog's own controls (the buttons)."""
        fields = [leaf for p in self.pages if p.enabled for leaf in _leaves(p)]
        fields += [v for v in self._tab_order()
                   if not isinstance(v, TabPage) and v is not self.strip]
        return fields

    def _advance_field(self, cur: View, fields: list[View]) -> None:
        target = fields[fields.index(cur) + 1]
        page = target.owner
        while page is not None and not isinstance(page, TabPage):
            page = page.owner
        if isinstance(page, TabPage) and page is not self._active:
            self.select_page(page, focus_page=False)
        self._focus_leaf(target)

    # -- validation ---------------------------------------------------------

    def valid(self, command: int) -> bool:
        for page in self.pages:
            if page.enabled and not page.valid(command):
                self.select_page(page, focus_page=False)
                self.focus_page_control()
                return False
        for c in self._tab_order():
            if not isinstance(c, TabPage) and not c.valid(command):
                self.focus_child(c)
                return False
        return True

    # -- events -------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if self._grab is None and ev.kind == EventKind.KEY and self.pages:
            if ev.mods == Mod.CTRL and ev.key in _PAGE_KEYS:
                self.step_page(1 if ev.key in ("PageDown", "PgDn") else -1)
                ev.clear()
                return
            if ev.mods == Mod.ALT and len(ev.key) == 1 and ev.key in "123456789":
                index = int(ev.key) - 1
                if index < len(self.pages):
                    self.select_page(index)
                    ev.clear()
                    return
        super().handle_event(ev)
