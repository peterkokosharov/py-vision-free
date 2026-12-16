# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""The help model: topics made of paragraphs, list items and literal blocks.

A :class:`HelpFile` is what the parser (:mod:`py_vision_free.help.format`) builds. It
holds :class:`HelpTopic` objects; a topic holds blocks, a block holds inline items
(plain :class:`Text` and cross references :class:`Ref`). Nothing here touches a
terminal: ``HelpTopic.layout(width)`` turns a topic into wrapped lines of
``(text, role)`` spans plus the boxes of its references, and the viewer only draws
that picture.

Two topics are generated, not written: the index (every title and keyword, sorted)
and the "No help for this context" topic that F1 shows for an unknown context id.

``load`` keeps parsed files in a small in-process cache keyed by the real path and
checked against the modification time and size of the file and of everything it
includes. There is deliberately no cache on disk: a pickle is code, and parsing one
megabyte of text is cheap.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import keys as _keys
from ..text import cut_to_width, str_width

MIN_LAYOUT_WIDTH = 8  # a narrower view is laid out as if it were this wide
INDEX_NAME = "Index"
NO_HELP_NAME = "NoHelp"
NO_HELP_TITLE = "No help for this context"
_CACHE_LIMIT = 16
_LAYOUT_CACHE_LIMIT = 8

ROLE_TEXT = "help.text"
ROLE_TITLE = "help.title"
ROLE_PRE = "help.pre"
ROLE_REF = "help.ref"

Span = tuple[str, str]  # (text, role)
Hit = tuple[int, int, int, int]  # (row, column, width, reference index)


class Text(str):
    """A run of plain text inside a paragraph or list item."""


@dataclass(frozen=True)
class Ref:
    """A cross reference: ``text`` is shown, ``target`` names the topic."""

    text: str
    target: str

    def __str__(self) -> str:
        return self.text


Inline = Text | Ref


@dataclass
class Paragraph:
    items: list[Inline]


@dataclass
class ListItem:
    items: list[Inline]


@dataclass
class Preformatted:
    lines: list[str]


Block = Paragraph | ListItem | Preformatted


@dataclass
class TopicLayout:
    """A topic laid out for one width."""

    lines: list[list[Span]]
    hits: list[Hit]
    max_width: int
    _by_ref: dict[int, Hit] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._by_ref = {hit[3]: hit for hit in self.hits}

    def hit_for(self, ref_index: int) -> Hit | None:
        """The hit region of the cross-reference at ``ref_index``, or None."""
        return self._by_ref.get(ref_index)


# -- layout ---------------------------------------------------------------------

_Atom = list[tuple[str, int | None]]  # pieces glued together; the int is a reference index


def _atoms(items: list[Inline], ref_no: int) -> tuple[list[_Atom], int]:
    """Split inline items into words. A reference is one unbreakable piece."""
    atoms: list[_Atom] = []
    cur: _Atom = []
    for item in items:
        if isinstance(item, Ref):
            cur.append((item.text, ref_no))
            ref_no += 1
            continue
        for part in re.split(r"(\s+)", _keys.expand_placeholders(item)):
            if not part:
                continue
            if part.isspace():
                if cur:
                    atoms.append(cur)
                    cur = []
            else:
                cur.append((part, None))
    if cur:
        atoms.append(cur)
    return atoms, ref_no


def _atom_width(atom: _Atom) -> int:
    return sum(str_width(text) for text, _ref in atom)


def _fit(atom: _Atom, avail: int) -> list[_Atom]:
    """The word as it goes on a line ``avail`` wide: a word that fits stays whole, a
    reference that does not is cut, any other long word is broken into chunks."""
    if _atom_width(atom) <= avail:
        return [atom]
    if any(ref is not None for _text, ref in atom):
        out: _Atom = []
        left = avail
        for text, ref in atom:
            shown = cut_to_width(text, left)
            if shown:
                out.append((shown, ref))
                left -= str_width(shown)
        return [out]
    text = "".join(t for t, _ref in atom)
    chunks: list[_Atom] = []
    while text:
        head = cut_to_width(text, avail) or text[0]  # always make progress
        chunks.append([(head, None)])
        text = text[len(head):]
    return chunks


class _Lines:
    """Collects the lines and reference boxes of one layout."""

    def __init__(self) -> None:
        self.lines: list[list[Span]] = []
        self.hits: list[Hit] = []

    def add_wrapped(self, items: list[Inline], width: int, first: str, rest: str,
                    ref_no: int) -> int:
        """Wrap ``items`` into lines no wider than ``width``; ``first`` starts the
        first line and ``rest`` every following one (a hanging indent). Returns the
        next reference index."""
        atoms, ref_no = _atoms(items, ref_no)
        row: list[Span] = [(first, ROLE_TEXT)] if first else []
        col = str_width(first)
        started = False  # has this line a word yet?
        for atom in atoms:
            for piece in _fit(atom, max(1, width - str_width(rest))):
                w = _atom_width(piece)
                gap = 1 if started else 0
                if started and col + gap + w > width:
                    self.lines.append(row)
                    row = [(rest, ROLE_TEXT)] if rest else []
                    col, started, gap = str_width(rest), False, 0
                if gap:
                    row.append((" ", ROLE_TEXT))
                    col += 1
                for text, ref in piece:
                    if ref is None:
                        row.append((text, ROLE_TEXT))
                    else:
                        self.hits.append((len(self.lines), col, str_width(text), ref))
                        row.append((text, ROLE_REF))
                    col += str_width(text)
                started = True
        if row:
            self.lines.append(row)
        return ref_no


def _line_width(line: list[Span]) -> int:
    return sum(str_width(text) for text, _role in line)


class HelpTopic:
    """One topic: a name (and aliases), context ids, a title and its blocks."""

    def __init__(self, name: str, source: str = "", line: int = 0):
        self.name = name
        self.aliases: list[str] = []
        self.ctx_ids: list[int] = []
        self.ctx_by_name: dict[str, int] = {}  # casefolded name -> its context id
        self.title = name
        self.keywords: list[str] = []
        self.blocks: list[Block] = []
        self.source = source
        self.line = line
        self._layouts: dict[tuple[int, int], TopicLayout] = {}  # (width, key revision)

    def add_name(self, name: str, ctx: int = 0) -> None:
        """Add the first name (the topic's own) or an alias, with its context id."""
        if not self.name:
            self.name = name
            self.title = name
        else:
            self.aliases.append(name)
        if ctx:
            self.ctx_ids.append(ctx)
            self.ctx_by_name[name.casefold()] = ctx

    @property
    def refs(self) -> list[Ref]:
        """Every cross reference, in reading order."""
        out: list[Ref] = []
        for block in self.blocks:
            if not isinstance(block, Preformatted):
                out.extend(item for item in block.items if isinstance(item, Ref))
        return out

    def layout(self, width: int) -> TopicLayout:
        """The topic wrapped to ``width`` columns (cached per width)."""
        width = max(MIN_LAYOUT_WIDTH, width)
        slot = (width, _keys.revision())
        cached = self._layouts.get(slot)
        if cached is None:
            cached = self._make_layout(width)
            if len(self._layouts) >= _LAYOUT_CACHE_LIMIT:
                self._layouts.clear()
            self._layouts[slot] = cached
        return cached

    def _make_layout(self, width: int) -> TopicLayout:
        out = _Lines()
        out.lines.append([(self.title, ROLE_TITLE)])
        ref_no = 0
        previous: Block | None = None
        for block in self.blocks:
            if not (isinstance(block, ListItem) and isinstance(previous, ListItem)):
                out.lines.append([])  # a blank line between blocks, not between list items
            if isinstance(block, Preformatted):
                out.lines.extend([(_keys.expand_placeholders(line), ROLE_PRE)]
                                 for line in block.lines)
            elif isinstance(block, ListItem):
                ref_no = out.add_wrapped(block.items, width, "- ", "  ", ref_no)
            else:
                ref_no = out.add_wrapped(block.items, width, "", "", ref_no)
            previous = block
        widest = max((_line_width(line) for line in out.lines), default=0)
        return TopicLayout(out.lines, out.hits, widest)


# -- the help file --------------------------------------------------------------------

class HelpFile:
    """All topics of one help source, with look-ups by name and context id."""

    def __init__(self, topics: list[HelpTopic], warnings=(), language: str = "",
                 source: str = ""):
        self.topics = list(topics)
        self.warnings = list(warnings)
        self.language = language
        self.source = source
        self._by_name: dict[str, HelpTopic] = {}
        self._by_ctx: dict[int, HelpTopic] = {}
        for topic in self.topics:
            for name in [topic.name, *topic.aliases]:
                self._by_name[name.casefold()] = topic
            for ctx in topic.ctx_ids:
                self._by_ctx[ctx] = topic
        self._index: HelpTopic | None = None
        self._no_help: HelpTopic | None = None

    def topic(self, name: str) -> HelpTopic | None:
        """The topic called ``name`` (any case), or the generated index; else None."""
        if name.casefold() == INDEX_NAME.casefold():
            return self.index_topic()
        return self._by_name.get(name.casefold())

    def for_ctx(self, ctx: int) -> HelpTopic:
        """The topic of context id ``ctx``; an unknown id (or 0) gets the generated
        "No help for this context" topic."""
        found = self._by_ctx.get(ctx) if ctx else None
        return found if found is not None else self._no_help_topic()

    def ctx_of(self, name: str) -> int:
        """The context id written next to ``name`` (0 if it has none)."""
        topic = self._by_name.get(name.casefold())
        return topic.ctx_by_name.get(name.casefold(), 0) if topic is not None else 0

    def index_topic(self) -> HelpTopic:
        """The generated index: one entry per title and keyword, sorted without regard
        to case. A keyword used by several topics shows as ``keyword - title``."""
        if self._index is None:
            users: dict[str, set[int]] = {}
            for number, topic in enumerate(self.topics):
                for word in topic.keywords:
                    users.setdefault(word.casefold(), set()).add(number)
            entries: dict[tuple[str, str], None] = {}
            for topic in self.topics:
                entries[(topic.title, topic.name)] = None
                for word in topic.keywords:
                    shared = len(users[word.casefold()]) > 1
                    entries[(f"{word} - {topic.title}" if shared else word, topic.name)] = None
            index = HelpTopic(INDEX_NAME, "<generated>")
            for text, target in sorted(entries, key=lambda e: (e[0].casefold(), e[0], e[1])):
                index.blocks.append(ListItem([Ref(text, target)]))
            if not index.blocks:
                index.blocks.append(Paragraph([Text("There are no topics.")]))
            self._index = index
        return self._index

    def _no_help_topic(self) -> HelpTopic:
        if self._no_help is None:
            topic = HelpTopic(NO_HELP_NAME, "<generated>")
            topic.title = NO_HELP_TITLE
            topic.blocks.append(Paragraph([
                Text("There is no help for this part of the program. See the "),
                Ref("index", INDEX_NAME), Text(".")]))
            self._no_help = topic
        return self._no_help


# -- loading --------------------------------------------------------------------------

_Signature = tuple[str, int, int]  # (real path, mtime_ns, size)
_cache: dict[str, tuple[HelpFile, list[_Signature]]] = {}


def loads(text: str, source_name: str = "<string>") -> HelpFile:
    """Parse help source text. Raises :class:`~py_vision_free.help.format.HelpParseError`."""
    from .format import parse

    return parse(text, source_name, None)


def _unchanged(signature: _Signature) -> bool:
    path, mtime, size = signature
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st.st_mtime_ns == mtime and st.st_size == size


def load(path: str | os.PathLike) -> HelpFile:
    """Read and parse a help file (with its includes). A file seen before and not
    changed since comes from the in-process cache. Raises
    :class:`~py_vision_free.help.format.HelpParseError` for bad content and ``OSError``
    when the file cannot be read."""
    from .format import parse_path

    path = Path(path)
    key = os.path.realpath(path)
    cached = _cache.get(key)
    if cached is not None and all(_unchanged(sig) for sig in cached[1]):
        return cached[0]
    help_file, signatures = parse_path(path)
    if len(_cache) >= _CACHE_LIMIT:
        _cache.pop(next(iter(_cache)))
    _cache[key] = (help_file, signatures)
    return help_file
