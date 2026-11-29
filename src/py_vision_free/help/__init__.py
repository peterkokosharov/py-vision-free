# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Help system: a small plain-text help format, a viewer and context help (F1).

This is the reference for the source format. A help source is a UTF-8 text file,
usually ``name.<lang>.help.txt``, made of topics. Check one with
``python -m py_vision_free.help check FILE``.

::

    ; a comment (column 0, outside a fenced block)
    .include common.help.txt              <- only before the first .topic
    .topic FileOpen=1001, OpenFile        <- name[=context id], alias[=id], ...
    .title Opening a file                 <- heading and index text
    .keywords open, load, file            <- extra index entries

    Use {the file dialog:FileDialog} to pick a file. Lines of one
    paragraph are joined and wrapped to the window width.

    - A list item wraps with a hanging indent.
    - Another one; see {Index}.

    ```
    literal block: kept as typed, never wrapped, {braces} stay literal
    ```

Each line follows one rule, checked in this order:

* ``;`` in column 0: comment. ``;;x`` in column 0 is the text ``;x``.
* ``.`` in column 0: a directive (``.topic``, ``.title``, ``.keywords``,
  ``.include``); anything else is an error. ``..x`` in column 0 is the text ``.x``.
* a line that is exactly three backticks (trailing spaces allowed) opens and closes a
  literal block.
* a blank line ends a paragraph or list item.
* ``- `` at the start begins a list item; following non-blank lines continue it.
* anything else is paragraph text; consecutive lines join with one space.

Topic names are ``[A-Za-z][A-Za-z0-9_]{0,63}``, matched without regard to case. A
context id is a decimal number 1..65535, unique in the whole set. ``Index`` is
reserved: that topic is generated (every title and keyword, sorted).

A cross reference is ``{text:Target}``, or ``{Target}`` to show the topic name; ``{{``
and ``}}`` are literal braces. A reference stays on one line and its target must
exist. ``.include name`` takes one bare file name (``[A-Za-z0-9_-]+`` parts ending in
``.help.txt``), resolved inside the folder of the first file, at most 4 deep, and
never twice.

Limits: file 1 MiB, whole set 4 MiB, 2000 topics, lines of 4096 characters, 500
references per topic, 10000 keywords in the whole set, 20 errors reported. Tabs become 4 spaces in a literal block and
one space elsewhere. Control characters and bidirectional controls are replaced by a
placeholder (a warning, not an error). There are no inline styles in this version.

Keys in the help window: Tab / Shift+Tab select references, Enter follows, Alt+F1 or
Backspace or Alt+Left go back, Shift+F1 shows the index, Esc closes.
"""

from .context import (
    LanguageDiff,
    compare_languages,
    help_path_for,
    install_help,
    languages_from_env,
    show_help,
)
from .format import HelpIssue, HelpParseError
from .model import HelpFile, HelpTopic, load, loads
from .viewer import HelpViewer, HelpWindow

__all__ = [
    "HelpFile", "HelpIssue", "HelpParseError", "HelpTopic", "HelpViewer", "HelpWindow",
    "LanguageDiff", "compare_languages", "help_path_for", "install_help",
    "languages_from_env", "load", "loads", "show_help",
]
