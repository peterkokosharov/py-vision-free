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
