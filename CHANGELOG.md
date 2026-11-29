# Changelog

## 1.0.1 (2026-11-29)

Robustness of the shell escape (`Program.run_shell`, the "DOS Shell"). No API changes.

- The original console modes, code pages and colours (Windows) and tty settings (POSIX)
  are read once, at the first start, and put back at every stop. Before, each start after
  a shell read the shell's leftovers, so the console was left in the wrong mode at exit.
- Stop resets colours (`ESC[0m`); on Windows the console text attribute is put back too,
  so text written after the program ends uses the original colours again (cells that
  `color 1f` in the shell already coloured keep their colour until `cls`).
- Ctrl-Break (Windows) no longer kills the program while the shell runs. While the UI
  runs it restores the console before the program ends (the wait for input wakes at
  least every 250 ms, so this happens promptly).
- Ctrl-C (and `Ctrl-\` on POSIX) during the shell is caught by a do-nothing handler
  instead of being ignored, so the shell and its programs still get the default action
  (a hung `ping` can be stopped).
- Windows: the UI is drawn in a console screen buffer of its own, kept the size of the
  window when it is resized. For the shell and after exit the original buffer is shown
  again; programs left running in the background by the shell no longer write over the
  UI; after a hard kill the original buffer is shown again.
- The shell banner (`Type EXIT to return to ...`) is plain text, without escape
  sequences, so it reads correctly whatever console mode the program started in.
- POSIX: the terminal is taken back (`tcsetpgrp`) when the shell died without giving it
  back, instead of the program stopping on SIGTTOU; after `kill -STOP` and `fg` raw mode
  and the screen are restored.
- The demos show an error box instead of crashing when a lazily loaded demo module
  (such as `tvdemo/sysinfo.py`) is missing.
- User guide: what the shell escape does not protect against, and how to recover.

Known limits:

- Signal handlers can only be changed in the main thread, so `run_shell` called from
  another thread does not hold off Ctrl-C and Ctrl-Break.
- A hard kill leaves the input mode and code page (Windows) or raw mode (POSIX) as the
  program set them; see the user guide for recovery.
- Windows: the code pages are read when the terminal is created, the console modes at
  its first start. A second terminal created while the first one runs records code page
  65001 as the "original".
- POSIX: there is no SIGTSTP handling. `kill -TSTP <pid>` from outside stops the program
  in raw mode on the alternate screen; `fg` brings it back, otherwise type `reset`. A
  final stop that runs from `atexit` while the program is in a background process group
  can be stopped by SIGTTOU.
- POSIX: `stop()` leaves the program's SIGWINCH and SIGCONT handlers installed (they only
  wake the event loop; harmless).

## 1.0.0 (2026-11-29)

First public release. A text-mode UI toolkit in the style of Turbo Vision, written
with the Python standard library only (Python 3.12 or newer).

- Program, desktop, windows, dialogs, menu bar and status line (with named segments).
- Widgets: buttons, input lines, check boxes and radio buttons, list boxes, combo box,
  spinner, memo, tab dialog, scroll bars, message and input boxes, a permission box.
- Text views: `RichView`, `TranscriptView` with streaming Markdown (`MarkdownStream`),
  `PromptMemo`, `DiffView`, `Terminal`, a busy indicator.
- An editor view with search and replace, a help system (F1) and a shell escape
  (`Program.run_shell`, the Turbo Vision "DOS Shell").
- Worker threads: `Program.post`, `post_once` and `ask_from_thread`.
- Windows console, POSIX terminals (including the Linux text console) and a headless
  terminal.
- Colour depth override: `PY_VISION_COLORS` (`24bit`, `256`, `16`, `mono`).
- Examples in the shape of the Turbo Vision demos: `hello`, `mmenu`, `palette`, `tvdemo`.
