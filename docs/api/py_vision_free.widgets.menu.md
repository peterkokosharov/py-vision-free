# py_vision_free.widgets.menu

Source: `src/py_vision_free/widgets/menu.py`

Menu bar, pull-down and popup menus, status line and info line.

A menu is a list of :class:`MenuItem`. An item is a command, a separator
(``"-"``) or the head of a nested submenu (``submenu=[...]``); an optional
``shortcut`` text is shown right-aligned and only reminds, it binds no key.
The open boxes (pull-down plus any nested submenus) are drawn by the program
on top of everything, each with a shadow.

The status line (the bottom row, as in Turbo Vision) shows key hints on the
left and, after them, named *segments*: short indicators such as
``model │ ctx 42% │ link ● │ busy``, packed against the right edge (or placed
after the hints with ``align="left"``). See :meth:`StatusLine.set_segment`.

## class SubMenu

```
SubMenu(title: str, items: list[MenuItem])
```

A titled list of menu items: a pull-down of the menu bar or a submenu.

## class MenuItem

```
MenuItem(text: str, command: int = 0, enabled: bool = True, *, shortcut: str = '', submenu: list[MenuItem] | SubMenu | None = None, help_ctx: int = 0)
```

One menu line: a command, a separator, or the head of a submenu.

``shortcut`` is a right-aligned reminder such as ``"Ctrl-S"``. ``submenu``
is a list of items (or a :class:`SubMenu`); such an item opens that menu to
its right and carries no command of its own. ``help_ctx`` is the help context
id that F1 uses while the item is highlighted (0 = none).

### MenuItem.has_submenu

*property*

Return True if the item opens a submenu.

### MenuItem.suffix

*property*

The right-hand text: an arrow for a submenu, else the shortcut.

### MenuItem.enabled

*property*

Usable: not disabled by hand and its command is not switched off. A
submenu head is usable only while something in its submenu is.

## class MenuBox

```
MenuBox(submenu: SubMenu, x: int, y: int)    # bases: View
```

A list of items, drawn as a framed box (the program adds the shadow).

### MenuBox.move

```
MenuBox.move(delta: int) -> None
```

Move focus by ``delta`` items, wrapping and skipping disabled items and separators.

### MenuBox.current_item

```
MenuBox.current_item() -> MenuItem | None
```

The focused menu item, or None.

### MenuBox.get_help_ctx

```
MenuBox.get_help_ctx() -> int
```

The help context of the highlighted item.

### MenuBox.draw

```
MenuBox.draw(ctx: DrawContext) -> None
```

## class MenuBar

```
MenuBar(bounds: Rect, submenus: list[SubMenu | MenuItem])    # bases: _MenuChain, View
```

The menu bar. Its entries are :class:`SubMenu` titles that drop down, or
plain :class:`MenuItem` entries that run a command when chosen.

### MenuBar.box

*property*

The pull-down box, or None.

### MenuBar.draw

```
MenuBar.draw(ctx: DrawContext) -> None
```

### MenuBar.sync_commands

```
MenuBar.sync_commands() -> None
```

Copy the program's command set into the items (nested ones too);
redraw on change.

### MenuBar.open

```
MenuBar.open(index: int) -> None
```

Open the menu at ``index`` (wrapping round the titles).

### MenuBar.close

```
MenuBar.close() -> None
```

Close all open menus and deactivate the bar.

### MenuBar.handle_event

```
MenuBar.handle_event(ev: Event) -> None
```

## class MenuPopup

```
MenuPopup(program, at, items: list[MenuItem])    # bases: _MenuChain, View
```

A menu box shown at a point that answers with the chosen command.

Use :meth:`py_vision_free.app.Program.popup_menu`; this class is the state it
drives. While it is open it takes every key and mouse press (the program
hands them to it first), so nothing behind it, not even a modal view or
the menu bar, sees them.

### MenuPopup.start

```
MenuPopup.start() -> None
```

Refresh the enabled state of the commands and open the popup at its position.

### MenuPopup.handle_event

```
MenuPopup.handle_event(ev: Event) -> None
```

## class StatusItem

```
StatusItem(label: str, key: str, command: int)
```

One status-line hint: a label, the key that fires it (e.g. ``"Alt+X"``) and its command.

## class StatusDef

```
StatusDef(min_ctx: int, max_ctx: int, items: list[StatusItem])
```

Status items shown while the focused help context is in
``min_ctx..max_ctx`` (inclusive).

## class StatusSegment

```
StatusSegment(name: str, parts: list[tuple[str, str]], align: str, priority: int, min_width: int, command: int)
```

A named indicator on the status line; read it, change it through
:meth:`StatusLine.set_segment`. ``parts`` are ``(text, role)`` pairs.

### StatusSegment.text

*property*

The plain text of the segment, all parts joined.

### StatusSegment.width

*property*

The display width of the segment's text.

## class StatusLine

```
StatusLine(bounds: Rect, items: list[StatusItem] | list[StatusDef])    # bases: View
```

A status line. ``items`` is either a plain list of :class:`StatusItem`
(always shown) or a list of :class:`StatusDef` ranges; the first range
that covers the focused help context wins (none matching = empty line).

Segments (see :meth:`set_segment`) follow the items: left ones right after
them, right ones packed against the right edge, each padded by a blank on
both sides, neighbours on a side separated by ``│``. When the row is too
narrow, the segment with the lowest priority (the later one on a tie) is
cut to fit when it has a ``min_width`` it can keep, else dropped, until the
row fits. Items are never dropped (they are cut at the edge).

### StatusLine.set_segment

```
StatusLine.set_segment(name: str, text: str | list[tuple[str, str]], role: str = 'status', *, align: str = 'right', priority: int = 0, min_width: int = 0, command: int = 0) -> None
```

Add or change the segment ``name``. ``text`` is a string shown in
``role``, or a list of ``(text, role)`` parts (``[("link ", "status"),
("●", "status.ok")]``). ``align`` is ``"right"`` or ``"left"``; a higher
``priority`` survives a narrow row longer; ``min_width`` > 0 lets the
segment be cut (with ``…``) down to that many columns instead of being
dropped; a click on it emits ``command`` (0: none). A changed segment
keeps its place; nothing is redrawn when nothing changed. Text is
outside data: controls become a placeholder, line breaks blanks.

### StatusLine.remove_segment

```
StatusLine.remove_segment(name: str) -> bool
```

Remove a segment; False when there is none of that name.

### StatusLine.segment

```
StatusLine.segment(name: str) -> StatusSegment | None
```

The segment called ``name``, or None.

### StatusLine.segment_names

```
StatusLine.segment_names() -> list[str]
```

The names of all segments, in order.

### StatusLine.set_items

```
StatusLine.set_items(items: list[StatusItem]) -> None
```

Replace the items (a screen switch); redraw if they differ.

### StatusLine.update

```
StatusLine.update() -> None
```

Re-pick the items for the focused help context; redraw on change.

### StatusLine.draw

```
StatusLine.draw(ctx: DrawContext) -> None
```

### StatusLine.handle_event

```
StatusLine.handle_event(ev: Event) -> None
```

## class InfoLine

```
InfoLine(bounds: Rect, text: str = '', role: str = 'menu')    # bases: View
```

A one-line information bar (a menu bar with no menu).

### InfoLine.set_text

```
InfoLine.set_text(text: str) -> None
```

Set the text shown and redraw.

### InfoLine.draw

```
InfoLine.draw(ctx: DrawContext) -> None
```

## key_conflicts

```
key_conflicts(menu_bar: MenuBar, status_line: StatusLine) -> list[str]
```

The status-line keys that the menu bar takes first, one line of text each.

The menu bar pre-processes Alt+letter for its top-level titles before the
focused view and the status line see the key (see ``docs/KEYS.md``), so a
status item on ``Alt+C`` never fires when a title is ``~C~hat``. An empty
list means no clash.

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
