# py_vision_free.editors.editor

Source: `src/py_vision_free/editors/editor.py`

Editor: a multi-line text editor view on a :class:`Scroller`.

Text buffer. The text is a plain Python ``list`` of lines (no line break
inside a line). Reading a line for drawing is one index, an edit inside a line
rebuilds only that string, and a line split, join or block paste is one list
splice (a pointer move, linear in the number of lines but with a tiny
constant: 10,000 lines cost microseconds). The classic gap buffer of Turbo
Vision exists to make single-character inserts cheap in C; in Python it would
mean character-level loops everywhere and a line lookup that scans for breaks,
so it would be slower and harder to read. A rope or piece table would pay off
only for files far beyond what a terminal editor opens.

Line endings. The lines never contain a break; the ending after each line is kept
per line (``_ends``), so an editor never rewrites a user's file: a file with mixed
endings is saved byte for byte as loaded when unchanged. A break typed or pasted
into a line gets the ending of the line it splits; one added after the last line
gets ``eol``, the first ending found in the loaded text ("\n" when there is
none). ``text`` joins lines and endings, ``value`` joins the lines with "\n"
(the form value).

Keys (all through real key events; mods in brackets)::

  Left Right Up Down, Home End, PageUp PageDown      move; with Shift: select
  Ctrl+Left / Ctrl+Right                             word left / right
  Ctrl+Home / Ctrl+End                               start / end of the text
  Enter (autoindent), Tab (a tab character)          insert
  Backspace, Delete, Ctrl+Backspace/Alt+Backspace,
  Ctrl+Delete, Ctrl+Y                                delete char / word / line
  Insert                                             toggle overwrite mode
  Ctrl+C / Ctrl+Insert, Ctrl+X / Shift+Delete,
  Ctrl+V / Shift+Insert                              copy / cut / paste
  Ctrl+A                                             select all
  Ctrl+Z / Ctrl+U                                    undo
  Ctrl+F, Ctrl+R, F3 or Ctrl+L, Ctrl+G               find, replace, search again,
                                                     go to line (see search.py)
  mouse: click, drag (scrolls at the edges), Shift+click, double click selects
  a word, wheel scrolls.

Undo. One level, as in Turbo Vision (``TEditor::undo``): the action being
undone is the run of edits since the caret last moved. Turbo Vision counts the
inserted and deleted characters of the run; this port keeps a copy of the line
list taken when the run starts (a list copy is a pointer copy, and the strings
are shared), which gives the same result for any mix of typing, deletes, cuts
and pastes. A run ends when the caret moves to another place (keys, mouse),
when text is loaded, and by an undo; ``can_undo`` is then False. Undo leaves
the modified flag set (Turbo Vision does the same) and puts the caret where it
was when the run began. Difference: Turbo Vision selects the restored text, this
port does not.

Clipboard. Copy and cut go to ``Program.set_clipboard`` and paste reads
``Program.get_clipboard``, with the same filters as ``RichView``: the copied text loses
C0 controls except tab and newline, ESC, DEL, C1 controls and lone surrogates
(the clipboard is written to the terminal as an OSC 52 sequence), and a
selection above ``MAX_COPY_BYTES`` is not copied (``status`` says so). Pasted
text and bracketed-paste events are filtered the same way, ``\r\n`` and ``\r``
become one line break, and the icon placeholder code points of the icon registry
become U+FFFD: an editor shows text, never icons. Typed characters pass the
same filter.

Display. A tab is drawn up to the next multiple of ``tab_size`` (default 8, as
in Turbo Vision); a wide character fills two cells; one cut by the left or right
edge of the view is drawn as a blank. The caret keeps its place on the screen
column when moving up or down (as in Turbo Vision, no memory of an earlier
longer column). Overwrite mode replaces characters, not cells.

Commands. When focused, the editor keeps ``Command.CUT``, ``COPY`` and ``CLEAR``
enabled only with a selection, ``PASTE`` only with text on the clipboard and
``UNDO`` only when there is something to undo; it answers those commands. When
it loses the focus it disables all five (the next focused editor sets them).

Find, replace and go to line live in ``search.py`` (a mixin of this class) and
``dialogs.py``; the commands ``FIND``, ``REPLACE``, ``SEARCH_AGAIN`` and
``GOTO_LINE`` reach the focused editor like the edit commands.

Deliberate differences from Turbo Vision: lines are a list, not a gap buffer;
the default line ending is LF; text loaded sets the caret to the start; the
horizontal limit only grows while editing (it is re-measured when text is
loaded); ``Tab`` inserts a tab unless ``accept_tab`` is False; Ctrl+Delete deletes
a word (Turbo Vision binds both Clear and word delete to it).

## class Editor

```
Editor(bounds: Rect, h_bar: ScrollBar | None = None, v_bar: ScrollBar | None = None, indicator: Indicator | None = None, text: str = '', *, max_length: int | None = None, tab_size: int = 8, autoindent: bool = True)    # bases: SearchMixin, Scroller
```

A multi-line text editor view: buffer, caret, selection, clipboard, undo, search and
replace, optional scroll bars and position indicator.

### Editor.set_text

```
Editor.set_text(text: str) -> None
```

Replace the whole text. The caret goes to the start, the selection and
the undo are dropped and the text counts as unmodified. The line ending
of the text is remembered in ``eol``.

### Editor.value

*property*

The text with ``"\n"`` between lines (the form value).

### Editor.text

*property*

The text with the buffer's own line ending between lines.

### Editor.modified

*property*

True when the text has changed since it was last saved or marked clean.

### Editor.top

*property*

The first visible line.

### Editor.left

*property*

The first visible screen column.

### Editor.can_undo

*property*

True when there is an edit that ``undo`` can revert.

### Editor.selection

*property*

The selected range as ordered ``(start, end)`` positions, or None if empty.

### Editor.selected_text

```
Editor.selected_text() -> str
```

The selected text with ``"\n"`` between lines, without the characters
the clipboard filter removes.

### Editor.select_all

```
Editor.select_all() -> None
```

Select the whole text and move the cursor to its end.

### Editor.type_text

```
Editor.type_text(text: str) -> None
```

Typed text: inserted, or in overwrite mode written over the characters
at the caret (never over a line break).

### Editor.new_line

```
Editor.new_line() -> None
```

Replace the selection with a line break; keep the indent if ``autoindent``.

### Editor.backspace

```
Editor.backspace() -> None
```

Delete the selection, or the character before the cursor (joins lines at column 0).

### Editor.delete_char

```
Editor.delete_char() -> None
```

Delete the selection, or the character at the cursor (joins lines at line end).

### Editor.delete_word_right

```
Editor.delete_word_right() -> None
```

Delete the selection, or the text up to the start of the next word.

### Editor.delete_word_left

```
Editor.delete_word_left() -> None
```

Delete the selection, or the text back to the start of the previous word.

### Editor.delete_line

```
Editor.delete_line() -> None
```

Delete the current line (or empty it when it is the last one).

### Editor.undo

```
Editor.undo() -> bool
```

Revert the last edit. Returns False when there is nothing to undo.

### Editor.copy

```
Editor.copy() -> bool
```

Put the selection on the clipboard. False when nothing is selected or
the text is above ``MAX_COPY_BYTES`` (``status`` then says so).

### Editor.cut

```
Editor.cut() -> bool
```

Copy the selection to the clipboard and delete it. False when nothing was copied.

### Editor.clear

```
Editor.clear() -> None
```

Delete the selection without touching the clipboard.

### Editor.paste

```
Editor.paste() -> None
```

Insert the clipboard text at the cursor, replacing the selection.

### Editor.set_state

```
Editor.set_state(flag: State, on: bool) -> None
```

Set or clear a state flag; on focus changes register or drop the editor commands.

### Editor.draw

```
Editor.draw(ctx: DrawContext) -> None
```

### Editor.handle_event

```
Editor.handle_event(ev: Event) -> None
```

## has_placeholders

```
has_placeholders(text: str) -> bool
```

Does ``text`` hold icon placeholder code points? An editor cannot show
them (``set_text`` would change them), so a file with them is refused.

## clean_text

```
clean_text(text: str) -> str
```

Make outside text safe for the buffer: ``\r\n`` and ``\r`` become
``\n``, icon placeholders become U+FFFD, and C0 controls (except tab and
newline), DEL, C1 controls and lone surrogates are dropped.

## Constants

- `WHEEL_LINES = 3`
- `EDIT_COMMANDS = (Command.CUT, Command.COPY, Command.PASTE, Command.UNDO, Command.CL...`
- `SEARCH_COMMANDS = (Command.FIND, Command.REPLACE, Command.SEARCH_AGAIN, Command.GOTO_...`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
