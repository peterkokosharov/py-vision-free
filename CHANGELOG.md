# Changelog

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
