# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Which paths a text editor and the file dialogs may open or write.

A file dialog hands back any name the user typed, and a name can point at
something that is not a file: a device (``/dev/zero``, ``NUL``), a pipe that
blocks forever, a socket. Opening or writing those from a text editor hangs the
screen or, worse, silently throws the user's text away (``NUL``). This module is
the one place that says no. It only looks at names and at ``stat``; it never opens
anything (a FIFO would block).

* ``check_open(path)`` and ``check_save(path)`` return ``None`` when the path is
  acceptable, or a short message saying why not. A path that does not exist is
  fine for both (opening it later fails with the normal "no such file" error;
  saving creates it) unless its name is reserved on Windows.
* An existing target must be a regular file after symbolic links are followed.
* On Windows these names are devices whatever the extension: CON, PRN, AUX, NUL,
  COM0-9 and LPT0-9 (also with the superscript digits), CONIN$, CONOUT$, CLOCK$;
  trailing dots and spaces do not change that. The device namespace
  ``\\\\.\\``, the raw file namespace ``\\\\?\\`` (GLOBALROOT, Volume GUID and
  drive paths alike) and the NT object prefix ``\\??\\`` are refused.
* Elsewhere (POSIX) anything under ``/proc``, ``/sys`` or ``/dev`` is refused,
  judged on the path as typed and on its real path after symbolic links, so a
  link such as ``/dev/stdin`` -> ``/proc/self/fd/0`` is caught too
  (docs/FORBIDDEN-PATHS.md U4).
* ``safe_display_name(name)`` makes a file name fit to draw: control characters,
  lone surrogates and the bidirectional override characters (which can make a
  name read backwards) become ``?``.
"""

from __future__ import annotations

import os
import posixpath
import re
import stat
from pathlib import Path

_WINDOWS = os.name == "nt"  # a seam for the tests
_stat = os.stat  # a seam for the tests: patch this, never the shared os module
_realpath = os.path.realpath  # the same, for resolving symbolic links
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"}
_NUMBERED = re.compile(r"(COM|LPT)[0-9¹²³]\Z")
# The device namespace and the raw file namespace (which includes GLOBALROOT and
# Volume{GUID}): neither is a human file path, see docs/FORBIDDEN-PATHS.md 1.4.
_DEVICE_PREFIXES = ("\\\\.\\", "\\\\?\\", "\\??\\")  # \??\ is the NT object prefix
# POSIX kernel and device trees: never a document (docs/FORBIDDEN-PATHS.md U4).
_PSEUDO_ROOTS = frozenset({"proc", "sys", "dev"})
_BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def is_reserved_windows_name(name: str) -> bool:
    """Is ``name`` a Windows device name (``nul``, ``CON.txt``, ``com1 .``)?
    Checked on every system; the callers only apply it on Windows."""
    stem = name.split(".")[0].rstrip(" ").upper()
    return stem in _RESERVED or bool(_NUMBERED.match(stem))


def safe_display_name(name: str) -> str:
    """``name`` with every character that must not reach the screen as ``?``."""
    out = []
    for ch in name:
        if (ch < " " or "\x7f" <= ch <= "\x9f" or "\ud800" <= ch <= "\udfff"
                or ch in _BIDI):
            out.append("?")
        else:
            out.append(ch)
    return "".join(out)


def _windows_problem(path: Path) -> str | None:
    text = str(path).lower()
    if text.startswith(_DEVICE_PREFIXES):
        return f"{path} is a device path"
    for part in path.parts:
        if is_reserved_windows_name(part):
            return f"{part} is a reserved device name"
    return None


def _pseudo_fs_problem(path: Path) -> str | None:
    """A message when ``path``, as typed or after links, lies under /proc, /sys or /dev."""
    for candidate in (path, Path(_realpath(path))):
        text = posixpath.normpath(candidate.as_posix())
        if not text.startswith("/"):
            continue  # relative: its real path (the other candidate) is absolute
        top = text.lstrip("/").split("/", 1)[0]
        if top in _PSEUDO_ROOTS:
            return f"{path} is a system device or kernel file (/{top}), not a document"
    return None


def _kind_problem(path: Path) -> str | None:
    """A message when ``path`` exists and is not a regular file (links followed)."""
    try:
        mode = _stat(path).st_mode
    except (OSError, ValueError):
        return None  # missing or unreadable: the real open or write reports it
    if stat.S_ISREG(mode):
        return None
    return f"{path.name} is not a regular file"


def _check(path: str | os.PathLike) -> str | None:
    path = Path(path)
    problem = _windows_problem(path) if _WINDOWS else _pseudo_fs_problem(path)
    if problem:
        return problem
    return _kind_problem(path)


def check_open(path: str | os.PathLike) -> str | None:
    """``None`` if ``path`` may be opened for editing, else the reason not."""
    return _check(path)


def check_save(path: str | os.PathLike) -> str | None:
    """``None`` if ``path`` may be written, else the reason not."""
    return _check(path)
