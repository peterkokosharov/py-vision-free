# Design of py-vision-free

A short map of how the toolkit works, for someone about to read or change the code.
The [user guide](USER-GUIDE.md) shows how to use it; the [API reference](api/README.md)
lists every class and function.

## Goals

- Standard library only, Python 3.12 or newer, the same code on Windows, Linux and macOS.
- The Turbo Vision way of building text-mode programs: views in a tree, groups that own
  them, events routed through the tree, modal dialogs that run their own loop.
- Written from behaviour, not translated: Turbo Vision (Borland) and magiblot/tvision were
  the reference for *what* a class does; names, colours and code are our own.
- Testable without a terminal: every program can run on a headless terminal and be
  checked as text.

## Layers

| Layer | Modules | Job |
| --- | --- | --- |
| Geometry and text | `geometry`, `text`, `icons`, `color`, `theme` | `Rect` (two corners, half-open, relative to the owner; see [COORDINATES.md](COORDINATES.md)), character widths, glyph variants, colour depth, role-based themes |
| Screen | `screen` | a back and a front buffer of cells; views draw into the back buffer through a clipped `DrawContext`; `flush` sends only the changed runs |
| Views | `views`, `frame`, `window` | `View`, `Group`, `Window`, `Dialog`: the tree, drawing back to front, focus, event routing |
| Program | `app`, `events`, `commands`, `screens` | `Program` / `Application` / `Desktop`, the main loop, modal `exec_view`, timers, commands, the F-key screen switcher |
| Platform | `platform/*` | Windows console, POSIX terminals (VT input decoder, terminal profiles such as the Linux text console), and `HeadlessTerminal` |
| Widgets | `widgets/*`, `editors/*`, `help/*` | buttons, input lines, lists, menus and status line, text views (`RichView`, `TranscriptView`, `DiffView`, `Terminal`), the editor, the help system |

Lower layers never import higher ones at run time (type hints aside), with one deliberate
exception: `app` imports the menu bar and the help system, because the program owns them.

## Events

An `Event` is a key, a mouse action, a paste, a resize or a command. A key goes through
three phases in a group: views marked pre-process (the menu bar), then the focused chain,
then post-process views (the status line). That is why an Alt+letter menu title and an
F-key on the status line work wherever the focus is ([KEYS.md](KEYS.md)). Mouse events go
to the top-most view under the pointer; while a button is held, the view that took the
press keeps the mouse. Commands are broadcast. A command can be disabled; disabled
commands grey out their buttons and menu items and are not dispatched.

## The loop and modal dialogs

`Program.run` reads events from the terminal, routes them, runs idle work and timers, and
redraws. `exec_view(dialog)` inserts the dialog and runs a nested loop until a view calls
`end_modal`; it returns that command (`Command.OK`, `Command.CANCEL`, ...). While a modal
view runs, events outside it are not delivered.

## Threads

Only the UI thread touches views. A worker hands work over with `Program.post(fn)`;
`post_once(key, fn)` keeps at most one pending call per key, so a stream of tokens costs
one redraw per loop turn. `ask_from_thread(build)` blocks the worker until the user has
answered a dialog that the UI thread builds and runs (or a cancel or timeout answered a
default). A dialog can ask for an input grace time (`input_grace_ms`), so type-ahead meant
for another view cannot answer it by accident.

## Drawing and colours

Each view draws its whole area every time it is asked; the screen diff makes that cheap.
Colours come from named roles in a theme (`window`, `button.focused`, `status.ok`, ...),
not from palette byte tables. Three themes ship: classic, modern and mono. The colour
depth is detected from the environment (`NO_COLOR`, `PY_VISION_COLORS`, `COLORTERM`,
`TERM`) and styles are downgraded to 256 or 16 colours when needed. Text written to the
screen is cleaned of control characters at one place (`set_cell`), so a file name cannot
send escape sequences to the terminal.

## Testing

`HeadlessTerminal(width, height)` replaces the real terminal. Tests feed events
(`feed_events`, `feed_script`), call `pump()` until the program is idle, and compare
`screen.back.snapshot()` with expected text. `testing.FakeClock` makes timers and input
grace deterministic. A pseudo-terminal test (POSIX) starts each example in a child
process and checks that it quits cleanly and leaves the terminal as it found it.

## Files and safety

File access goes through `fspolicy`: only regular files are opened or written, devices,
pipes and reserved Windows names are refused, and the size read is bounded. Copying a
selection removes control characters and is capped in size.
