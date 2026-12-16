# py_vision_free.events

Source: `src/py_vision_free/events.py`

Events, keys, modifiers and commands.

Keys are carried by *name* (``"Enter"``, ``"F1"``, ``"A"``, ``"Up"``) plus a
modifier bitmask, never as packed scan codes, so tables read naturally and
Alt-letter works regardless of keyboard layout. Commands are integers; the
standard set is an ``IntEnum`` and applications add their own at
``CMD_USER`` (1000) and above.

## class Mod

```
class Mod(IntFlag)
```

Modifier keys held with a key or mouse event (bit flags).

Members: `SHIFT`, `CTRL`, `ALT`

## class EventKind

```
class EventKind(IntEnum)
```

What an :class:`Event` carries: a key, mouse action, command, broadcast, paste or resize.

Members: `NOTHING`, `KEY`, `MOUSE_DOWN`, `MOUSE_UP`, `MOUSE_MOVE`, `MOUSE_WHEEL`, `COMMAND`, `BROADCAST`, `PASTE`, `RESIZE`, `MOUSE_AUTO`

## class Command

```
class Command(IntEnum)
```

Standard command numbers (OK, CANCEL, QUIT, ...); applications number their own from
``CMD_USER``.

Members: `NONE`, `OK`, `CANCEL`, `QUIT`, `YES`, `NO`, `MENU`, `CLOSE`, `NEXT`, `PREV`, `LIST_ITEM_SELECTED`, `HELP`, `COMMAND_SET_CHANGED`, `TILE`, `CASCADE`, `ZOOM`, `RESIZE`, `TIMER_EXPIRED`, `RELEASED_FOCUS`, `RECORD_HISTORY`, `CUT`, `COPY`, `PASTE`, `UNDO`, `CLEAR`, `FIND`, `REPLACE`, `SEARCH_AGAIN`, `GOTO_LINE`, `ALL`, `SAVE`, `SAVE_AS`, `FILE_OPEN`, `FILE_REPLACE`, `FILE_CLEAR`, `KEYS`, `KEYS_CHANGED`

## class Event

```
Event(kind: EventKind = <EventKind.NOTHING: 0>, key: str = '', mods: Mod = <Mod.NONE: 0>, text: str = '', mouse: Point = <factory>, buttons: int = 0, wheel: int = 0, command: int = 0, info: Any = None, double_click: bool = False, _handled: bool = False)
```

Event(kind: 'EventKind' = <EventKind.NOTHING: 0>, key: 'str' = '', mods: 'Mod' = <Mod.NONE: 0>, text: 'str' = '', mouse: 'Point' = <factory>, buttons: 'int' = 0, wheel: 'int' = 0, command: 'int' = 0, info: 'Any' = None, double_click: 'bool' = False, _handled: 'bool' = False)

### Event.clear

```
Event.clear() -> None
```

Mark the event handled (routing stops bubbling it).

### Event.handled

*property*

True once the event has been consumed (or if it is an empty event).

### Event.is_key

```
Event.is_key(name: str, mods: Mod = <Mod.NONE: 0>) -> bool
```

True if this is a key event for exactly this key name and modifiers.

### Event.is_command

```
Event.is_command(cmd: int) -> bool
```

True if this is a command or broadcast event for ``cmd``.

## class MouseAutoRepeat

```
MouseAutoRepeat()
```

Generates MOUSE_AUTO events while a mouse button stays down.

Feed every raw mouse event to :meth:`observe`; call :meth:`due` with the
current time to collect the auto events that are owed. The first one comes
after ``DELAY`` seconds, then one every ``INTERVAL`` seconds (Turbo Vision:
8 ticks, then every tick, at 18.2 Hz). The clock is passed in so tests can
drive it without sleeping.

### MouseAutoRepeat.observe

```
MouseAutoRepeat.observe(ev: Event, now: float) -> None
```

Track a mouse event: start, update or stop auto-repeat for a held button.

### MouseAutoRepeat.due

```
MouseAutoRepeat.due(now: float) -> list[Event]
```

At most one auto event per poll; the next one is owed INTERVAL later
(a stalled loop never replays a burst).

### MouseAutoRepeat.timeout

```
MouseAutoRepeat.timeout(now: float) -> float | None
```

Seconds until the next auto event is owed, or None if idle.

## class PostQueue

```
PostQueue(wake: Callable[[], None] | None = None)
```

A queue a worker thread uses to hand work to the UI thread.

Items are either ready-made ``Event`` objects or zero-argument callables
(run on the UI thread). ``wake`` is invoked after every put so the
platform loop can break out of its wait.

### PostQueue.set_wake

```
PostQueue.set_wake(wake: Callable[[], None]) -> None
```

Set the callback that is called after each post to wake the main loop.

### PostQueue.post

```
PostQueue.post(item: Event | Callable[[], None]) -> None
```

Queue an event or callable (any thread) and wake the main loop.

### PostQueue.drain

```
PostQueue.drain() -> list[Any]
```

Remove and return everything queued so far, oldest first.

### PostQueue.empty

```
PostQueue.empty() -> bool
```

True if nothing is queued.

## key_event

```
key_event(name: str, mods: Mod = <Mod.NONE: 0>, text: str = '') -> Event
```

A key event: ``name`` as in ``"Enter"`` or ``"A"``, ``mods``, and the typed ``text``.

## command_event

```
command_event(cmd: int, info: Any = None) -> Event
```

A command event for ``cmd`` with an optional ``info`` payload.

## broadcast_event

```
broadcast_event(cmd: int, info: Any = None) -> Event
```

A broadcast event (sent to every view) for ``cmd`` with an optional ``info``.

## mouse_event

```
mouse_event(kind: EventKind, x: int, y: int, buttons: int = 0, wheel: int = 0, mods: Mod = <Mod.NONE: 0>) -> Event
```

A mouse event of ``kind`` at screen cell ``(x, y)``.

## paste_event

```
paste_event(text: str) -> Event
```

A bracketed-paste event carrying ``text``.

## resize_event

```
resize_event(width: int, height: int) -> Event
```

A terminal resize event to ``width`` x ``height`` cells.

## key_spec

```
key_spec(spec: str) -> tuple[str, Mod]
```

Parse ``"Alt+Q"`` / ``"Ctrl+Enter"`` into ``(name, mods)``.

## Constants

- `MB_LEFT = 1`
- `MB_RIGHT = 2`
- `MB_MIDDLE = 4`
- `CMD_USER = 1000`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
