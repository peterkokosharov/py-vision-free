# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Input validators for ``InputLine`` (and any other text-editing view).

A validator answers three questions about a piece of text:

* ``is_valid_input(text)`` - may the user keep typing? Called after every edit
  with the candidate text; incomplete text is fine. Returns ``(ok, text)``
  where ``text`` may be a corrected version (upper-casing, auto-filled
  literals) that the caller should adopt.
* ``is_valid(text)`` - is the text complete and acceptable as a final value?
* ``validate(text)`` - ``is_valid`` plus the ``error()`` hook: when the text
  is not acceptable, ``error()`` is called once and ``False`` is returned.
  Override ``error()`` to show a message.

``PXPictureValidator`` implements a small picture-mask language, written
here from its documented behavior:

    #   a digit                ?   a letter
    &   a letter, upper-cased  !   any character, upper-cased
    @   any character
    [x] optional part          {a,b} one of several alternatives
    *n  exactly n repetitions of the next item (n omitted: any number)
    ;c  the literal character c (escapes the specials above)
    any other character is a literal, matched without regard to case.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator

VS_OK = 0
VS_SYNTAX = 1  # the picture mask itself is malformed


class Validator:
    """Base class: accepts everything."""

    def __init__(self) -> None:
        self.status = VS_OK

    def error(self) -> None:
        """Hook called by ``validate`` when the text is rejected."""

    def is_valid(self, text: str) -> bool:
        """True when ``text`` is acceptable as a final value."""
        return True

    def is_valid_input(self, text: str, suppress_fill: bool = False) -> tuple[bool, str]:
        """Check text while it is typed; returns ``(ok, possibly_adjusted_text)``."""
        return True, text

    def validate(self, text: str) -> bool:
        """Check ``text`` with ``is_valid``; call ``error`` and return False if rejected."""
        if self.is_valid(text):
            return True
        self.error()
        return False


class FilterValidator(Validator):
    """Accepts only text made of the allowed characters."""

    def __init__(self, valid_chars: str):
        super().__init__()
        self.valid_chars = valid_chars

    def _all_allowed(self, text: str) -> bool:
        return all(c in self.valid_chars for c in text)

    def is_valid(self, text: str) -> bool:
        """True when every character of ``text`` is allowed."""
        return self._all_allowed(text)

    def is_valid_input(self, text: str, suppress_fill: bool = False) -> tuple[bool, str]:
        """Accept the typed text only if every character is allowed."""
        return self._all_allowed(text), text


class RangeValidator(FilterValidator):
    """Accepts integers between ``min_val`` and ``max_val`` inclusive."""

    def __init__(self, min_val: int, max_val: int):
        super().__init__("0123456789-" if min_val < 0 else "0123456789")
        self.min = min_val
        self.max = max_val

    def is_valid(self, text: str) -> bool:
        """True when ``text`` is an allowed integer between ``min`` and ``max``."""
        if not self._all_allowed(text):
            return False
        try:
            value = int(text)
        except ValueError:
            return False
        return self.min <= value <= self.max


class LookupValidator(Validator):
    """Accepts text for which ``lookup`` is true; the base accepts all."""

    def lookup(self, text: str) -> bool:
        """True when ``text`` is found; subclasses override this (the base accepts all)."""
        return True

    def is_valid(self, text: str) -> bool:
        """True when ``lookup`` finds ``text``."""
        return self.lookup(text)


class StringLookupValidator(LookupValidator):
    """Accepts only exact (case-sensitive) members of a string list."""

    def __init__(self, strings: Iterable[str]):
        super().__init__()
        self.strings = list(strings)

    def lookup(self, text: str) -> bool:
        """True when ``text`` is one of ``strings``."""
        return text in self.strings


class RuleValidator(Validator):
    """Accepts text for which ``rule(text)`` is true (for example a check-digit function).

    ``valid_chars``, if given, limits what may be typed; the full rule runs
    only when the final value is checked.
    """

    def __init__(self, rule: Callable[[str], bool], valid_chars: str | None = None):
        super().__init__()
        self.rule = rule
        self.valid_chars = valid_chars

    def is_valid(self, text: str) -> bool:
        """True when the rule function accepts ``text``."""
        return bool(self.rule(text))

    def is_valid_input(self, text: str, suppress_fill: bool = False) -> tuple[bool, str]:
        """Accept typed text only if all characters are in ``valid_chars`` (when set)."""
        if self.valid_chars is None:
            return True, text
        return all(c in self.valid_chars for c in text), text


# -- picture masks -----------------------------------------------------------

# Match outcomes.
ERROR, EMPTY, INCOMPLETE, COMPLETE = "error", "empty", "incomplete", "complete"

# A mask is a tuple of nodes:
#   ("char", mode, literal)   mode is "lit" or one of "#?&!@"
#   ("opt", nodes)            optional group
#   ("alt", [nodes, ...])     alternatives
#   ("rep", count, node)      count == 0 means any number
_PLACEHOLDERS = "#?&!@"


class _MaskSyntaxError(Exception):
    pass


def _parse_seq(mask: str, i: int, closer: str) -> tuple[tuple, int]:
    """Parse items until ``closer`` ("" = end of mask; "}" also stops at a comma)."""
    items: list[tuple] = []
    while i < len(mask):
        c = mask[i]
        if closer == "}" and c in ",}":
            return tuple(items), i
        if closer == "]" and c == "]":
            return tuple(items), i
        node, i = _parse_item(mask, i)
        items.append(node)
    if closer:
        raise _MaskSyntaxError("unclosed group")
    return tuple(items), i


def _parse_item(mask: str, i: int) -> tuple[tuple, int]:
    c = mask[i]
    if c == "[":
        inner, i = _parse_seq(mask, i + 1, "]")
        return ("opt", inner), i + 1
    if c == "{":
        alts = []
        i += 1
        while True:
            seq, i = _parse_seq(mask, i, "}")
            alts.append(seq)
            if mask[i] == "}":
                return ("alt", tuple(alts)), i + 1
            i += 1  # skip the comma
    if c in "]}":
        raise _MaskSyntaxError("unmatched closing bracket")
    if c == "*":
        i += 1
        j = i
        while j < len(mask) and mask[j].isdigit():
            j += 1
        count = int(mask[i:j]) if j > i else 0
        if j >= len(mask) or mask[j] in "]},":
            raise _MaskSyntaxError("repetition without an item")
        node, j = _parse_item(mask, j)
        return ("rep", count, node), j
    if c == ";":
        if i + 1 >= len(mask):
            raise _MaskSyntaxError("escape at end of mask")
        return ("char", "lit", mask[i + 1]), i + 2
    if c in _PLACEHOLDERS:
        return ("char", c, c), i + 1
    return ("char", "lit", c), i + 1


def _nullable(node: tuple) -> bool:
    kind = node[0]
    if kind == "char":
        return False
    if kind == "opt":
        return True
    if kind == "alt":
        return any(all(_nullable(n) for n in seq) for seq in node[1])
    return node[1] == 0 or _nullable(node[2])


def _match_char(node: tuple, ch: str) -> str | None:
    """The (possibly upper-cased) character if ``ch`` fits, else None."""
    mode, lit = node[1], node[2]
    if mode == "lit":
        return ch if ch.upper() == lit.upper() else None
    if mode == "#":
        return ch if ch in "0123456789" else None
    if mode == "?":
        return ch if ch.isalpha() else None
    if mode == "&":
        return ch.upper() if ch.isalpha() else None
    if mode == "!":
        return ch.upper()
    return ch  # "@"


def _solve(items: tuple, s: str, i: int, out: str) -> Iterator[tuple]:
    """Yield ``("done", out, ())`` for each way the whole of ``s`` fits the
    items exactly, and ``("partial", out, rest)`` for each way ``s`` runs out
    while the mask still wants more (``rest`` is the unmatched mask tail).

    Depth-first search with an explicit stack, so the nesting depth does not
    grow with the length of the input. Branches are tried in mask order. Each
    (remaining items, position) state is explored only once, the first time it
    is reached (the preferred path), which keeps overlapping alternatives under
    repetition polynomial and stops empty iterations of a nullable repeated
    item from looping forever.
    """
    stack = [(items, i, out)]
    seen: set[tuple] = set()
    while stack:
        items, i, out = stack.pop()
        state = (items, i)
        if state in seen:
            continue
        seen.add(state)
        if not items:
            if i == len(s):
                yield "done", out, ()
            continue
        head, rest = items[0], items[1:]
        kind = head[0]
        if kind == "char":
            if i == len(s):
                yield "partial", out, items
                continue
            got = _match_char(head, s[i])
            if got is not None:
                stack.append((rest, i + 1, out + got))
        elif kind == "opt":
            stack.append((rest, i, out))
            stack.append((head[1] + rest, i, out))
        elif kind == "alt":
            for seq in reversed(head[1]):
                stack.append((seq + rest, i, out))
        else:  # rep
            count, node = head[1], head[2]
            if count > 0:
                stack.append(((node,) * count + rest, i, out))
            else:
                # Any number of iterations; the visited-state check rejects an
                # iteration that consumed nothing and returns to the same state.
                stack.append(((node, head) + rest, i, out))
                stack.append((rest, i, out))


class PXPictureValidator(Validator):
    """Validates text against a picture mask (see the module docstring)."""

    def __init__(self, mask: str, auto_fill: bool = False):
        super().__init__()
        self.mask = mask
        self.auto_fill = auto_fill
        try:
            self._items, _ = _parse_seq(mask, 0, "")
        except (_MaskSyntaxError, IndexError):
            self._items = ()
            self.status = VS_SYNTAX

    def _match(self, text: str, fill: bool) -> tuple[str, str]:
        """Return ``(outcome, text)``; ``text`` is the corrected text."""
        if text == "":
            return EMPTY, text
        first_partial = None
        for kind, out, rest in _solve(self._items, text, 0, ""):
            if kind == "done":
                return COMPLETE, out
            if first_partial is None:
                first_partial = (out, rest)
        if first_partial is None:
            return ERROR, text
        out, rest = first_partial
        if fill:
            while rest and rest[0][0] == "char" and rest[0][1] == "lit":
                out += rest[0][2]
                rest = rest[1:]
        return INCOMPLETE, out

    def is_valid(self, text: str) -> bool:
        """True when ``text`` completely matches the picture mask."""
        if self.status != VS_OK:
            return False
        return self._match(text, False)[0] == COMPLETE

    def is_valid_input(self, text: str, suppress_fill: bool = False) -> tuple[bool, str]:
        """Match typed text against the mask, auto-filling literals; returns ``(ok, text)``."""
        if self.status != VS_OK:
            return True, text  # a broken mask must not lock the field
        outcome, new = self._match(text, self.auto_fill and not suppress_fill)
        if outcome == ERROR:
            return False, text
        return True, new
