# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The calculator gadget: a Decimal model and a keypad window.

``Calculator`` is a plain four-function calculator that runs each operator at once,
left to right (``2+3*4=`` is 20). All numbers are ``decimal.Decimal``; there is no
float anywhere. A result is rounded half up (ties go away from zero) to
``FRACTION_DIGITS`` fraction digits, and a result with more than ``MAX_DIGITS`` integer
digits, or a division by zero, shows ``Error`` until Clear or a digit is pressed.

Keys (the characters the model takes): ``0``-``9`` ``.`` ``+`` ``-`` ``*`` ``/`` ``=``
``C`` (clear) ``N`` (change sign) ``%`` (divide the shown number by 100) ``B`` (backspace).
``CalcWindow`` maps the real keys and mouse clicks on the drawn keypad to these.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Context, Decimal, DivisionByZero, InvalidOperation

from py_vision_free.events import Event, EventKind, Mod
from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.views import Option, View
from py_vision_free.window import Window

MAX_DIGITS = 15
FRACTION_DIGITS = 12
_QUANTUM = Decimal(1).scaleb(-FRACTION_DIGITS)
_CONTEXT = Context(prec=80)
_OPERATORS = "+-*/"
_DIGITS = "0123456789"


def _format(number: Decimal) -> str:
    """A plain decimal string with no exponent and no trailing fraction zeros."""
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


class Calculator:
    """The calculator state. Drive it with :meth:`press`; read :attr:`display`."""

    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        self._text = "0"
        self._typing = False  # True while the digits of a number are being entered
        self._operand = False  # True once a number was entered or changed after an operator
        self._acc: Decimal | None = None
        self._op: str | None = None
        self.error = False

    @property
    def display(self) -> str:
        return "Error" if self.error else self._text

    @property
    def value(self) -> Decimal:
        return Decimal(0) if self.error else Decimal(self._text)

    # -- keys ----------------------------------------------------------------

    def press(self, key: str) -> None:
        if len(key) != 1:
            return  # one key at a time; "" would match every ``in`` test below
        if self.error:
            if key == "C":
                self.clear()
            elif key in _DIGITS or key == ".":
                self.clear()
                self._press(key)
            return
        self._press(key)

    def _press(self, key: str) -> None:
        if key in _DIGITS + ".N%":
            self._operand = True  # an operator pressed next runs instead of replacing
        if key in _DIGITS:
            self._digit(key)
        elif key == ".":
            self._point()
        elif key in _OPERATORS:
            self._operator(key)
        elif key == "=":
            self._equals()
        elif key == "C":
            self.clear()
        elif key == "N":
            self._negate()
        elif key == "%":
            self._set(self.value / 100)
        elif key == "B":
            self._backspace()

    def _digit_count(self) -> int:
        return sum(1 for ch in self._text if ch in _DIGITS)

    def _digit(self, key: str) -> None:
        if not self._typing or self._text == "0":
            self._text = key
            self._typing = True
        elif self._digit_count() < MAX_DIGITS:
            self._text += key

    def _point(self) -> None:
        if not self._typing:
            self._text = "0."
            self._typing = True
        elif "." not in self._text and self._digit_count() < MAX_DIGITS:
            self._text += "."

    def _backspace(self) -> None:
        if self._typing:
            self._text = self._text[:-1]
            if self._text in ("", "-", "-0"):
                self._text = "0"

    def _negate(self) -> None:
        if self._text.startswith("-"):
            self._text = self._text[1:]
        elif self.value != 0:
            self._text = "-" + self._text

    # -- arithmetic ----------------------------------------------------------

    def _operator(self, key: str) -> None:
        if self._op is not None and not self._operand:
            self._op = key  # a second operator in a row replaces the first
            return
        self._finish_pending()
        if not self.error:
            self._acc = self.value
            self._op = key
            self._typing = False
            self._operand = False

    def _equals(self) -> None:
        if self._op is not None:
            self._finish_pending()
            self._acc = None
            self._op = None
        self._typing = False

    def _finish_pending(self) -> None:
        """Run the waiting operator on the shown number (a no-op without one)."""
        if self._op is None or self._acc is None:
            return
        try:
            result = self._compute(self._acc, self._op, self.value)
        except (DivisionByZero, InvalidOperation):
            self.error = True
            return
        self._set(result)

    @staticmethod
    def _compute(left: Decimal, op: str, right: Decimal) -> Decimal:
        if op == "+":
            return _CONTEXT.add(left, right)
        if op == "-":
            return _CONTEXT.subtract(left, right)
        if op == "*":
            return _CONTEXT.multiply(left, right)
        return _CONTEXT.divide(left, right)

    def _set(self, number: Decimal) -> None:
        """Show ``number`` rounded half up; too many integer digits is an error."""
        rounded = number.quantize(_QUANTUM, rounding=ROUND_HALF_UP, context=_CONTEXT)
        if len(rounded.as_tuple().digits) - FRACTION_DIGITS > MAX_DIGITS:
            self.error = True
            return
        self._text = _format(rounded)
        self._typing = False


# -- view ----------------------------------------------------------------------

KEYPAD = ("C789/", "N456*", "%123-", "B0.=+")
CELL = 5
WIDTH = CELL * 5


class CalcView(View):
    """The display row and the 5 x 4 keypad under it."""

    def __init__(self, bounds: Rect, calc: Calculator):
        super().__init__(bounds)
        self.calc = calc
        self.options |= Option.SELECTABLE

    def draw(self, ctx: DrawContext) -> None:
        shown = self.calc.display
        if len(shown) > WIDTH - 1:
            shown = "<" + shown[-(WIDTH - 2):]
        screen = self.get_style("list")
        ctx.fill(Rect(0, 0, WIDTH, 1), " ", screen)
        ctx.write_text(WIDTH - 1 - len(shown), 0, shown, screen)
        keys = self.get_style("button")
        ctx.fill(Rect(0, 1, WIDTH, 5), " ", self.get_style("window"))
        for row, line in enumerate(KEYPAD):
            for col, key in enumerate(line):
                ctx.write_text(col * CELL + 1, row + 1, f" {key} ", keys)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and not ev.mods & (Mod.CTRL | Mod.ALT):
            key = self._key_for(ev)
            if key:
                self.calc.press(key)
                self.draw_view()
                ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN:
            origin = self.abs_origin()
            row, col = ev.mouse.y - origin.y - 1, (ev.mouse.x - origin.x) // CELL
            if 0 <= row < len(KEYPAD) and 0 <= col < 5 and ev.mouse.x >= origin.x:
                self.calc.press(KEYPAD[row][col])
                self.draw_view()
                ev.clear()

    @staticmethod
    def _key_for(ev: Event) -> str:
        if ev.key == "Enter":
            return "="
        if ev.key == "Backspace":
            return "B"
        if ev.key in ("Delete", "Esc"):
            return "C"
        char = ev.text or (ev.key if len(ev.key) == 1 else "")
        char = char.upper()
        if char in _DIGITS or char in _OPERATORS or char in ".=%CNB":
            return char
        return ""


class CalcWindow(Window):
    TITLE = "Calculator"

    def __init__(self, x: int, y: int):
        super().__init__(Rect(x, y, x + WIDTH + 2, y + 7), self.TITLE,
                         zoomable=False, resizable=False)
        self.calc = Calculator()
        self.view = CalcView(Rect(1, 1, 1 + WIDTH, 6), self.calc)
        self.insert(self.view)
        self.focus_child(self.view)
