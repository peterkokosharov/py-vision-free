# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Text editing views: :class:`Editor` and its :class:`Indicator`.

``Memo`` (in ``widgets``) is a thin subclass of :class:`Editor`, and the widgets
package imports this one, so the widgets package is loaded first here; that
keeps the import order the same whichever of the two a program imports first.
"""

from .. import widgets as _widgets  # noqa: F401  (import order, see above)
from .editor import Editor  # noqa: E402
from .indicator import Indicator  # noqa: E402

__all__ = [
    "Editor",
    "Indicator",
]
