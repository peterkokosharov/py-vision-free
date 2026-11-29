# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""History: recall lists for input lines.

Three parts:

* :class:`HistoryStore` keeps one bounded list of strings per history id,
  newest first, without duplicates (entering a known string moves it to the
  top, empty strings are never recorded). It can be saved to and loaded from a
  JSON file, but never touches the disk on its own.
* :class:`History` is a small ``[v]`` button placed next to an
  :class:`~py_vision_free.widgets.inputline.InputLine`. A click on it, or the Down
  key in the focused line, opens the history window.
* :class:`HistoryWindow` is the modal list: Enter (or a double click) picks the
  focused entry into the line, Esc leaves the line as it was.

When is the text recorded? Like Turbo Vision: when the history window is
opened, when the line loses the focus (``Command.RELEASED_FOCUS``), and when a
dialog is accepted with OK or Yes (``Command.RECORD_HISTORY``, sent after every
field validated). A password line is never recorded.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path

from ..events import Command, Event, EventKind, Mod
from ..geometry import Rect
from ..icons import expand_icons
from ..screen import DrawContext
from ..views import Option, State, View
from ..window import Dialog
from .inputline import InputLine
from .listviewer import ListViewer

DEFAULT_MAX_ITEMS = 20  # entries kept per history id
MAX_ITEM_LENGTH = 255  # longer strings are not recorded
MAX_VISIBLE_ROWS = 6  # list rows shown at once in the window
FILE_VERSION = 1


def _id_ok(history_id: object) -> bool:
    return isinstance(history_id, (int, str)) and not isinstance(history_id, bool)


class HistoryStore:
    """Per-id lists of recalled strings. Index 0 is the newest entry."""

    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        if not isinstance(max_items, int) or max_items < 1:
            raise ValueError("max_items must be a positive integer")
        self.max_items = max_items
        self._lists: dict[int | str, list[str]] = {}

    def add(self, history_id: int | str, text: str) -> None:
        """Record ``text``: it becomes the newest entry (a known one moves up
        from where it was); the oldest entry falls off a full list. An empty
        string, or one over MAX_ITEM_LENGTH, is ignored."""
        if not _id_ok(history_id):
            raise TypeError("a history id is an int or a str")
        if not text or len(text) > MAX_ITEM_LENGTH:
            return
        items = self._lists.setdefault(history_id, [])
        if text in items:
            items.remove(text)
        items.insert(0, text)
        del items[self.max_items:]

    def get(self, history_id: int | str) -> list[str]:
        """A copy of the entries of ``history_id``, newest first."""
        return list(self._lists.get(history_id, ()))

    def count(self, history_id: int | str) -> int:
        """The number of entries stored for ``history_id``."""
        return len(self._lists.get(history_id, ()))

    def clear(self, history_id: int | str | None = None) -> None:
        """Forget one list, or every list when no id is given."""
        if history_id is None:
            self._lists.clear()
        else:
            self._lists.pop(history_id, None)

    # -- persistence (only when asked) ---------------------------------------

    def save(self, path: str | os.PathLike) -> None:
        """Write every list to ``path`` as JSON (replaced atomically)."""
        path = Path(path)
        data = {"version": FILE_VERSION,
                "lists": [{"id": hid, "items": list(items)}
                          for hid, items in self._lists.items() if items]}
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def load(self, path: str | os.PathLike) -> None:
        """Replace every list by the contents of ``path``. The file is
        cleaned like input: non-string, empty, over-long and repeated entries
        are dropped and each list is cut to ``max_items``. A file that is not
        in the expected shape raises ValueError and changes nothing."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"not a history file: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("lists"), list):
            raise ValueError("not a history file: no 'lists'")
        loaded: dict[int | str, list[str]] = {}
        for entry in data["lists"]:
            if (not isinstance(entry, dict) or not _id_ok(entry.get("id"))
                    or not isinstance(entry.get("items"), list)):
                raise ValueError("not a history file: bad list entry")
            items: list[str] = []
            for text in entry["items"]:
                if (isinstance(text, str) and text and len(text) <= MAX_ITEM_LENGTH
                        and text not in items):
                    items.append(text)
            if items:
                loaded[entry["id"]] = items[:self.max_items]
        self._lists = loaded


_default_store = HistoryStore()


def default_store() -> HistoryStore:
    """The process-wide store used by History views that are not given one."""
    return _default_store


class _HistoryViewer(ListViewer):
    """The list inside the history window: Enter or a double click picks."""

    def __init__(self, bounds: Rect, items: list[str]):
        super().__init__(bounds)
        self.items = items
        self.set_range(len(items))

    def get_text(self, index: int, max_len: int) -> str:
        return self.items[index] if 0 <= index < len(self.items) else ""

    def _pick(self) -> None:
        owner = self.owner
        if isinstance(owner, Dialog):
            owner.end_modal(Command.OK)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE and ev.key == "Enter":
            self._pick()
            ev.clear()
        elif (ev.kind == EventKind.MOUSE_DOWN and ev.double_click
              and self.abs_bounds().contains(ev.mouse)):
            super().handle_event(ev)  # focuses the clicked row and clears ev
            self._pick()
        else:
            super().handle_event(ev)


class HistoryWindow(Dialog):
    """The modal window with the recalled entries of one history id. The
    result is Command.OK (an entry is chosen: see :meth:`selection`) or
    Command.CANCEL."""

    def __init__(self, bounds: Rect, items: list[str], focus: int = 0):
        super().__init__(bounds, title="", closeable=False)
        self.viewer = _HistoryViewer(self.interior(), list(items))
        self.insert(self.viewer)
        if items:
            self.viewer.focus_item(max(0, min(focus, len(items) - 1)))

    def selection(self) -> str | None:
        """The focused entry, or None when the list is empty."""
        v = self.viewer
        return v.items[v.focused] if v.items else None


class History(View):
    """The ``[v]`` button of an input line. Place it on the same owner as the
    line, usually 3 cells wide right of it."""

    def __init__(self, bounds: Rect, link: InputLine, history_id: int | str,
                 store: HistoryStore | None = None):
        super().__init__(bounds)
        if not _id_ok(history_id):
            raise TypeError("a history id is an int or a str")
        self.link = link
        self.history_id = history_id
        self.store = store if store is not None else default_store()
        self.options |= Option.POST_PROCESS  # sees the keys the line leaves over
        self._arrow = expand_icons("{down}")

    # -- recording -----------------------------------------------------------

    def record(self) -> None:
        """Store the linked input line's current text in the history."""
        self.store.add(self.history_id, self.link.history_text())

    # -- drawing -------------------------------------------------------------

    def draw(self, ctx: DrawContext) -> None:
        style = self.get_style("input.arrow")
        w = self.bounds.width
        ctx.fill(Rect(0, 0, w, 1), " ", style)
        if w >= 3:
            ctx.put(0, 0, "[", style)
            ctx.put(1, 0, self._arrow, style)
            ctx.put(2, 0, "]", style)
        elif w >= 1:
            ctx.put(0, 0, self._arrow, style)

    # -- the window ----------------------------------------------------------

    def _window_bounds(self, count: int) -> Rect | None:
        prog = self.program()
        desktop = getattr(prog, "desktop", None)
        if desktop is None:
            return None
        rows = max(1, min(count, MAX_VISIBLE_ROWS))
        height = rows + 2  # frame
        o = self.link.abs_origin()
        do = desktop.abs_origin()
        dw, dh = desktop.bounds.width, desktop.bounds.height
        width = min(dw, max(self.link.bounds.width + 2, 12))
        # Like Turbo Vision the frame starts one row above the line, so the
        # first entry is drawn over the line itself.
        x = max(0, min(o.x - do.x - 1, dw - width))
        y = max(0, min(o.y - do.y - 1, dh - height))
        return Rect(x, y, x + width, y + height)

    def open(self) -> None:
        """Record the line's text, run the history window modally and put the
        chosen entry into the line."""
        link = self.link
        prog = self.program()
        if prog is None or not hasattr(prog, "exec_view"):
            return
        link.focus()
        self.record()
        items = self.store.get(self.history_id)
        bounds = self._window_bounds(len(items))
        if bounds is None:
            return
        # The text just recorded is entry 0; start on the one before it, so
        # Enter right away goes back one step (like a shell history).
        focus = 1 if len(items) > 1 and link.history_text() == items[0] else 0
        window = HistoryWindow(bounds, items, focus)
        result = prog.exec_view(window)
        if result == Command.OK:
            text = window.selection()
            if text is not None:
                link.accept_text(text)
        link.draw_view()

    # -- events --------------------------------------------------------------

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.BROADCAST:
            if ((ev.command == Command.RELEASED_FOCUS and ev.info is self.link)
                    or ev.command == Command.RECORD_HISTORY):
                self.record()
        elif ev.kind == EventKind.MOUSE_DOWN and self.abs_bounds().contains(ev.mouse):
            self.open()
            ev.clear()
        elif (ev.kind == EventKind.KEY and ev.key == "Down" and ev.mods == Mod.NONE
              and self.link.state & State.FOCUSED):
            self.open()
            ev.clear()
