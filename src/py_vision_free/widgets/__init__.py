# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-sonnet-5-5, claude-opus-5-5
"""Widget set for py_vision_free phase 1."""

from .busy import BusyIndicator
from .button import Button
from .cluster import CheckBoxes, MultiCheckBoxes, RadioButtons
from .combobox import ComboBox
from .diffview import DiffView
from .history import History, HistoryStore, HistoryWindow
from .inputline import InputLine
from .listbox import ListBox, SortedListBox
from .listviewer import ListViewer
from .markdown import MarkdownRenderer, MarkdownStream, render_markdown
from .memo import Memo
from .menu import (
    InfoLine,
    MenuBar,
    MenuBox,
    MenuItem,
    MenuPopup,
    StatusItem,
    StatusLine,
    StatusSegment,
    SubMenu,
)
from .msgbox import (
    MF_CANCEL_BUTTON,
    MF_CONFIRMATION,
    MF_ERROR,
    MF_INFORMATION,
    MF_NO_BUTTON,
    MF_OK_BUTTON,
    MF_WARNING,
    MF_YES_BUTTON,
    PERMISSION_ALLOW,
    PERMISSION_BUTTONS,
    PERMISSION_DENY,
    ask_permission,
    build_message_box_flags,
    build_permission_box,
    input_box,
    message_box,
    message_box_flags,
)
from .prompt import PromptMemo
from .richview import RichView, Span
from .scrollbar import ScrollBar
from .scroller import Scroller
from .spinner import Spinner
from .static import Label, ParamText, StaticText
from .tabs import TabDialog, TabPage, TabStrip
from .terminal import Terminal, TextDevice
from .transcript import Entry, TranscriptView

__all__ = [
    "Entry",
    "TranscriptView",
    "MarkdownRenderer",
    "MarkdownStream",
    "render_markdown",
    "BusyIndicator",
    "PromptMemo",
    "StatusSegment",
    "Button",
    "CheckBoxes",
    "MultiCheckBoxes",
    "MenuPopup",
    "RadioButtons",
    "ComboBox",
    "Memo",
    "Spinner",
    "TabDialog",
    "TabPage",
    "TabStrip",
    "History",
    "HistoryStore",
    "HistoryWindow",
    "InputLine",
    "ListBox",
    "ScrollBar",
    "RichView",
    "Span",
    "DiffView",
    "Scroller",
    "StaticText",
    "Label",
    "MenuBar",
    "MenuBox",
    "MenuItem",
    "SubMenu",
    "StatusLine",
    "StatusItem",
    "InfoLine",
    "message_box",
    "SortedListBox",
    "ListViewer",
    "ParamText",
    "input_box",
    "message_box_flags",
    "build_message_box_flags",
    "build_permission_box",
    "ask_permission",
    "PERMISSION_ALLOW",
    "PERMISSION_BUTTONS",
    "PERMISSION_DENY",
    "MF_WARNING",
    "MF_ERROR",
    "Terminal",
    "TextDevice",
    "MF_INFORMATION",
    "MF_CONFIRMATION",
    "MF_YES_BUTTON",
    "MF_NO_BUTTON",
    "MF_OK_BUTTON",
    "MF_CANCEL_BUTTON",
]
