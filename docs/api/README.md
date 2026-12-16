# API reference

One page per module, generated from the docstrings by `tools/make_api_docs.py`.
Start with `py_vision_free` (the main names), `py_vision_free.app` (the program and the
event loop), `py_vision_free.views` and `py_vision_free.widgets`. Coordinates: `docs/COORDINATES.md`; keys: `docs/KEYS.md`.

- [py_vision_free](py_vision_free.md) py_vision_free - a small, standard-library text-UI toolkit.
- [py_vision_free.app](py_vision_free.app.md) Program, Desktop, the main loop, modal exec_view, idle and resize.
- [py_vision_free.color](py_vision_free.color.md) Colour representation and RGB -> xterm-256 / 16 downgrade.
- [py_vision_free.commands](py_vision_free.commands.md) Command ids that belong to the command-set machinery.
- [py_vision_free.editors](py_vision_free.editors.md) Text editing views: :class:`Editor` and its :class:`Indicator`.
- [py_vision_free.editors.dialogs](py_vision_free.editors.dialogs.md) The dialogs of the editor: find, replace, replace prompt, go to line.
- [py_vision_free.editors.editor](py_vision_free.editors.editor.md) Editor: a multi-line text editor view on a :class:`Scroller`.
- [py_vision_free.editors.indicator](py_vision_free.editors.indicator.md) Indicator: the caret position and the modified mark of an editor.
- [py_vision_free.editors.search](py_vision_free.editors.search.md) Find, replace and go to line for the :class:`~py_vision_free.editors.editor.Editor`.
- [py_vision_free.events](py_vision_free.events.md) Events, keys, modifiers and commands.
- [py_vision_free.frame](py_vision_free.frame.md) The window frame: border, title, icons, number and hit testing.
- [py_vision_free.fspolicy](py_vision_free.fspolicy.md) Which paths a text editor and the file dialogs may open or write.
- [py_vision_free.geometry](py_vision_free.geometry.md) Points and rectangles.
- [py_vision_free.help](py_vision_free.help.md) Help system: a small plain-text help format, a viewer and context help (F1).
- [py_vision_free.help.context](py_vision_free.help.context.md) Context help: F1 on the focused view, language choice, language comparison.
- [py_vision_free.help.format](py_vision_free.help.format.md) The help source format: parsing, sanitising, limits and includes.
- [py_vision_free.help.model](py_vision_free.help.model.md) The help model: topics made of paragraphs, list items and literal blocks.
- [py_vision_free.help.viewer](py_vision_free.help.viewer.md) The help views: a scrolling topic viewer and the window around it.
- [py_vision_free.icons](py_vision_free.icons.md) Icons: named one-column glyphs with a unicode, a CP437 and an ASCII variant.
- [py_vision_free.keys](py_vision_free.keys.md) The keys the user presses, shown as labels: nothing in an application hard-codes them.
- [py_vision_free.platform](py_vision_free.platform.md) Platform backends and the common Terminal interface.
- [py_vision_free.platform.headless](py_vision_free.platform.headless.md) An in-memory terminal for tests and snapshots.
- [py_vision_free.platform.keyprofile](py_vision_free.platform.keyprofile.md) Key profiles: which physical key the user presses for a classic Turbo Vision key.
- [py_vision_free.platform.keytranslate](py_vision_free.platform.keytranslate.md) Physical key -> logical key: the Esc-prefix fallback and the profile aliases.
- [py_vision_free.platform.posix](py_vision_free.platform.posix.md) POSIX terminal backend (termios + select).
- [py_vision_free.platform.termprofile](py_vision_free.platform.termprofile.md) Terminal profiles: what a given console can show and send.
- [py_vision_free.platform.vtinput](py_vision_free.platform.vtinput.md) Decode a VT/xterm input byte stream into events.
- [py_vision_free.platform.win32](py_vision_free.platform.win32.md) Windows console backend (ctypes), plus a pure key-record decoder.
- [py_vision_free.screen](py_vision_free.screen.md) The off-screen buffer, the per-view draw context, and the diff/flush.
- [py_vision_free.screens](py_vision_free.screens.md) The F-key multi-screen pattern: a few full-size screens, one shown at a time.
- [py_vision_free.testing](py_vision_free.testing.md) Helpers for headless tests of py_vision_free applications.
- [py_vision_free.text](py_vision_free.text.md) Character width and text helpers.
- [py_vision_free.theme](py_vision_free.theme.md) Styles, roles and built-in themes.
- [py_vision_free.validate](py_vision_free.validate.md) Input validators for ``InputLine`` (and any other text-editing view).
- [py_vision_free.views](py_vision_free.views.md) Views and groups: the tree, drawing, focus and event routing.
- [py_vision_free.widgets](py_vision_free.widgets.md) Widget set for py_vision_free phase 1.
- [py_vision_free.widgets.busy](py_vision_free.widgets.busy.md) BusyIndicator: a spinner with the time elapsed, ``⠹ thinking 12s``.
- [py_vision_free.widgets.button](py_vision_free.widgets.button.md) Push button.
- [py_vision_free.widgets.cluster](py_vision_free.widgets.cluster.md) Checkbox and radio-button clusters.
- [py_vision_free.widgets.combobox](py_vision_free.widgets.combobox.md) Drop-down selection field (like an HTML ``<select>``).
- [py_vision_free.widgets.diffview](py_vision_free.widgets.diffview.md) DiffView: a unified diff shown with colours, line numbers and word marks.
- [py_vision_free.widgets.history](py_vision_free.widgets.history.md) History: recall lists for input lines.
- [py_vision_free.widgets.inputline](py_vision_free.widgets.inputline.md) Single-line text input with horizontal scrolling and a simple selection.
- [py_vision_free.widgets.keysview](py_vision_free.widgets.keysview.md) The read-only Keys screen (``Command.KEYS``, ``show_keys(program)``).
- [py_vision_free.widgets.listbox](py_vision_free.widgets.listbox.md) List box with a focused item, scrolling and an optional linked scroll bar.
- [py_vision_free.widgets.listviewer](py_vision_free.widgets.listviewer.md) Base list viewer with Turbo Vision semantics (multi-column, focus, range).
- [py_vision_free.widgets.markdown](py_vision_free.widgets.markdown.md) Incremental markdown for chat output: feed chunks, get styled lines.
- [py_vision_free.widgets.memo](py_vision_free.widgets.memo.md) Multi-line text field for forms (like an HTML ``<textarea>``).
- [py_vision_free.widgets.menu](py_vision_free.widgets.menu.md) Menu bar, pull-down and popup menus, status line and info line.
- [py_vision_free.widgets.msgbox](py_vision_free.widgets.msgbox.md) Modal message boxes, the input box, and the permission box.
- [py_vision_free.widgets.prompt](py_vision_free.widgets.prompt.md) PromptMemo: a Memo that behaves like a chat prompt.
- [py_vision_free.widgets.richview](py_vision_free.widgets.richview.md) RichView: read-only, scrollable text made of styled spans.
- [py_vision_free.widgets.scrollbar](py_vision_free.widgets.scrollbar.md) Scroll bar, usually linked to a list view.
- [py_vision_free.widgets.scroller](py_vision_free.widgets.scroller.md) Scroller: a view onto a larger area, kept in step with scroll bars.
- [py_vision_free.widgets.spinner](py_vision_free.widgets.spinner.md) Numeric spin field: an input line restricted to a number.
- [py_vision_free.widgets.static](py_vision_free.widgets.static.md) Static text and labels.
- [py_vision_free.widgets.statusitem](py_vision_free.widgets.statusitem.md) The status-line item and the key-clash report (split from ``menu`` to keep both small).
- [py_vision_free.widgets.tabs](py_vision_free.widgets.tabs.md) A dialog with a strip of tabs and one page per tab (our own design).
- [py_vision_free.widgets.terminal](py_vision_free.widgets.terminal.md) TextDevice and Terminal: a scrolling text output view with bounded scroll-back.
- [py_vision_free.widgets.transcript](py_vision_free.widgets.transcript.md) TranscriptView: a scrolling list of entries, as a chat window shows them.
- [py_vision_free.window](py_vision_free.window.md) Frames, windows and dialogs.

---

Generated; do not edit.
