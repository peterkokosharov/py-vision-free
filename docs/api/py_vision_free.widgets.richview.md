# py_vision_free.widgets.richview

Source: `src/py_vision_free/widgets/richview.py`

RichView: read-only, scrollable text made of styled spans.

A :class:`Span` is a piece of text with a theme role (``"rich.heading"``,
``"rich.code"``, ...) and the flags bold, underline and reverse. A line is a
list of spans; a view shows many lines on a :class:`Scroller`, so the linked
scroll bars, the arrow / PageUp / PageDown / Home / End keys and the mouse
wheel work as for any scroller. Long lines scroll sideways, or wrap softly
(``wrap=True``, never both: a wrapping view has no horizontal range).

Keys (view focused)::

    arrows, PgUp, PgDn, Home, End   scroll (the Scroller's keys)
    Shift+arrows, Shift+Home/End    select with the keyboard
    Ctrl+A                          select everything
    Ctrl+C or Ctrl+Insert           copy the selection to the clipboard
    Esc                             clear the selection
    Ctrl+F                          open the find dialog (a modal prompt)
    F3 / Shift+F3                   next / previous match (they wrap round)

The mouse selects by dragging and scrolls with the wheel. Search is
case-insensitive; every match in view is marked, the current one differently.

Fillers for the content, none of which interprets markup in the data itself:

* ``set_spans(lines)``  your own spans;
* ``set_text(text)``    plain text;
* ``set_markdown(text)`` a small markdown subset for chat output: ``#``
  headings, ``**bold**``, ```inline code```, fenced code blocks, ``-`` / ``*``
  / ``1.`` lists (nested by indent) and ``>`` quotes. Unmatched markers stay as
  typed. Anything else is shown as it is;
* ``set_log(text)``     colours each line by its level (ERROR / WARN / INFO /
  DEBUG and a few synonyms); an indented line belongs to the line above it.

Text from outside is data, never markup: spans are drawn character by
character without icon expansion (so ``{ok}`` shows as ``{ok}``), and the
placeholder code points that stand for icons are replaced by U+FFFD on the way
in. Tabs become four spaces and carriage returns disappear.

Search is case-insensitive by comparing lower-cased text; for the rare line where
``lower()`` changes the length (some non-ASCII letters) the comparison falls back
to case-sensitive for that line, so match positions stay valid.

Copying: the copied text never carries control characters (C0 except tab and
newline, ESC, DEL, C1, lone surrogates), because the clipboard goes to the
terminal as an OSC 52 sequence. A selection above ``MAX_COPY_BYTES`` (100 KiB of
UTF-8) is not copied: ``copy_selection`` returns False and ``status`` says
"selection too large to copy" for the caller to show (it is cleared by the next
successful copy).

Subclasses that handle a key must not pass it on to ``super()`` (the Scroller
would scroll as well): ``handle_event`` here follows that rule, handled keys
stop at ``_handle_key`` and only the rest reaches the Scroller.

## class Span

```
Span(text: str, role: str = 'rich', bold: bool = False, underline: bool = False, reverse: bool = False, copy: bool = True)
```

A run of text in one style. ``role`` is a theme role; the flags change
the role's style (``reverse`` swaps its colours). ``copy=False`` keeps the
text out of a copied selection (line numbers, padding).

## class Line

```
Line(spans, fill: str | None = None)
```

One logical line: its spans, the joined text and its column width.
``fill`` is a role that colours the rest of the row (full-width bars).

## class RichView

```
RichView(bounds: Rect, h_bar: ScrollBar | None = None, v_bar: ScrollBar | None = None, wrap: bool = False)    # bases: Scroller
```

A read-only, scrollable view of styled lines with search, selection and copy; optional
wrapping.

### RichView.lines

*property*

The parsed document lines.

### RichView.wrap

*property*

Whether long lines are wrapped; assigning re-lays out the view.

### RichView.set_spans

```
RichView.set_spans(lines) -> None
```

Show ``lines``: a list of lists of :class:`Span`.

### RichView.set_text

```
RichView.set_text(text: str) -> None
```

Show ``text`` as plain text.

### RichView.set_markdown

```
RichView.set_markdown(text: str) -> None
```

Show ``text`` rendered as Markdown.

### RichView.set_log

```
RichView.set_log(text: str) -> None
```

Show ``text`` as a log, with level highlighting.

### RichView.change_bounds

```
RichView.change_bounds(new_bounds: Rect) -> None
```

Move/resize the view and lay out the lines again for the new width.

### RichView.row_count

```
RichView.row_count() -> int
```

The number of display rows after wrapping.

### RichView.draw

```
RichView.draw(ctx: DrawContext) -> None
```

### RichView.selection

*property*

The selection as ordered (start, end) positions, or None if empty.

### RichView.selected_text

```
RichView.selected_text() -> str
```

The selected text, or "" if nothing is selected.

### RichView.copy_selection

```
RichView.copy_selection() -> bool
```

Put the selected text on the clipboard. False when nothing is
selected or the text is above MAX_COPY_BYTES (``status`` then says so).

### RichView.select_all

```
RichView.select_all() -> None
```

Select the whole document.

### RichView.clear_selection

```
RichView.clear_selection() -> None
```

Drop the selection.

### RichView.search

```
RichView.search(query: str) -> bool
```

Find ``query`` from the top of the view; True when it was found.

### RichView.find_next

```
RichView.find_next() -> bool
```

Go to the next match of the current query; return False if none.

### RichView.find_prev

```
RichView.find_prev() -> bool
```

Go to the previous match of the current query; return False if none.

### RichView.find_dialog

```
RichView.find_dialog() -> None
```

Ask for the text to find (a modal prompt) and search for it.

### RichView.handle_event

```
RichView.handle_event(ev: Event) -> None
```

## clean

```
clean(text: str) -> str
```

Make outside text safe: tabs to spaces, no CR/LF, no icon placeholders.

## plain_lines

```
plain_lines(text: str) -> list[Line]
```

``text`` split into unstyled :class:`Line` objects (any line ending).

## inline_spans

```
inline_spans(text: str, role: str = 'rich') -> list[Span]
```

``**bold**`` and ```code``` inside one line; unmatched markers stay.

One left-to-right pass. A closing marker is looked for with ``find``; once a
search finds none, no later opening can match either, so that kind is not
searched again (this keeps the whole pass linear).

## markdown_lines

```
markdown_lines(text: str) -> list[Line]
```

Render the markdown subset (see the module docstring) to lines.

## log_lines

```
log_lines(text: str) -> list[Line]
```

One line per log line, coloured by the first level word in it; an
indented line without a level (a stack frame) takes the line above's.

## Constants

- `PAGE_NAMES = {"PageUp": -1, "PgUp": -1, "PageDown": 1, "PgDn": 1}`
- `WHEEL_LINES = 3`
- `MAX_COPY_BYTES = 100 * 1024`
- `TOO_LARGE = "selection too large to copy"`
- `BULLET = "•"`
- `QUOTE_BAR = "│"`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
