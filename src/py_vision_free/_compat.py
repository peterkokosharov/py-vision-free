# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""Old names that keep working for one release, with a ``DeprecationWarning``.

``renamed_arg`` is called at the top of a constructor that renamed a keyword
argument; ``renamed_attr`` makes a property that forwards an old attribute name
to the new one. Both say which name to use instead.
"""

from __future__ import annotations

import warnings
from typing import Any

# Default of a deprecated keyword argument: "the caller did not pass it".
UNSET: Any = object()


def renamed_arg[T](owner: str, old: str, new: str, old_value: object, new_value: T) -> T:
    """The value for ``new``: ``new_value``, or ``old_value`` (with a warning) when the
    caller still used the old keyword. Passing both is a ``TypeError``.

    Contract: the new keyword defaults to ``None`` (every renamed scroll-bar
    argument does), so an explicit ``new=None`` counts as "not given" and the
    old value is taken. Do not use this for an argument whose ``None`` means
    something."""
    if old_value is UNSET:
        return new_value
    if new_value is not None:
        raise TypeError(f"{owner}() got both {old!r} and {new!r}; use {new!r}")
    warnings.warn(f"{owner}({old}=...) is deprecated; use {new}=...",
                  DeprecationWarning, stacklevel=3)
    return old_value  # type: ignore[return-value]


def renamed_attr(owner: str, old: str, new: str) -> property:
    """A read/write property ``old`` that warns and forwards to the attribute ``new``."""
    message = f"{owner}.{old} is deprecated; use {owner}.{new}"

    def get(self: object) -> Any:
        warnings.warn(message, DeprecationWarning, stacklevel=2)
        return getattr(self, new)

    def put(self: object, value: object) -> None:
        warnings.warn(message, DeprecationWarning, stacklevel=2)
        setattr(self, new, value)

    return property(get, put, doc=f"Deprecated alias of ``{new}``.")
