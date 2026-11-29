# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The help source format: parsing, sanitising, limits and includes.

``parse(text, source_name, loader)`` turns the text of a ``*.help.txt`` file into a
:class:`~py_vision_free.help.model.HelpFile`. The format is described in the docstring of
:mod:`py_vision_free.help`. This module is the one place that decides what is allowed:

* every problem is collected with its file and line, at most 20 of them, and raised as
  one :class:`HelpParseError`; the parser never stops at the first one;
* characters that could drive the terminal (controls, lone surrogates, bidirectional
  controls) are replaced by the placeholder and reported as warnings, so help text
  from a file can never reach the screen with them;
* size limits (file, whole set, topics, line length, references per topic) keep a
  hostile or broken file from eating memory;
* ``.include`` takes one bare file name, resolved inside the folder of the root file
  and checked with ``fspolicy``; a link that leads out of the folder, a device name,
  a cycle or a deep chain is refused.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..fspolicy import check_open, is_reserved_windows_name
from ..text import SAFE_PLACEHOLDER
from .model import (
    HelpFile,
    HelpTopic,
    Inline,
    ListItem,
    Paragraph,
    Preformatted,
    Ref,
    Text,
)

MAX_FILE_BYTES = 1 << 20
MAX_SET_BYTES = 4 << 20
MAX_TOPICS = 2000
MAX_LINE = 4096
MAX_REFS = 500
MAX_KEYWORDS = 10000  # in the whole set: bounds the generated index
MAX_ERRORS = 20
MAX_INCLUDE_DEPTH = 4
MAX_CONTEXT_ID = 65535

_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
_INCLUDE_RE = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*\.help\.txt")
_LANGUAGE_RE = re.compile(r".+\.([A-Za-z0-9_-]+)\.help\.txt")
_CONTROL_RE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\ud800-\udfff\u2028\u2029]")
_BIDI_RE = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_FENCE = "```"


def _printable(text: str) -> str:
    """``text`` with control, surrogate and bidirectional characters as ``?``."""
    return _BIDI_RE.sub("?", _CONTROL_RE.sub("?", text))


@dataclass(frozen=True)
class HelpIssue:
    """A problem (error or warning) at a line of a help source."""

    source: str
    line: int
    message: str

    def __post_init__(self) -> None:
        # A message can quote an OS path or error text and may be printed to a terminal.
        object.__setattr__(self, "source", _printable(self.source))
        object.__setattr__(self, "message", _printable(self.message))

    def __str__(self) -> str:
        if self.line:
            return f"{self.source}:{self.line}: {self.message}"
        return f"{self.source}: {self.message}"


class HelpParseError(Exception):
    """Raised by the parser; ``errors`` lists every :class:`HelpIssue` found."""

    def __init__(self, errors: list[HelpIssue]):
        super().__init__("; ".join(str(e) for e in errors))
        self.errors = list(errors)


class IncludeError(Exception):
    """A loader refuses an include; the message is the reason."""


class _Stop(Exception):
    """Enough errors collected: stop parsing."""


def _resolve(path: Path) -> Path:  # a seam for the tests
    return path.resolve()


# -- reading --------------------------------------------------------------------------

def decode(data: bytes, source: str) -> str:
    """Strict UTF-8 (the BOM is dropped by the parser). Size and encoding errors become
    :class:`HelpParseError` naming the byte and its line."""
    if len(data) > MAX_FILE_BYTES:
        raise HelpParseError([HelpIssue(source, 0, "file over 1 MiB")])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        line = data[:exc.start].count(b"\n") + 1
        raise HelpParseError([HelpIssue(source, line, f"invalid UTF-8 at byte {exc.start}")]) from None
    return text


class FolderLoader:
    """Resolves ``.include`` names inside the folder of the root file.

    ``files`` collects ``(real path, mtime_ns, size)`` of everything read, which is
    what the cache in :func:`py_vision_free.help.model.load` checks later.
    """

    def __init__(self, folder: Path):
        self.folder = _resolve(Path(folder))
        self.files: list[tuple[str, int, int]] = []

    def __call__(self, name: str) -> tuple[str, str]:
        """``(key, text)`` of the included file; raises :class:`IncludeError` for a
        refusal and :class:`HelpParseError` for bad content."""
        if is_reserved_windows_name(name):
            raise IncludeError(f'include "{name}" refused: {name} is a reserved device name')
        try:
            real = _resolve(self.folder / name)
        except (OSError, RuntimeError, ValueError):
            raise IncludeError(f'include "{name}" not found') from None
        if not real.is_relative_to(self.folder):
            raise IncludeError(f'include "{name}" is outside the help folder')
        try:
            found = real.exists()
        except OSError:  # e.g. no permission to look: the same as missing
            found = False
        if not found:
            raise IncludeError(f'include "{name}" not found')
        problem = check_open(real)
        if problem:
            raise IncludeError(f'include "{name}" refused: {problem}')
        try:
            with real.open("rb") as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
            st = real.stat()
        except OSError as exc:
            raise IncludeError(f'include "{name}" refused: {exc.strerror or exc}') from None
        text = decode(data, name)
        self.files.append((str(real), st.st_mtime_ns, st.st_size))
        return str(real), text


# -- the parser -----------------------------------------------------------------------

class _File:
    """Where the parser is inside one file."""

    def __init__(self, source: str):
        self.source = source
        self.topic: HelpTopic | None = None
        self.seen_topic = False
        self.title_seen = False
        self.para: list[tuple[int, str]] = []
        self.is_list = False
        self.fence = 0  # line where the open ``` block started, 0 = none
        self.pre: list[str] = []
        self.refs = 0
        self.orphan_reported = False


class _Parser:
    def __init__(self, loader: Callable[[str], tuple[str, str]] | None):
        self.loader = loader
        self.errors: list[HelpIssue] = []
        self.warnings: list[HelpIssue] = []
        self.topics: list[HelpTopic] = []
        self.names: dict[str, tuple[str, int]] = {}
        self.contexts: dict[int, tuple[str, int]] = {}
        self.pending: list[tuple[str, int, str]] = []  # (source, line, target) to check
        self.total_bytes = 0
        self.seen_keys: set[str] = set()
        self.too_many_topics = False
        self.keywords = 0  # in the whole set (MAX_KEYWORDS)

    # -- reporting --

    def error(self, source: str, line: int, message: str) -> None:
        self.errors.append(HelpIssue(source, line, message))
        if len(self.errors) >= MAX_ERRORS:
            raise _Stop

    def _clean(self, raw: str, source: str, number: int) -> str:
        """The line with unsafe characters replaced; one warning per kind."""
        kinds = []

        def swap(kind: str):
            def replace(_match: re.Match[str]) -> str:
                if kind not in kinds:
                    kinds.append(kind)
                return SAFE_PLACEHOLDER
            return replace

        line = _CONTROL_RE.sub(swap("control character replaced"), raw)
        line = _BIDI_RE.sub(swap("bidirectional control replaced"), line)
        for kind in kinds:
            self.warnings.append(HelpIssue(source, number, kind))
        return line

    # -- one file --

    def parse_text(self, text: str, source: str, key: str,
                   chain: list[tuple[str, str]]) -> None:
        if text.startswith("\ufeff"):
            text = text[1:]  # one leading BOM
        size = len(text.encode("utf-8", "surrogatepass"))
        if size > MAX_FILE_BYTES:
            self.error(source, 0, "file over 1 MiB")
            return
        self.total_bytes += size
        if self.total_bytes > MAX_SET_BYTES:
            self.error(source, 0, "help set over 4 MiB")
            raise _Stop
        self.seen_keys.add(key)
        st = _File(source)
        for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
            if len(raw) > MAX_LINE:
                self.error(source, number, "line over 4096 characters")
                raw = raw[:MAX_LINE]
            line = self._clean(raw, source, number)
            if st.fence:
                if line.rstrip() == _FENCE:
                    self._close_fence(st)
                else:
                    st.pre.append(line.replace("\t", "    "))
            else:
                self._outside_fence(line, number, st, chain)
        if st.fence:
            self.error(source, st.fence,
                       f"preformatted block opened at line {st.fence} is not closed")
        self._flush(st)

    def _outside_fence(self, line: str, number: int, st: _File,
                       chain: list[tuple[str, str]]) -> None:
        if line.startswith(";") and not line.startswith(";;"):
            return  # comment
        if line.startswith(".") and not line.startswith(".."):
            self._flush(st)
            self._directive(line, number, st, chain)
            return
        if line.rstrip() == _FENCE:
            self._flush(st)
            if self._need_topic(st, number):
                st.fence = number
                st.pre = []
            return
        if not line.strip():
            self._flush(st)
            return
        if not self._need_topic(st, number):
            return
        if line.startswith(".."):
            line = line[1:]  # an escaped directive is plain text
        elif line.startswith(";;"):
            line = line[1:]
        if line.startswith("- "):
            self._flush(st)
            st.is_list = True
            st.para.append((number, line[2:].replace("\t", " ").strip()))
        else:
            st.para.append((number, line.replace("\t", " ").strip()))

    def _need_topic(self, st: _File, number: int) -> bool:
        """True when text may go here (a topic is open); else report it once."""
        if st.topic is not None:
            return True
        if not st.orphan_reported:
            st.orphan_reported = True
            self.error(st.source, number, "text before the first .topic")
        return False

    # -- blocks --

    def _close_fence(self, st: _File) -> None:
        if st.topic is not None:
            st.topic.blocks.append(Preformatted(st.pre))
        st.fence, st.pre = 0, []

    def _flush(self, st: _File) -> None:
        """Turn the collected paragraph or list item lines into a block."""
        if not st.para or st.topic is None:
            st.para, st.is_list = [], False
            return
        items: list[Inline] = []
        for index, (number, text) in enumerate(st.para):
            if index:
                items.append(Text(" "))
            items.extend(self._inline(text, number, st))
        merged: list[Inline] = []
        for item in items:
            if isinstance(item, Text) and merged and isinstance(merged[-1], Text):
                merged[-1] = Text(merged[-1] + item)
            elif not (isinstance(item, Text) and not item):
                merged.append(item)
        st.topic.blocks.append(ListItem(merged) if st.is_list else Paragraph(merged))
        st.para, st.is_list = [], False

    def _inline(self, text: str, number: int, st: _File) -> list[Inline]:
        """Split one line into plain text and ``{text:Target}`` references."""
        items: list[Inline] = []
        buf: list[str] = []
        i, n = 0, len(text)
        while i < n:
            ch = text[i]
            if ch == "{" and text.startswith("{{", i):
                buf.append("{")
                i += 2
            elif ch == "}" and text.startswith("}}", i):
                buf.append("}")
                i += 2
            elif ch == "}":
                self.error(st.source, number, 'stray "}"')
                i += 1
            elif ch == "{":
                end = text.find("}", i + 1)
                if end < 0 or "{" in text[i + 1:end]:
                    self.error(st.source, number, 'unclosed "{"')
                    buf.append(ch)
                    i += 1
                    continue
                ref = self._reference(text[i + 1:end], number, st)
                if ref is not None:
                    if buf:
                        items.append(Text("".join(buf)))
                        buf = []
                    items.append(ref)
                i = end + 1
            else:
                buf.append(ch)
                i += 1
        if buf:
            items.append(Text("".join(buf)))
        return items

    def _reference(self, body: str, number: int, st: _File) -> Ref | None:
        shown, colon, target = body.rpartition(":")
        if not colon:
            shown, target = body, body
        target, shown = target.strip(), shown.strip()
        if not target:
            self.error(st.source, number, "empty cross reference")
            return None
        st.refs += 1
        if st.refs == MAX_REFS + 1:
            name = st.topic.name if st.topic is not None else ""
            self.error(st.source, number, f'over 500 cross references in topic "{name}"')
        self.pending.append((st.source, number, target))
        return Ref(shown or target, target)

    # -- directives --

    def _directive(self, line: str, number: int, st: _File,
                   chain: list[tuple[str, str]]) -> None:
        parts = line.split(None, 1)
        word, rest = parts[0], (parts[1].strip() if len(parts) > 1 else "")
        if word == ".topic":
            self._topic(rest, number, st)
        elif word == ".title":
            self._title(rest, number, st)
        elif word == ".keywords":
            if st.topic is None:
                self.error(st.source, number, ".keywords outside a topic")
            else:
                words = [k.strip() for k in rest.replace("\t", " ").split(",") if k.strip()]
                self.keywords += len(words)
                if self.keywords > MAX_KEYWORDS:
                    self.error(st.source, number, f"over {MAX_KEYWORDS} keywords")
                    raise _Stop
                st.topic.keywords.extend(words)
        elif word == ".include":
            self._include(rest, number, st, chain)
        else:
            self.error(st.source, number, f'unknown directive "{word}"')

    def _title(self, rest: str, number: int, st: _File) -> None:
        if st.topic is None:
            self.error(st.source, number, ".title outside a topic")
        elif st.title_seen:
            self.error(st.source, number, f'.title used twice in topic "{st.topic.name}"')
        else:
            st.title_seen = True
            if rest:
                st.topic.title = rest.replace("\t", " ")

    def _where(self, source: str, line: int, here: str) -> str:
        return f"line {line}" if source == here else f"{source}:{line}"

    def _header(self, rest: str, number: int, source: str) -> list[tuple[str, int]] | None:
        """Names and context ids of a ``.topic`` line, or None after reporting errors."""
        if not rest:
            self.error(source, number, "bad .topic header: no topic name")
            return None
        found: list[tuple[str, int]] = []
        bad = False
        local: set[str] = set()
        local_ctx: set[int] = set()
        for item in rest.split(","):
            name, _eq, ctx_text = (part.strip() for part in item.partition("="))
            has_ctx = "=" in item
            problem = self._item_problem(name, ctx_text, has_ctx, number, source,
                                         local, local_ctx)
            if problem:
                self.error(source, number, problem)
                bad = True
                continue
            local.add(name.casefold())
            ctx = int(ctx_text) if has_ctx else 0
            if ctx:
                local_ctx.add(ctx)
            found.append((name, ctx))
        return None if bad else found

    def _item_problem(self, name: str, ctx_text: str, has_ctx: bool, number: int,
                      source: str, local: set[str], local_ctx: set[int]) -> str:
        """The first thing wrong with one ``Name[=N]`` item, or an empty string."""
        if not name and not has_ctx:
            return "bad .topic header: empty name"
        if not _NAME_RE.fullmatch(name):
            return f'name "{name}" is not valid'
        if name.casefold() == "index":
            return '"Index" is reserved'
        first = self.names.get(name.casefold())
        if first is not None or name.casefold() in local:
            where = self._where(first[0], first[1], source) if first else f"line {number}"
            return f'topic "{name}" defined twice (first at {where})'
        if not has_ctx:
            return ""
        if not (ctx_text.isascii() and ctx_text.isdigit()):
            return f'bad .topic header: context id "{ctx_text}" is not a number'
        ctx = int(ctx_text)
        if not 1 <= ctx <= MAX_CONTEXT_ID:
            return f"context id {ctx} out of range 1..{MAX_CONTEXT_ID}"
        seen = self.contexts.get(ctx)
        if seen is not None or ctx in local_ctx:
            where = self._where(seen[0], seen[1], source) if seen else f"line {number}"
            return f"context id {ctx} used twice (first at {where})"
        return ""

    def _topic(self, rest: str, number: int, st: _File) -> None:
        st.seen_topic = True
        st.title_seen = False
        st.refs = 0
        st.topic = HelpTopic("", st.source, number)  # scratch until the header is accepted
        header = self._header(rest, number, st.source)
        if header is None:
            return
        if len(self.topics) >= MAX_TOPICS:
            if not self.too_many_topics:
                self.too_many_topics = True
                self.error(st.source, number, "over 2000 topics")
            return
        for name, ctx in header:
            st.topic.add_name(name, ctx)
            self.names[name.casefold()] = (st.source, number)
            if ctx:
                self.contexts[ctx] = (st.source, number)
        self.topics.append(st.topic)

    # -- includes --

    def _include(self, name: str, number: int, st: _File,
                 chain: list[tuple[str, str]]) -> None:
        source = st.source
        if st.seen_topic:
            self.error(source, number, ".include after the first .topic")
            return
        if not _INCLUDE_RE.fullmatch(name):
            self.error(source, number, f'bad include name "{name}"')
            return
        if len(chain) > MAX_INCLUDE_DEPTH:
            self.error(source, number, f"include depth over {MAX_INCLUDE_DEPTH}")
            return
        if self.loader is None:
            self.error(source, number, f'include "{name}" not found')
            return
        try:
            key, text = self.loader(name)
        except IncludeError as exc:
            self.error(source, number, str(exc))
            return
        except HelpParseError as exc:
            for issue in exc.errors:
                self.error(issue.source, issue.line, issue.message)
            return
        keys = [k for k, _n in chain]
        if key in keys:
            names = [n for _k, n in chain[keys.index(key):]] + [name]
            self.error(source, number, "include cycle: " + " -> ".join(names))
        elif key in self.seen_keys:
            self.error(source, number, f'include "{name}" included twice')
        else:
            self.parse_text(text, name, key, [*chain, (key, name)])

    # -- the end --

    def finish(self, language: str, source: str) -> HelpFile:
        known = set(self.names) | {"index"}
        for where, number, target in self.pending:
            if target.casefold() not in known:
                self.error(where, number, f'unknown topic "{target}" in cross reference')
        if self.errors:
            raise HelpParseError(self.errors)
        return HelpFile(self.topics, self.warnings, language, source)


def parse(text: str, source_name: str,
          loader: Callable[[str], tuple[str, str]] | None = None,
          key: str | None = None, language: str = "") -> HelpFile:
    """Parse help source ``text``. ``loader(name)`` returns ``(key, text)`` for an
    include. Raises :class:`HelpParseError` with every error found."""
    parser = _Parser(loader)
    root_key = key if key is not None else f"<string>:{source_name}"
    try:
        parser.parse_text(text, source_name, root_key, [(root_key, source_name)])
    except _Stop:
        raise HelpParseError(parser.errors) from None
    try:
        return parser.finish(language, source_name)
    except _Stop:
        raise HelpParseError(parser.errors) from None


def parse_path(path: Path) -> tuple[HelpFile, list[tuple[str, int, int]]]:
    """Read and parse a file; also the signatures of every file read, for the cache."""
    name = path.name
    problem = check_open(path)
    if problem:
        raise HelpParseError([HelpIssue(name, 0, f"refused: {problem}")])
    with path.open("rb") as handle:
        data = handle.read(MAX_FILE_BYTES + 1)
    st = os.stat(path)
    text = decode(data, name)
    real = _resolve(path)
    loader = FolderLoader(real.parent)
    match = _LANGUAGE_RE.fullmatch(name)
    help_file = parse(text, name, loader, str(real), match.group(1) if match else "")
    return help_file, [(str(real), st.st_mtime_ns, st.st_size), *loader.files]


__all__ = [
    "HelpIssue", "HelpParseError", "IncludeError", "FolderLoader", "decode", "parse",
    "parse_path",
]
