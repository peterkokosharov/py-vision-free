# py_vision_free.widgets.transcript

Source: `src/py_vision_free/widgets/transcript.py`

TranscriptView: a scrolling list of entries, as a chat window shows them.

An entry has a ``kind`` (``"user"``, ``"assistant"``, ``"tool"``, ``"notice"``
or any other word), a one-line ``header`` and a ``text`` body. On screen an
entry is a header row (when it has a header or can collapse), its body rows
indented by two columns and wrapped softly by display width, and one blank row
before the next entry::

    You
      list the files
    ▸ run ls (3 lines)          a collapsed tool entry
    Assistant
      Here they are ...

The body is turned into styled lines by a renderer per kind (``fn(text) ->
list[Line]``, RichView's ``Line``); the default shows plain text. Entries can be
appended, changed and extended while text streams in (``append_text``).

Lazy layout: wrapping costs a pass over every character, so only entries in
view are wrapped exactly (per width, cached). The others count with an estimate
(the width of each line divided by the body width) that becomes exact when the
entry scrolls into view. The scroll position is kept as (entry, row inside the
entry), so a corrected estimate or a re-wrap after a width change does not move
what the reader is looking at. All of this happens in ``_settle``, once per
frame, before drawing or handling an event.

Follow tail: while the view is at the bottom, new content keeps the bottom in
view. Scrolling up stops it; End, ``scroll_to_end`` or scrolling back down to
the bottom starts it again. Content that arrives while not following draws a
``↓ new`` mark in the last row; a click on it goes to the end.

Keys (view focused)::

    PgUp, PgDn, Home, End    page / top / bottom
    Up, Down                 previous / next entry (a tall entry scrolls a row first)
    Enter, Space             collapse or expand the current entry
    Ctrl+C, Ctrl+Insert      copy the current entry's body
    F3, Shift+F3             next / previous match of ``query``

Mouse: the wheel scrolls three rows, a click makes the entry under it current,
a click on the marker of a collapsible entry toggles it.

Text from outside is data, never markup: CR LF becomes LF, a lone CR is
dropped, a tab becomes four spaces, and control characters (C0, DEL, C1, lone
surrogates), the BiDi controls and U+2028 / U+2029 become ``SAFE_PLACEHOLDER`` before anything
is stored, so neither the screen nor the clipboard ever sees them.

## class Entry

```
Entry(eid: int, kind: str, header: str, text: str, collapsible: bool, collapsed: bool)
```

One transcript entry. Read its fields; change it through the view.

The private fields cache the rendered body (``_lines``), the exact wrap
(``_rows`` of ``(line, first char, end char)`` for ``_wrap_w``; lines from
``_wrap_from`` on are stale), the height estimate for ``_est_w`` and,
with an incremental renderer, its stream (``_stream``).

### Entry.has_header_row

*property*

True if the entry shows a header row (it has a header or is collapsible).

## class TranscriptView

```
TranscriptView(bounds: Rect, v_bar: ScrollBar | None = None, renderers: dict[str, Renderer] | None = None)    # bases: Scroller
```

A scrolling chat transcript of entries (user, assistant, tool, notice) with streaming text
and collapsible entries.

### TranscriptView.append_entry

```
TranscriptView.append_entry(kind: str, text: str = '', header: str = '', collapsible: bool | None = None, collapsed: bool | None = None) -> int
```

Add an entry at the end and return its id. Tool entries collapse by
default; ``collapsed`` implies ``collapsible``.

### TranscriptView.update_entry

```
TranscriptView.update_entry(eid: int, header: str | None = None, text: str | None = None, collapsed: bool | None = None) -> None
```

Replace the header, the body or the collapsed state of an entry.

### TranscriptView.append_text

```
TranscriptView.append_text(eid: int, text: str) -> None
```

Add streamed text to the end of an entry's body. With the plain
renderer only the last line is rendered again; an incremental renderer
(one with ``stream``) is fed the chunk and re-renders its open block.

### TranscriptView.entry

```
TranscriptView.entry(eid: int) -> Entry
```

The entry with id ``eid``.

### TranscriptView.entry_ids

```
TranscriptView.entry_ids() -> list[int]
```

The ids of all entries, in order.

### TranscriptView.clear

```
TranscriptView.clear() -> None
```

Remove every entry (ids keep counting up).

### TranscriptView.toggle

```
TranscriptView.toggle(eid: int) -> None
```

Collapse an expanded entry or expand a collapsed one (if it can).

### TranscriptView.set_renderer

```
TranscriptView.set_renderer(kind: str, renderer: Renderer | None) -> None
```

Render bodies of ``kind`` with ``renderer`` (None: plain text).

A renderer with a ``stream(width)`` method (``MarkdownRenderer``) is used
incrementally: each entry keeps a stream of the body width, fed with
what ``append_text`` adds; its ``lines`` are the body and ``feed``
returns the first line that changed. A stream whose ``width_dependent``
is set is built again when the width changes; others take the new
``width`` and go on.

### TranscriptView.row_count

```
TranscriptView.row_count() -> int
```

The total number of display rows of all entries.

### TranscriptView.change_bounds

```
TranscriptView.change_bounds(new_bounds: Rect) -> None
```

Move/resize the view and re-estimate the layout for the new width.

### TranscriptView.scroll_to

```
TranscriptView.scroll_to(x: int, y: int) -> None
```

Scroll as the user asked: the new top becomes the anchor.

### TranscriptView.scroll_to_end

```
TranscriptView.scroll_to_end() -> None
```

Scroll to the last entry and follow new entries again.

### TranscriptView.draw

```
TranscriptView.draw(ctx: DrawContext) -> None
```

### TranscriptView.copy_current

```
TranscriptView.copy_current() -> bool
```

Copy the body of the current entry (spans marked ``copy=False`` left
out). False when there is none or it is over ``MAX_COPY_BYTES``.

### TranscriptView.search

```
TranscriptView.search(query: str) -> bool
```

Find ``query`` (case-insensitive) from the start of the current entry.

### TranscriptView.find_next

```
TranscriptView.find_next() -> bool
```

Go to the next match of the current query; return False if none.

### TranscriptView.find_prev

```
TranscriptView.find_prev() -> bool
```

Go to the previous match of the current query; return False if none.

### TranscriptView.handle_event

```
TranscriptView.handle_event(ev: Event) -> None
```

## sanitise

```
sanitise(text: str, single_line: bool = False) -> str
```

Outside text made safe to store: see the module docstring.

## Constants

- `INDENT = 2`
- `WHEEL_ROWS = 3`
- `MARK_CLOSED = "▸"`
- `MARK_OPEN = "▾"`
- `NEW_MARK = "↓ new"`

---

Generated by `tools/make_api_docs.py` from the docstrings; do not edit.
