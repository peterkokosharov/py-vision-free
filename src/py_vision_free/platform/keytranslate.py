# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Physical key -> logical key: the Esc-prefix fallback and the profile aliases.

Both run once where events leave the backend (``Program._collect``), before any routing, so the
application and the hard-wired checks only ever see the classic key names.

* **Esc prefix** (every terminal, Midnight Commander style): a *lone* Esc is held for up to
  ``esc_prefix_ms``; a digit then means F1..F9 (``0`` is F10), a letter means Alt+letter, a second Esc
  gives one Esc at once, any other event or the timeout gives the Esc and then the event. An Esc that
  is followed within the decoder's own escape timeout is already Alt+key (so Alt+1..9 still work).
* **Aliases**: a physical key the active profile names for a logical key (``Ctrl+W`` for
  ``Alt+F3``, a user's ``Alt+H`` for ``F1``) is renamed to the logical key.

The clock is passed in, so tests drive it without sleeping. Standard library only.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..events import Event, EventKind, Mod, key_event
from .keyprofile import KeyProfile, canon_key, parse_spec, spec_of


def inverse_aliases(profile: KeyProfile) -> dict[str, str]:
    """``{physical spec: logical spec}`` for the aliases that are real keys (not ``Esc n``); a bare
    printable character is never an alias, so typing cannot be hijacked."""
    out: dict[str, str] = {}
    for logical, physical in profile.aliases.items():
        for phys in physical:
            parsed = parse_spec(phys)
            if parsed is None:
                continue
            name, mods = parsed
            if mods == Mod.NONE and len(name) == 1:
                continue
            out.setdefault(spec_of(name, mods), logical)
    return out


class KeyTranslator:
    """Turns terminal key events into logical ones (see the module)."""

    def __init__(self, esc_prefix_ms: float = 0, profile: KeyProfile | None = None):
        self.esc_prefix = max(0.0, esc_prefix_ms) / 1000.0
        self._inverse: dict[str, tuple[str, Mod]] = {}
        self.modal = False  # a modal dialog is open: Esc then a letter is not Alt+letter
        self._held_at: float | None = None
        if profile is not None:
            self.set_profile(profile)

    def set_profile(self, profile: KeyProfile) -> None:
        """Use the aliases of ``profile`` from now on."""
        inverse: dict[str, tuple[str, Mod]] = {}
        for phys, logical in inverse_aliases(profile).items():
            parsed = parse_spec(logical)
            if parsed is not None:
                inverse[phys] = parsed
        self._inverse = inverse

    @property
    def holding(self) -> bool:
        """True while a lone Esc is held back."""
        return self._held_at is not None

    def clear_hold(self) -> None:
        """Forget a held Esc (a dialog opened: type-ahead is dropped)."""
        self._held_at = None

    def read(self, read, timeout: float | None, clock) -> list[Event]:
        """``read(timeout)`` the backend, bounded by the hold deadline, and translate the result with
        the time *after* the read (a read may block for seconds)."""
        hold = self.timeout(clock())
        if hold is not None:
            timeout = hold if timeout is None else min(timeout, hold)
        events = read(timeout)
        return self.process(events, clock())

    def timeout(self, now: float) -> float | None:
        """Seconds until the held Esc is due, or None when nothing is held."""
        if self._held_at is None:
            return None
        return max(0.0, self._held_at + self.esc_prefix - now)

    def process(self, events: Iterable[Event], now: float) -> list[Event]:
        """Translate ``events``; a held Esc is released when it is due or something else arrives."""
        out: list[Event] = []
        if self._held_at is not None and now >= self._held_at + self.esc_prefix:
            out.append(key_event("Esc"))
            self._held_at = None
        for ev in events:
            if self._held_at is not None:
                out.extend(self._after_esc(ev))
                continue
            if self._is_lone_esc(ev) and self.esc_prefix > 0:
                self._held_at = now
                continue
            out.append(self._alias(ev))
        return out

    @staticmethod
    def _is_lone_esc(ev: Event) -> bool:
        return ev.kind == EventKind.KEY and ev.key == "Esc" and ev.mods == Mod.NONE

    def _after_esc(self, ev: Event) -> list[Event]:
        """``ev`` arrived while an Esc is held: decide what the pair means."""
        self._held_at = None
        if self._is_lone_esc(ev):
            return [key_event("Esc")]  # Esc Esc: one Esc, at once
        if ev.kind == EventKind.KEY and ev.mods == Mod.NONE and len(ev.key) == 1:
            if ev.key in "0123456789":
                return [key_event(f"F{10 if ev.key == '0' else int(ev.key)}")]
            if ev.key.isalpha() and not self.modal:
                return [key_event(ev.key.upper(), Mod.ALT, text=ev.text or ev.key.lower())]
        return [key_event("Esc"), self._alias(ev)]

    def _alias(self, ev: Event) -> Event:
        if ev.kind != EventKind.KEY or not self._inverse:
            return ev
        hit = self._inverse.get(spec_of(canon_key(ev.key, ev.mods), ev.mods))
        if hit is None:
            return ev
        return key_event(hit[0], hit[1])
