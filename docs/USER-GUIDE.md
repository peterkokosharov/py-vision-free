# py_vision_free user guide

py_vision_free is a small text-UI toolkit for Python in the spirit of Turbo Vision: a desktop with
overlapping windows, dialogs, menus, a status line, mouse and keyboard, all drawn with text in a
terminal. It uses the Python standard library only (Python 3.12 or newer) and runs on Windows,
Linux and macOS, which are tested in CI. FreeBSD consoles have a terminal profile, but FreeBSD is
not tested in CI.

This guide takes about 15 minutes. The full list of classes and functions is the
[API reference](html/api-reference.html), generated from the docstrings.

## Install

`pip install py-vision-free` (Python 3.12 or newer; no other packages are needed). Or copy
the folder `src/py_vision_free` next to your program (or put `src` on `sys.path`): the
package uses the standard library only.

## A first program

```python
from py_vision_free import Application, Command, Rect, Window
from py_vision_free.platform import open_terminal
from py_vision_free.widgets import StaticText, StatusItem, StatusLine

class Hello(Application):
    def setup(self):
        w, h = self.screen.width, self.screen.height
        self.set_status_line(StatusLine(Rect(0, h - 1, w, h),
                                        [StatusItem("Exit", "Alt+X", Command.QUIT)]))
        win = Window(Rect(10, 3, 50, 10), "Hello")
        win.insert(StaticText(Rect(2, 2, 36, 3), "Hello, World!"))
        self.desktop.insert(win)

Hello(open_terminal()).run()
```

`Application` calls `setup` once; `run` takes over the terminal, runs the event loop until a
`Command.QUIT` and gives the terminal back exactly as it was, also after an exception or a SIGTERM.
The window can be moved with the mouse, zoomed (F5) and closed. `examples/hello.py` is the same
program with a menu bar and a dialog.

## Core concepts

**Views.** Everything on the screen is a `View`: a rectangle that can draw itself and handle
events. A `Group` is a view that owns other views (its children) in z-order. `Rect(x1, y1, x2,
y2)` is half-open and relative to the owner: `Rect(0, 0, 10, 1)` is ten cells of the first row of
whatever holds it. See [COORDINATES.md](COORDINATES.md).

**The program and the desktop.** `Program` (and its convenience subclass `Application`) is the
root group. It owns the optional menu bar (top row), the `Desktop` (the area between) and the
optional status line (bottom row). Windows go on the desktop: `self.desktop.insert(win)`.

**Windows and dialogs.** A `Window` has a frame, a title, a close box and a zoom box, can be
moved and resized, and holds child views. A `Dialog` is a window meant to run *modally*:
`result = self.exec_view(dialog)` runs it until a button ends it and returns that button's
command (`Command.OK`, `Command.CANCEL`, ...). Ready-made dialogs: `message_box`, `input_box`,
`ask_permission` and `build_permission_box` (`py_vision_free.widgets`).

**Widgets** live in `py_vision_free.widgets`: `Button`, `InputLine`, `Label`, `StaticText`,
`CheckBoxes`, `RadioButtons`, `ListBox`, `ComboBox`, `Spinner`, `Memo`, `ScrollBar`,
`TabDialog`, `DiffView`, `Terminal` and more. The text editor
is in `py_vision_free.editors`, the help system (F1) in `py_vision_free.help`.

**Events.** Input arrives as `Event` objects: keys, mouse, paste, resize and commands. A key goes
first to the menu bar and other pre-process views, then down the chain of focused views, then to
the status line; a mouse event goes to the top-most view under the pointer. A view that handles
an event calls `ev.clear()` so nobody else sees it. Which view gets which key: [KEYS.md](KEYS.md). Write the classic key names (`"F1"`, `"Alt+X"`) and let the toolkit show them: `StatusItem("Exit", "Alt+X", Command.QUIT)` is drawn with the key that works in this terminal (a key profile per terminal, `Esc 1` for F1 where the terminal keeps F1; *Help > Keys* shows them), and `Alt+X` quits by default.

**Commands.** A command is an integer that says *what* to do, not which key did it. Buttons, menu
items and status items all send commands; the program reacts in `handle_own_command`. Your own
commands start at `CMD_USER`:

```python
CM_GREET = CMD_USER + 1

class App(Application):
    def handle_own_command(self, ev):
        if ev.command == CM_GREET:
            ev.clear()
            message_box(self, "Hello!")
        else:
            super().handle_own_command(ev)
```

Commands can be switched off (`disable_commands`); a disabled command greys out its menu items
and buttons everywhere at once.

**Menus and the status line.** `MenuBar` takes a list of `SubMenu("~F~ile", [MenuItem(...),
...])`; the letter between tildes is the Alt-hotkey. `StatusLine` takes `StatusItem(text, key,
command)` entries that work as key bindings even when nothing is focused, plus named segments for
live text (a clock, a busy mark). `popup_menu` shows a context menu anywhere.

**Themes.** Views never own colours; they ask for a named role (`"button"`, `"list.focused"`) and
the program's `Theme` answers. Built in: `classic` (blue Turbo Vision) and `modern`;
`examples/palette.py` shows the roles.

## Text that streams: chat and logs

- `TranscriptView` is a chat transcript: entries of a kind (`user`, `assistant`, `tool`, ...)
  with a header and a body, `append_text` while text streams in, collapsible tool entries, and a
  "follow the tail" mode that stops when the user scrolls up.
- `MarkdownStream` renders markdown incrementally (headings, lists, code blocks, tables) into
  styled lines; `MarkdownRenderer` plugs it into a `TranscriptView`. `RichView` shows styled lines;
  `DiffView` shows a unified diff with colours.
- `PromptMemo` is a multi-line prompt: Enter sends, Shift+Enter breaks the line, Up/Down walk the
  history.
- `Terminal` (in `py_vision_free.widgets`) is a scrolling log you `write` to; it keeps the tail in
  view unless the user scrolled away.
- `BusyIndicator` is a spinner with the elapsed time, in its own cells or as a status-line
  segment.

## Threads

Views belong to the UI thread: only the thread that runs the loop may touch them. A worker
thread talks to the UI in three ways:

- `program.post(fn)` queues `fn` to run on the UI thread (thread-safe).
- `program.post_once(key, fn)` does the same but queues nothing while a post with the same key
  is still waiting. The streaming pattern: the worker appends tokens to a buffer and calls
  `post_once("flush", flush)`; the UI thread drains the buffer once per turn however many tokens
  arrived.
- `program.ask_from_thread(build, timeout=..., cancel=...)` asks the user: `build` runs on the UI
  thread and returns a dialog, the worker blocks until it is answered, cancelled or timed out and
  gets the command back. Called on the UI thread it raises `RuntimeError`.

Timers run on the UI thread too: `program.every(seconds, fn)` and `cancel_every(handle)`.

**Shell escape.** `program.run_shell()` is Turbo Vision's "DOS Shell": it puts the terminal
back to normal, prints `Type EXIT to return to ...` (plain text) and runs the user's shell
(`cmd.exe` via `%COMSPEC%` on Windows, `zsh` on macOS, `bash` on Linux, `sh` on the BSDs;
`PY_VISION_SHELL` overrides it, or pass a command) in the same console. When
the shell ends, the terminal is taken back and the whole screen is repainted.
`shell_menu_label()` gives the menu text to match: `DOS Shell` on Windows, `Shell (bash)`,
`Shell (zsh)` or `Shell (sh)` elsewhere.

While the shell runs, `Ctrl-C`, `Ctrl-Break` and `Ctrl-\` go to the shell and its programs (a
hung `ping` can be stopped) and never end the program. Console modes, code pages, colours
and tty settings are read once, when the program first starts, and put back each time the
shell starts and when the program ends, whatever the shell changed. On Windows the UI is
drawn in a console screen buffer of its own; for the shell, and after the program ends,
the original buffer is shown again. On POSIX the program takes the terminal back even when
the shell died without giving it back (`kill -9 $$`), and it repaints after `kill -STOP`
and `fg`.

Signal handlers can only be changed in Python's main thread. When `run_shell` is called
from another thread, `Ctrl-C` and `Ctrl-Break` reach the program as they would without the
shell (they may end it); taking the terminal back on POSIX still works, because SIGTTOU is
blocked per thread. On Windows a `Ctrl-Break` while the UI runs ends the program after the
console is restored, within about a quarter of a second.

**What the shell does not protect against.**

- *Programs left running in the background* (`start /b ...`, `cmd &`) keep writing to the
  console after the shell ends. On Windows their text lands in the original buffer, not
  over the UI, and shows after the program ends. On POSIX it lands over the UI until the
  next repaint; `stty tostop` in the shell stops such writers instead.
- *A hard kill of the program* (`taskkill /f`, `kill -9`, closing it from the task manager)
  skips every clean-up. On Windows the console drops the program's own screen buffer and
  the original buffer is shown again, but the input mode, the code page (65001) and,
  in Windows Terminal, mouse reporting stay as the program set them. On POSIX the
  terminal stays in raw mode, on the alternate screen, with the cursor hidden and mouse
  reports on. Recovery: close the window, or type `reset` (POSIX), or
  `chcp <old code page>` and `cls` (Windows).
- *An orphan `cmd.exe`*: when the program is killed while the DOS Shell runs, that `cmd`
  keeps reading the console. Type `exit` in it once more.
- *`doskey exit=...`*: a macro named `exit` in the shell makes `exit` do something else. Type
  the command with a leading space (` exit`), which skips macros, or clear it with
  `doskey exit=`.

A supervisor that restores all of this after a hard kill is not part of py-vision-free.

## Terminals

| Where | What works |
| --- | --- |
| Windows 10/11 console, Windows Terminal | full: colours, mouse, Unicode (VT mode; legacy consoles are refused) |
| xterm, GNOME Terminal, Konsole, iTerm2, macOS Terminal, tmux | full: 256 / true colour, SGR mouse, bracketed paste |
| Linux text console (`TERM=linux`) | 16 colours, its own F-key codes, CP437-safe glyphs |
| FreeBSD console (`cons25`, `vt`) | 16 colours; no mouse on cons25 (its F1 clashes with the mouse prefix) |
| Headless (`HeadlessTerminal`) | in memory, for tests and screen snapshots |

The profile is chosen from `TERM` and the locale; without a UTF-8 locale boxes and marks fall
back to ASCII. Only the SGR mouse protocol is used.

## Testing an application

`HeadlessTerminal(80, 25)` runs any program without a console. Feed it events
(`feed_events(key_event("F10"))`), call `app.pump()` until it returns False, then
`app.redraw()` and read `app.screen.back.snapshot()` as rows of text. `py_vision_free.testing.FakeClock`
makes timers and the permission-box input grace deterministic.

## Examples

Run them from the repository root with `python examples/<name>.py` (`python examples/tvdemo`
for the demo folder). They follow the demos that come with Turbo Vision.

| Example | Shows |
| --- | --- |
| `hello.py` | the classic shape: menu bar, status line, three numbered windows to tile, cascade and cycle (F4 adds one), a message box |
| `mmenu.py` | a menu bar that swaps itself |
| `palette.py` | theme roles and colours |
| `tvdemo/` | menus, gadget windows (calculator, calendar, ASCII table, puzzle, event viewer), help on F1, the shell escape, a System info dialog (`tvdemo/sysinfo.py`: OS, CPU, memory, PATH and environment, secrets masked) |

## Where next

- [API reference](html/api-reference.html), generated from the docstrings
- [DESIGN.md](DESIGN.md) how the toolkit works inside; [COORDINATES.md](COORDINATES.md),
  [KEYS.md](KEYS.md)
- [CHANGELOG.md](../CHANGELOG.md) before upgrading
