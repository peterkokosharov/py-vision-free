# Changelog

## 1.0.1 (2026-11-29)

Robustness of the shell escape (`Program.run_shell`, the "DOS Shell"). No API changes.

- The original console modes, code pages and colours (Windows) and tty settings (POSIX)
  are read once, at the first start, and put back at every stop. Before, each start after
  a shell read the shell's leftovers, so the console was left in the wrong mode at exit.
- Stop resets colours (`ESC[0m`); on Windows the console text attribute is put back too
  (`color 1f` typed in the shell no longer stays after the program ends).
- Ctrl-Break (Windows) no longer kills the program while the shell runs. While the UI
  runs it restores the console before the program ends.
- Ctrl-C (and `Ctrl-\` on POSIX) during the shell is caught by a do-nothing handler
  instead of being ignored, so the shell and its programs still get the default action
  (a hung `ping` can be stopped).
- Windows: the UI is drawn in a console screen buffer of its own. The shell and the
  console after exit get the original buffer back untouched; programs left running in
  the background by the shell no longer write over the UI; after a hard kill the
  original buffer comes back with its cursor visible.
- POSIX: the terminal is taken back (`tcsetpgrp`) when the shell died without giving it
  back, instead of the program stopping on SIGTTOU; after `kill -STOP` and `fg` raw mode
  and the screen are restored.
- The demos show an error box instead of crashing when a lazily loaded demo module
  (such as `tvdemo/sysinfo.py`) is missing.
- User guide: what the shell escape does not protect against, and how to recover.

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
