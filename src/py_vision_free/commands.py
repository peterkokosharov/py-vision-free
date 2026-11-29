# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Command ids that belong to the command-set machinery.

The command set itself lives on the program (``enable_commands``,
``disable_commands``, ``command_enabled``): a plain set with no size cap, every
command enabled until it is disabled. After a change the program broadcasts
:data:`COMMAND_SET_CHANGED` once at the next idle, so buttons, menu items and
status-line items can redraw greyed or normal.
"""

from __future__ import annotations

from .events import CMD_USER, Command

COMMAND_SET_CHANGED: int = Command.COMMAND_SET_CHANGED

# Screen commands handed out by a ScreenSwitcher start here (one id per screen,
# in the order the screens were given), well above the usual CMD_USER+n range.
CMD_SCREEN_BASE: int = CMD_USER + 900

__all__ = ["COMMAND_SET_CHANGED", "CMD_SCREEN_BASE"]
