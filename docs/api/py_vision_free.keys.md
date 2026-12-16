# py_vision_free.keys

Source: `src/py_vision_free/keys.py`

The keys the user presses, shown as labels: nothing in an application hard-codes them.

Applications bind the classic Turbo Vision key names (``"F1"``, ``"F10"``, ``"Alt+X"``) as *logical*
keys. This module knows the active key profile (:mod:`py_vision_free.platform.keyprofile`) and turns a
logical key or a command into what the user presses in this terminal::

    key_label("F1")                 # "F1" on Windows, "Esc 1" in a VTE terminal
    command_label(Command.QUIT)     # "Alt+X"
    StatusItem("Exit", "Alt+X", Command.QUIT)   # drawn as "~Alt+X~ Exit"

``key_label`` gives the first alias that the terminal does not grab; else the logical key when it is
usable; else ``Esc n`` for F1..F10; else ``""`` (the command is reachable by menu only). The profile
is chosen once per program (:func:`configure`); :func:`set_profile`, :func:`mark_unavailable` and
:func:`mark_available` change it later and broadcast ``Command.KEYS_CHANGED`` so the status line, the
menus and open help redraw. :func:`set_key_names` localises the words in a label. Standard library only.

## configure

```
configure(override: str | None = None, *, headless: bool = False, environ: Mapping[str, str] | None = None, platform: str | None = None, esc_prefix_ms: int | None = None) -> Detection
```

Choose the profile for a program (called by ``Program``); forgets earlier ``mark_*`` calls.

## esc_prefix_ms

```
esc_prefix_ms() -> int
```

The configured Esc-prefix hold in milliseconds (0 = fallback switched off).

## active_detection

```
active_detection() -> Detection
```

The detection result in force (detected from the real environment on first use).

## active_profile

```
active_profile() -> KeyProfile
```

The key profile in force.

## revision

```
revision() -> int
```

A counter that grows on every change of profile, availability or key names.

## add_listener

```
add_listener(fn: Callable[[], None]) -> None
```

Call ``fn`` on every change (a bound method is held weakly, so a finished program drops out).

## set_profile

```
set_profile(profile: str | KeyProfile | Detection) -> Detection
```

Switch to a built-in profile name, a ``KeyProfile`` or a ``Detection``; labels redraw.

## mark_unavailable

```
mark_unavailable(physical: str) -> None
```

Remember that ``physical`` does not reach the program (a key test found it).

## mark_available

```
mark_available(physical: str) -> None
```

Forget an earlier :func:`mark_unavailable`, and a profile grab, for ``physical``.

## unavailable_keys

```
unavailable_keys() -> frozenset[str]
```

The physical keys marked unavailable.

## set_key_names

```
set_key_names(names: Mapping[str, str]) -> None
```

Rename words in labels, e.g. ``{"Ctrl": "Strg", "PageUp": "Bild↑", "sep": "+"}``.

## key_names

```
key_names() -> dict[str, str]
```

The current word table (defaults plus ``set_key_names``).

## key_labels

```
key_labels(logical: str) -> list[str]
```

Every usable physical name of ``logical``, best first (empty: menu only).

## logical_label

```
logical_label(logical: str) -> str
```

The logical key itself in canonical spelling and the current key names (``"Alt-X"`` ->
``"Alt+X"``); what ``key_label`` gives when the profile changes nothing.

## key_label

```
key_label(logical: str) -> str
```

What to press for ``logical`` in this terminal; ``""`` when only a menu reaches it.

## register_command_key

```
register_command_key(command: int, logical: str) -> None
```

Record that ``logical`` fires ``command`` (status items and menus do this themselves).

## command_keys

```
command_keys(command: int) -> list[str]
```

The logical keys known for ``command``: registered by the application, then the library's.

## command_label

```
command_label(command: int) -> str
```

The label of the first key bound to ``command`` that is usable here, else ``""``.

## default_command_for

```
default_command_for(key: str, mods: Mod) -> int
```

The library default command for a key nothing else used (Alt+X, Alt+F3), or 0.

## expand_placeholders

```
expand_placeholders(text: str) -> str
```

Replace ``[[key:F1]]`` and ``[[cmd:QUIT]]`` in help text by the labels of the active profile
(square brackets: braces are the help format's cross references).

## take_keys_arg

```
take_keys_arg(args: list[str]) -> str | None
```

Remove ``--keys NAME`` / ``--keys=NAME`` from ``args`` and use it as the profile override of
every program started later (the demos' ``--keys`` flag).

## builtin_names

```
builtin_names() -> list[str]
```

The names of the built-in profiles.

## env_esc_prefix_ms

```
env_esc_prefix_ms(environ: Mapping[str, str] | None = None) -> int | None
```

``PYVISION_ESC_PREFIX_MS`` as an int, or None when unset or not a number.

## clamp_esc_prefix

```
clamp_esc_prefix(ms: int) -> int
```

``ms`` limited to 0..2000 (0 switches the Esc fallback off).

## Constants

- `LIBRARY_KEYS = ( (Command.QUIT, "Alt+X"), (Command.CLOSE, "Alt+F3"), (Command.MENU...`
- `DEFAULT_ESC_PREFIX_MS = 200`
- `MAX_ESC_PREFIX_MS = 2000`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
