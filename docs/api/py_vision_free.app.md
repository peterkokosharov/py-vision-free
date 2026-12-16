# py_vision_free.app

Source: `src/py_vision_free/app.py`

Program, Desktop, the main loop, modal exec_view, idle and resize.

The program is the root group: a menu/info bar on top, a desktop in the
middle and a status line at the bottom. ``run`` drives the real terminal;
``exec_view`` runs a nested modal loop until the inserted view calls
``end_modal``. Tests build a program on a :class:`HeadlessTerminal`, drive it
with ``put_event`` / ``pump`` and snapshot the screen buffer.

Worker threads never touch views. They hand work to the UI thread with
``post``; ``ask_from_thread`` goes one step further and blocks the worker
until the user has answered a modal dialog that the UI thread builds and runs
(or a cancel, a timeout or the end of the loop answered a default for them).
A dialog may also ask for an input grace window (``input_grace_ms``): while it
runs, keys and clicks are dropped, and type-ahead waiting when it opened is
discarded, so a key meant for another view cannot answer it by accident.

``run_shell`` is the "DOS Shell" of Turbo Vision: it hands the console to the
user's shell (``default_shell()``) until the user types EXIT, then takes the
terminal back and repaints everything.

## class ExecDrained

```
ExecDrained    # bases: RuntimeError
```

A modal view was still open when a headless terminal ran out of input
(raised by :meth:`Program.exec_view` only when ``strict_drain`` is set).

## class Background

```
Background(bounds: Rect, pattern: str = '░')    # bases: View
```

The desktop backdrop: one pattern character repeated over the view.

### Background.pattern

*property*

The fill character (or short pattern) painted across the desktop background.

### Background.draw

```
Background.draw(ctx: DrawContext) -> None
```

## class Desktop

```
Desktop(bounds: Rect, pattern: str = '░')    # bases: Group
```

The area between menu and status line: a background and the windows.

``tile_columns_first`` makes tiling prefer extra columns over extra rows.
The ``Command.TILE`` and ``Command.CASCADE`` commands arrange the visible
windows that have :data:`Option.TILEABLE`.

### Desktop.windows

```
Desktop.windows() -> list[Window]
```

The visible windows, front first.

### Desktop.focus_child

```
Desktop.focus_child(child: View) -> None
```

Focusing a window also brings it to the front and makes it the one
active window; a window that loses focus ends a keyboard move mode.

### Desktop.remove

```
Desktop.remove(view: View) -> None
```

Remove a view and, if it had focus, hand focus to the window now in front.

### Desktop.keyboard_mode_active

```
Desktop.keyboard_mode_active() -> bool
```

True while any window is in keyboard move/resize mode.

### Desktop.change_bounds

```
Desktop.change_bounds(new_bounds: Rect) -> None
```

Resize, then bring back every window the new size left (partly) outside:
it is moved in, and shrunk only if it is larger than the desktop. A zoomed
window takes the new full size and stays zoomed.

### Desktop.select_window_number

```
Desktop.select_window_number(number: int) -> bool
```

Focus the window with this number; return False if there is none.

### Desktop.select_next_window

```
Desktop.select_next_window() -> None
```

The window at the back comes to the front.

### Desktop.select_previous_window

```
Desktop.select_previous_window() -> None
```

The front window goes to the back; the one behind it comes up.

### Desktop.handle_window_key

```
Desktop.handle_window_key(ev: Event) -> bool
```

Alt-1..9 select a numbered window, F6 / Shift-F6 cycle. True if used.

### Desktop.tile

```
Desktop.tile(rect: Rect | None = None) -> None
```

Arrange the tileable windows in a grid over ``rect`` (default: the
whole desktop). The front window takes the first cell, filling a column
top to bottom before the next; with an odd count the last column(s) get
one row more. Nothing happens when a cell would be empty.

### Desktop.cascade

```
Desktop.cascade(rect: Rect | None = None) -> None
```

Stack the tileable windows diagonally over ``rect``: the front
window gets the biggest offset (the smallest rectangle) and the back
window starts at the corner of ``rect``, so the title bars of the
windows behind show as a staircase. Nothing happens when the windows
would fall below their minimum size.

### Desktop.handle_own_command

```
Desktop.handle_own_command(ev: Event) -> None
```

### Desktop.draw

```
Desktop.draw(ctx: DrawContext) -> None
```

## class Program

```
Program(terminal, theme: str | Theme = 'classic', *, keys: str | None = None, esc_prefix_ms: int | None = None, default_keys: bool = True)    # bases: Group
```

The application root: owns the terminal, the screen, the desktop, the menu bar and status
line, and runs the event loop (``run``, ``pump``, ``exec_view``).

### Program.set_menu_bar

```
Program.set_menu_bar(bar: View) -> None
```

Install ``bar`` as the menu bar, pinned to the top and stretched with the width.

### Program.set_status_line

```
Program.set_status_line(line: View) -> None
```

Install ``line`` as the status line, pinned to the bottom, stretched with the width.

### Program.draw_background

```
Program.draw_background(ctx: DrawContext) -> None
```

### Program.get_help_ctx

```
Program.get_help_ctx() -> int
```

The context F1 asks about: the highlighted item of an open menu, else the
focused chain.

### Program.draw

```
Program.draw(ctx: DrawContext) -> None
```

### Program.handle_event

```
Program.handle_event(ev: Event) -> None
```

### Program.handle_own_command

```
Program.handle_own_command(ev: Event) -> None
```

### Program.put_event

```
Program.put_event(ev: Event) -> None
```

### Program.post

```
Program.post(item) -> None
```

Thread-safe: hand an event or callable to the UI thread.

### Program.post_once

```
Program.post_once(key: object, fn: Callable[[], None]) -> bool
```

Thread-safe: like ``post(fn)``, but while a post with the same
``key`` is still waiting nothing is queued and False is returned. The
key is free again just before ``fn`` runs, so a post made while it runs
queues again. The pattern: a worker adds tokens to a buffer and calls
``post_once("flush", flush)``; the UI thread drains the buffer once per
turn however many tokens arrived.

### Program.ask_from_thread

```
Program.ask_from_thread(build: Callable[[], View], *, cancel: threading.Event | None = None, timeout: float | None = None, default: int = <Command.CANCEL: 2>) -> int
```

From a worker thread: have the UI thread run a modal dialog and wait
for its result.

``build`` runs on the UI thread and returns the dialog; the worker never
touches a view. The call blocks until the dialog ends (its command is
returned), ``cancel`` is set or ``timeout`` seconds pass (``default`` is
returned at once, and the dialog is closed with it or never opens), or
the program loop ends (``default``). On the UI thread it raises
``RuntimeError``: that thread would wait for itself.

### Program.set_clipboard

```
Program.set_clipboard(text: str) -> None
```

Store text in the program clipboard and pass it to the terminal if it supports that.

### Program.get_clipboard

```
Program.get_clipboard() -> str
```

Return the text last stored in the program clipboard.

### Program.every

```
Program.every(interval: float, fn: Callable[[], None]) -> list
```

Call ``fn`` every ``interval`` seconds (program clock) from the idle
step of the loop. Returns a handle for :meth:`cancel_every`.

### Program.cancel_every

```
Program.cancel_every(handle: list) -> bool
```

Stop a repeating timer started with :meth:`every`. False if the
handle is unknown (already cancelled).

### Program.set_timer

```
Program.set_timer(ms: int | float) -> int
```

Start a one-shot timer. After ``ms`` milliseconds a
``Command.TIMER_EXPIRED`` broadcast carrying the returned id is
delivered once (to the running modal view, if there is one). Returns
the id, to be given to :meth:`kill_timer`.

### Program.kill_timer

```
Program.kill_timer(timer_id: int) -> bool
```

Cancel a timer that has not fired yet. False if the id is unknown
or the timer already fired.

### Program.command_enabled

```
Program.command_enabled(command: int) -> bool
```

### Program.enable_commands

```
Program.enable_commands(commands) -> None
```

Enable the given commands; marks the command set as changed if any were disabled.

### Program.disable_commands

```
Program.disable_commands(commands) -> None
```

Disable the given commands; marks the command set as changed if any were enabled.

### Program.get_commands

```
Program.get_commands() -> set[int]
```

A snapshot of the command set (the disabled commands), for
:meth:`set_commands`; use :meth:`command_enabled` to query one.

### Program.set_commands

```
Program.set_commands(commands) -> None
```

Restore a snapshot taken by :meth:`get_commands`.

### Program.idle

```
Program.idle() -> None
```

Run idle work: command-set broadcast, status line update, idle handlers, due timers.

### Program.focused_leaf

```
Program.focused_leaf() -> View
```

Return the deepest focused view, following ``current`` down through the groups.

### Program.redraw

```
Program.redraw() -> None
```

Draw the view tree, place the cursor and write the changed cells to the terminal.

### Program.pump

```
Program.pump(timeout: float | None = 0.0) -> bool
```

Run one turn: redraw, read and dispatch a batch. Returns False when
no events were available (the caller may stop in headless mode).

### Program.resize

```
Program.resize(width: int, height: int) -> None
```

Resize the screen and program bounds to ``width`` x ``height``; force a repaint.

### Program.run

```
Program.run() -> None
```

Run the main loop until ``running`` is cleared, restoring the terminal on exit.

### Program.run_shell

```
Program.run_shell(command: list[str] | None = None, *, name: str = 'the program') -> int
```

Suspend the UI and run ``command`` (default: ``default_shell()``) in this console.

The terminal goes back to normal mode (main screen, cooked input, cursor on)
and ``shell_banner(name)`` is printed as plain text; the
child process inherits the console and is waited for. Ctrl-C, Ctrl-Break and
Ctrl-\ meant for the child do not stop this program, while the child and its
programs keep the default reaction to them. Then the terminal is started
again, the screen size read anew and every cell repainted. Returns the
child's exit code, or -1 when it could not be started (the reason is logged).

Not protected against (see the user guide): programs the shell leaves running
in the background, a hard kill of this program, and on Windows a ``cmd`` left
reading the console after such a kill. Called off the main thread, the signal
handlers cannot be changed (Python allows that only in the main thread): Ctrl-C
and Ctrl-Break then reach this program as they would without the shell, and on
POSIX the terminal is still taken back (SIGTTOU is blocked per thread).

### Program.popup_menu

```
Program.popup_menu(at, items) -> int | None
```

Show a menu box at ``at`` (a ``Point`` or ``(x, y)``, moved to fit
the screen) and run it until the user chooses or cancels. Returns the
chosen command, or None (Esc, a click outside, or nothing left to read
in a headless run). Submenus work; disabled commands never act. It
works over a running modal view too: while it is open it takes all keys
and clicks first.

### Program.exec_view

```
Program.exec_view(view) -> int
```

Run ``view`` modally and return its result. Nesting is allowed (e.g.
from an idle handler): the current view and command set are saved and
restored, and the view is removed from the desktop on exit.

Headless: the loop cannot wait for keys, so when the input queue (and
the feed_script) runs out while the view is still open it ends and
returns ``Command.CANCEL``, sets ``exec_drained`` to True (it always
describes the run that just returned, never a nested one) and logs it at
INFO on the ``py_vision_free`` logger. With ``strict_drain = True`` it
raises :class:`ExecDrained` instead (the view is taken down first), so
a test that forgot the key closing the dialog fails loudly rather than
passing on a cancel. A real terminal never drains: it waits.

## class Application

```
Application(terminal, theme: str | Theme = 'classic', **options)    # bases: Program
```

Convenience base class; subclass and build the UI in ``setup``.

### Application.setup

```
Application.setup() -> None
```

Hook for subclasses: build the menu bar, status line and windows here.

## default_shell

```
default_shell(platform: str | None = None, environ=None, which=None) -> list[str]
```

The command shell ``run_shell`` starts, as an argument list.

``PY_VISION_SHELL`` overrides everything. Otherwise: Windows ``%COMSPEC%`` (else
``cmd.exe``, never PowerShell); macOS ``zsh``; Linux ``bash``; the BSDs and any other
POSIX system ``sh``. A preferred shell that is not on ``PATH`` falls back to
``$SHELL``, then ``/bin/sh``. The arguments are injectable for tests.

## shell_menu_label

```
shell_menu_label(platform: str | None = None, environ=None, which=None) -> str
```

The menu text for the shell escape: ``~D~OS Shell`` on Windows (cmd.exe), else
``~S~hell (<name>)`` with the name of the shell ``default_shell`` picks (bash, zsh,
sh, or the basename of a ``PY_VISION_SHELL`` override, also on Windows).

## shell_banner

```
shell_banner(name: str, platform: str | None = None) -> str
```

The line ``run_shell`` prints before the shell starts; POSIX also names Ctrl-D.

## install_terminal_guards

```
install_terminal_guards(terminal, *, atexit_mod=None, signal_mod=None, os_mod=None) -> _TerminalGuards
```

Guarantee the terminal is restored on ``atexit`` and on fatal signals.

A killed or crashing process must not leave the tty in raw/alt-screen mode
with the cursor hidden. We register an ``atexit`` handler plus a handler for
``SIGTERM``, ``SIGHUP`` and ``SIGBREAK`` (Ctrl-Break on Windows), each where
it exists, that restores cooked mode, the main screen and the cursor by
calling ``terminal.stop()`` -- which is idempotent.

After restoring, the signal is passed on: if the previous disposition was a
Python callable it is called (chaining), otherwise the default disposition
is put back and the signal re-raised so the exit status is still correct.
``SIGBREAK`` cannot be re-raised to this process alone (Windows would send
it to every process in the console), so it ends the process with the exit
status of an unhandled Ctrl-Break instead.
A signal that is ignored (``SIG_IGN``, e.g. under ``nohup``) or handled
from C (``getsignal`` returns ``None``) is left alone. A restore that fails
because the tty is already gone is swallowed so it can neither mask the
signal nor crash ``atexit``.

The module dependencies are injectable so the registration is unit-testable
without a real terminal or actually killing the process.

## Constants

- `SHELL_OVERRIDE = "PY_VISION_SHELL"`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
