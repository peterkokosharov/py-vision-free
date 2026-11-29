# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""``python -m py_vision_free.help check FILE``: check a help source from the command line.

Prints one line per problem, ``file:line: message`` for an error and
``file:line: warning: message`` for a warning (a control character that was replaced).
Exit status: 0 clean, 1 errors (or the file cannot be read, or bad usage), 2 only
warnings. A script that treats any non-zero status as failure should expect the 2.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .format import HelpParseError
from .model import load

USAGE = "usage: python -m py_vision_free.help check FILE"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "check":
        print(USAGE, file=sys.stderr)
        return 1
    path = Path(args[1])
    try:
        help_file = load(path)
    except HelpParseError as exc:
        for issue in exc.errors:
            print(issue)
        return 1
    except OSError as exc:
        print(f"{path.name}: cannot read: {exc.strerror or exc}")
        return 1
    for warning in help_file.warnings:
        print(f"{warning.source}:{warning.line}: warning: {warning.message}")
    return 2 if help_file.warnings else 0


def _tolerant_output() -> None:
    """A help file may quote any character; an output that cannot show it (a cp1252
    pipe on Windows, ``PYTHONIOENCODING=ascii``) gets an escape, not a traceback."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")


if __name__ == "__main__":
    _tolerant_output()
    sys.exit(main())
