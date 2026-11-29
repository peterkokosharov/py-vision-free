# Side by side: C++ demo and Python example

Build the C++ demos (`python cpp/build/build.py`), then run each pair in two console
windows of the same size and go through the list. Note any difference as an issue.

| C++ program | Python example |
| --- | --- |
| `hello` | `python examples/hello.py` |
| `mmenu` | `python examples/mmenu.py` |
| `palette` | `python examples/palette.py` |
| `tvdemo` | `python examples/tvdemo` |
| `tvedit` | the editor view `py_vision_free.editors.Editor` (no stand-alone example yet) |

1. Menu bar: F10 and Alt+letter open menus; arrows move; Enter picks; Esc closes.
2. Mouse on the menu bar: a click opens, hover or drag switches menus, a click outside closes.
3. Status line: hot-key hints shown and clickable (Alt-X Exit).
4. Window drag: drag the title bar with the mouse; Ctrl+F5 and arrows move by keyboard.
5. Window resize: drag the lower-right corner; keyboard resize; the same minimum size.
6. Zoom and close: click the zoom and close icons; F5 zooms, Alt-F3 closes.
7. Tile and cascade: the same layout, window order and cascade offset.
8. Next and previous window: F6 / Shift-F6; a click on a background window brings it to front.
9. Dialogs: Esc cancels, Enter is the default button, Tab cycles, Alt+letter hot keys; a
   modal dialog blocks the desktop.
10. Editor keys: arrows, Home/End, PgUp/PgDn, Ctrl+Left/Right, Shift to select,
    Ctrl+Ins / Shift+Ins / Shift+Del clipboard, Ctrl+Y deletes a line, Ctrl+Z undo,
    Ctrl+F find, Ctrl+L repeat.

Colours are deliberately different: py-vision-free uses its own role-based themes, not
Borland's palette tables.
