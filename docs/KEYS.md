# Who gets a key

A key event travels a fixed path. The first view that handles it (`ev.clear()`) stops it.

1. **An open menu or a modal view's grab.** While a menu is pulled down it takes every key; a
   window that is being moved or resized by keyboard takes its keys.
2. **Screen and window keys**, only when no modal view runs: the screen switcher's keys, Alt-1..9
   and F6 between windows.
3. **Each group, top down, in three phases** (`views.Group.handle_event`):
   1. *pre-process*: children with `Option.PRE_PROCESS` - the **menu bar** is one: F10 and
      Alt+letter for its top-level titles (`~F~ile` -> Alt+F) are taken here, before anything
      else;
   2. *focused chain*: the focused child, then its focused child, and so on down to the focused
      leaf (an input line, an editor, a list);
   3. *post-process*: children with `Option.POST_PROCESS` - the **status line** (its item keys,
      such as `Alt+X` or `F2`) and buttons that answer to their Alt-hotkey without the focus.

What follows from it:

- A status-line accelerator works while an editor has the focus (an editor does not claim
  Alt+letter), **unless the menu bar has a top-level title with that letter**: then Alt+letter
  opens the menu, and the status item never sees it. Example: a `~C~hat` menu and a status item
  `Alt+C` - the menu wins. Pick another letter for one of them. To test an app for such clashes:

      from py_vision_free.widgets.menu import key_conflicts
      assert key_conflicts(app.menubar, app.status_line) == []

  `key_conflicts` returns one line of text per clash (empty list: none).
- The focused view sees a key before the status line: a status item on `Enter` or `Tab` does not
  fire while a view that uses that key has the focus.
- In a dialog, Esc cancels and Enter goes first to the focused button, then to the default button
  (`Dialog.default_command`). A permission box has no default button (see `widgets/msgbox.py`).


# Key profiles: the keys you write and the keys the user presses

An application writes the classic Turbo Vision keys (`F1` help, `F10` menu, `Alt+X` quit, `Alt+F3`
close) and never a hard-coded label. Those are *logical* keys. What the user really presses is a
*physical* key, and it differs per terminal: a VTE terminal (GNOME Terminal) takes F1, F10 and
Alt+1..9 for itself, the Linux console takes Alt+F1..F12, and so on. A **key profile**, one per
terminal, maps one to the other in both directions.

- **Input:** physical key -> logical key, once where events leave the backend, before any routing.
  Your code and the hard-wired keys (F10 menu, F1 help, F6, F5 ...) only ever see the classic names.
- **Labels:** logical key -> what to press here. `StatusItem("Exit", "Alt+X", Command.QUIT)` is drawn
  `Alt+X Exit` on Windows and the same on VTE; `StatusItem("Menu", "F10", Command.MENU)` is `F10 Menu`
  on Windows and `Esc 0 Menu` on VTE. The old form `"~Alt-X~ Exit"` still works and is regenerated
  the same way. A menu `shortcut="Alt-X"` that spells a key is generated too; other text stays.
  Help text can say `[[key:F1]]` or `[[cmd:QUIT]]` (square brackets: braces are help references).

**Universal fallback (every terminal, every platform):** `Esc` then a digit is F1..F10 (`Esc 1` = F1,
`Esc 0` = F10) and `Esc` then a letter is Alt+letter, as in Midnight Commander. A real Alt+digit
arrives as one burst and is not touched, so Alt+1..9 still select windows. A *lone* Esc is held up to
`Program(esc_prefix_ms=200)` (env `PYVISION_ESC_PREFIX_MS`; 0 to 2000, 0 switches the fallback off); `Esc Esc` is
one Esc at once. Headless programs do not hold Esc unless asked.

Both paths of the same physical key press end cleanly, with no double event and no extra wait:
- *Fast* (`Alt+1` sent as `ESC 1`, both bytes within the decoder's 50 ms escape timeout): the decoder
  already makes one `Alt+1` event. It is not a lone Esc, so the translator does not hold it and it passes
  at once (Alt+1 selects window 1).
- *Slow or remote* (more than 50 ms between `ESC` and `1`): the decoder flushes a lone `Esc`; the translator
  holds it up to `esc_prefix_ms` and the `1` that follows turns the pair into `F1`, with no wait once the
  digit has arrived. So a lagging terminal gives `F1` where a fast one gives `Alt+1`, by design.

Control punctuation: the bytes 0x1C-0x1F arrive as `Ctrl+\`, `Ctrl+]`, `Ctrl+^` and `Ctrl+_`. Terminals
send the same bytes for `Ctrl+4`..`Ctrl+7`, and `Ctrl+/` often sends 0x1F, so in `keys.ini` (and in
`parse_spec`/`norm_spec`) `Ctrl+/` and `Ctrl+7` are read as `Ctrl+_`, and `Ctrl+4`, `Ctrl+5`, `Ctrl+6` as
`Ctrl+\`, `Ctrl+]`, `Ctrl+^`. Only exactly Ctrl (no Alt/Shift) is renamed.

While a modal dialog is open, `Esc` then a letter is *not* Alt+letter (Esc reaches the dialog at once, so
`Esc` then `y` cancels a Yes/No box); `Esc` then a digit is still an F-key.

**Library defaults, new for every program:** `Alt+X` quits and `Alt+F3` closes the front window, applied
only when nothing else used the key. They arrive as ordinary `Command.QUIT` / `Command.CLOSE` events, so a
`handle_event` override (an unsaved-text check) sees them. Opt out with `Program(default_keys=False)`. Where Alt+F3 is taken, `Ctrl+W` closes.

**Choosing the profile**, first match wins: `Program(keys="vte")` or the demos' `--keys vte`, then the
environment variable `PYVISION_KEYS` (a profile name or the path of a keys file), then the terminal
(`WT_SESSION`, `TERM_PROGRAM`, `TERMINAL_EMULATOR`, `KONSOLE_VERSION`, `VTE_VERSION`, `TERM`), then the
platform, then a generic xterm profile. `TMUX`, `STY` and `ZELLIJ` add the keys the multiplexer keeps.
An optional `keys.ini` (`%APPDATA%\py-vision` on Windows, `$XDG_CONFIG_HOME/py-vision` or
`~/.config/py-vision` elsewhere) adds your own aliases and keys you have confirmed work; `[profile] name`
forces a built-in profile (like `PYVISION_KEYS`) and is optional:

    [profile]
    name = vte
    [aliases]
    F1 = Alt+H, Esc 1
    [grabs]
    keys = Ctrl+K
    [available]
    keys = F10

**See what is active:** *Help > Keys* (`Command.KEYS`, `py_vision_free.widgets.keysview.show_keys`) is a
read-only screen: the profile and why it was chosen, every command with its key and what to press here,
and the keys this terminal takes. `key_conflicts(menu_bar, status_line)` also reports a status key that
the profile turns into another key. In code: `py_vision_free.keys` has `key_label`, `command_label`,
`key_labels`, `set_key_names` (localised words such as `Strg`), `mark_unavailable` and `mark_available`;
a change broadcasts `Command.KEYS_CHANGED` and the status line, menus and help redraw.
