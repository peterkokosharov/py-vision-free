#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-4-8, claude-opus-5-5
"""Write plain-text screen pictures of the examples to docs/screens/.

    python tools/make_screens.py

Each example has a ``screen_snapshot()`` helper that builds it on a headless
80 x 25 terminal; the tests compare the stored pictures with fresh ones.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def load(name: str):
    """Import ``examples/<name>.py`` as a module."""
    spec = importlib.util.spec_from_file_location(f"{name}_example", ROOT / "examples" / f"{name}.py")
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load examples/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path: Path, text: str) -> None:
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print("wrote", path)


def main() -> int:
    out = ROOT / "docs" / "screens"
    os.makedirs(out, exist_ok=True)
    for name in ("hello", "mmenu", "palette"):
        write(out / f"{name}.txt", load(name).screen_snapshot())

    from py_vision_free import icons

    write(out / "icons.txt", icons.table_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
