# py_vision_free.views

Source: `src/py_vision_free/views.py`

Views and groups: the tree, drawing, focus and event routing.

Every visible thing is a :class:`View` with bounds relative to its owner. A
:class:`Group` owns children in z-order, draws them back to front with
clipping, and routes events. Key events take three phases (pre-process,
focused chain, post-process) so a button reacts to its Alt-hotkey and a
status line to an F-key even when neither is focused; mouse events go to the
top-most view under the pointer; commands broadcast to every child. The menu
bar is a pre-process view, so its Alt+letter titles win over a status-line key
on the same letter (``docs/KEYS.md``, ``widgets.menu.key_conflicts``).

## class State

```
class State(IntFlag)
```

State flags of a view (visible, focused, active, disabled, modal, ...).

Members: `VISIBLE`, `FOCUSED`, `SELECTED`, `ACTIVE`, `DISABLED`, `MODAL`, `CURSOR_VIS`

## class Option

```
class Option(IntFlag)
```

Option flags of a view (selectable, pre/post-process keys, first click, ...).

Members: `SELECTABLE`, `PRE_PROCESS`, `POST_PROCESS`, `FIRST_CLICK`, `CENTERED`, `TILEABLE`

## class Phase

```
class Phase(Enum)
```

Which pass of a group's event dispatch is running (read by children).

Members: `FOCUSED`, `PRE_PROCESS`, `POST_PROCESS`

## class Grow

```
class Grow(IntFlag)
```

How a view's edges follow its owner when the owner is resized.

Members: `LO_X`, `LO_Y`, `HI_X`, `HI_Y`, `REL`

## class View

```
View(bounds: Rect)
```

Anything drawn on the screen: bounds relative to the owner, state, options, a theme role
lookup, ``draw`` and ``handle_event``.

### View.size

*property*

The view size as a ``Point`` of width and height.

### View.abs_origin

```
View.abs_origin() -> Point
```

Top-left corner in screen coordinates, summed up through the owners.

### View.abs_bounds

```
View.abs_bounds() -> Rect
```

The view bounds in screen coordinates.

### View.program

```
View.program() -> Program
```

The root of this view's tree. For a view that is not on a program
(a bare group in a test) the root is the view itself, so the result
is never None; it is typed as Program because that is the real root.

### View.command_enabled

```
View.command_enabled(command: int) -> bool
```

Is ``command`` enabled on the program this view belongs to? A view
outside any program sees every command as enabled.

### View.set_state

```
View.set_state(flag: State, on: bool) -> None
```

Set or clear a state flag and redraw the view.

### View.get_state

```
View.get_state(flag: State) -> bool
```

True if the given state flag is set.

### View.is_selectable

```
View.is_selectable() -> bool
```

True if the view can take focus: selectable, visible and not disabled.

### View.theme

```
View.theme() -> Theme | None
```

The program theme, or None if the view is not attached to a program.

### View.set_role

```
View.set_role(role: str, style: Style) -> None
```

Override the style used for ``role`` in this view only.

### View.get_style

```
View.get_style(role: str) -> Style
```

Return the style for ``role``: the override, else the theme, else the default.

### View.draw

```
View.draw(ctx: DrawContext) -> None
```

Draw this view into its clipped context. Override in subclasses.

### View.draw_view

```
View.draw_view() -> None
```

Mark the screen dirty so the loop repaints this turn.

### View.put_event

```
View.put_event(ev: Event) -> None
```

Hand an event to the program's queue (processed next loop turn).

### View.emit_command

```
View.emit_command(command: int, info: object | None = None) -> None
```

Post a command event; ``info`` defaults to this view.

### View.focus

```
View.focus() -> None
```

Make this view the focused one in all of its owners.

### View.get_help_ctx

```
View.get_help_ctx() -> int
```

The help context of this view (a group asks its focused child).

### View.calc_bounds

```
View.calc_bounds(old_owner: Point, new_owner: Point) -> Rect
```

Compute new bounds when the owner grows from ``old`` to ``new`` size.

### View.change_bounds

```
View.change_bounds(new_bounds: Rect) -> None
```

Set new bounds and redraw.

### View.handle_event

```
View.handle_event(ev: Event) -> None
```

Default view handles nothing.

### View.valid

```
View.valid(command: int) -> bool
```

May the owner act on ``command`` (e.g. close with OK)? Default yes.

## class Group

```
Group(bounds: Rect)    # bases: View
```

A view that owns child views in z-order, draws them clipped and routes events to them (three
key phases, see the module).

### Group.insert

```
Group.insert(view: View) -> None
```

Add a view in front; it takes focus if it is selectable and nothing else has it.

### Group.remove

```
Group.remove(view: View) -> None
```

Remove a child; if it was current, focus moves to the first selectable child.

### Group.focus_child

```
Group.focus_child(child: View) -> None
```

Make ``child`` the current child and move the focused state to it.

### Group.set_state

```
Group.set_state(flag: State, on: bool) -> None
```

Set a state flag; a focus change is passed on to the current child.

### Group.focus_next

```
Group.focus_next(backward: bool = False) -> None
```

Move focus to the next (or previous) selectable child in tab order.

### Group.draw_background

```
Group.draw_background(ctx: DrawContext) -> None
```

Groups with their own backdrop override this.

### Group.draw

```
Group.draw(ctx: DrawContext) -> None
```

### Group.handle_event

```
Group.handle_event(ev: Event) -> None
```

### Group.get_help_ctx

```
Group.get_help_ctx() -> int
```

The focused leaf's context; falls back to this group's own.

### Group.valid

```
Group.valid(command: int) -> bool
```

True if every child accepts ``command``; the first child that does
not is focused and ends the walk.

### Group.get_data

```
Group.get_data() -> dict[str, object]
```

Map each named field's name to its value; unnamed views are skipped.
A field is a view with ``get_value()`` or, failing that, a ``value``
property (Memo, Editor, the clusters, ComboBox).

### Group.set_data

```
Group.set_data(data: dict[str, object]) -> None
```

Fill named fields from ``data``; unknown keys are ignored. The
counterpart of ``get_data``: ``set_value()`` or a writable ``value``.

### Group.handle_own_command

```
Group.handle_own_command(ev: Event) -> None
```

Override to react to a command no child consumed.

### Group.handle_own_mouse

```
Group.handle_own_mouse(ev: Event) -> None
```

Override to react to a mouse event no child consumed.

### Group.change_bounds

```
Group.change_bounds(new_bounds: Rect) -> None
```

Set new bounds and, if the size changed, re-lay out the children.

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
