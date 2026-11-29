#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""Write the API reference to docs/api/ from the docstrings (standard library only).

One Markdown page per public module of ``py_vision_free``:
the module docstring, then each public class (signature, docstring, public
methods and properties) and function, then the module's constants.
``docs/api/README.md`` is the index. Deprecated shims and private modules
(a name part starting with ``_``) are left out.

    python tools/make_api_docs.py           # write the pages
    python tools/make_api_docs.py --check   # exit 1 when a page is missing or stale
"""

from __future__ import annotations

import ast
import importlib
import inspect
import pkgutil
import re
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "docs" / "api"
PACKAGES = ("py_vision_free",)
SHIMS: set[str] = set()  # no deprecated shim modules
MAX_VALUE = 70  # longest constant value shown; longer ones end in "..."


class _Text:
    """An annotation or default shown exactly as written (no quotes)."""

    def __init__(self, text: str):
        self.text = text

    def __repr__(self) -> str:
        return self.text


def module_names() -> list[str]:
    """Every public module of the packages, packages first, in walk order."""
    names = []
    for package in PACKAGES:
        root = importlib.import_module(package)
        names.append(package)
        for info in pkgutil.walk_packages(root.__path__, package + "."):
            private = any(part.startswith("_") for part in info.name.split("."))
            if not private and info.name not in SHIMS:
                names.append(info.name)
    return names


def _default_text(value: object) -> str:
    from py_vision_free._compat import UNSET

    if value is UNSET:
        return "UNSET"  # a deprecated keyword: see py_vision_free._compat
    return re.sub(r" at 0x[0-9A-Fa-f]+", "", repr(value))


def signature(obj: object, name: str, drop_first: bool = False) -> str:
    """``name(params) -> return`` with annotations as written; ``name`` alone
    when there is no signature to show."""
    try:
        sig = inspect.signature(obj)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return name
    params = []
    for i, param in enumerate(sig.parameters.values()):
        if drop_first and i == 0:
            continue
        changes: dict = {}
        if param.annotation is not param.empty:
            ann = param.annotation
            changes["annotation"] = _Text(ann if isinstance(ann, str)
                                          else inspect.formatannotation(ann))
        if param.default is not param.empty:
            changes["default"] = _Text(_default_text(param.default))
        params.append(param.replace(**changes))
    ret = sig.return_annotation
    if ret is sig.empty:
        new = sig.replace(parameters=params, return_annotation=sig.empty)
    else:
        new = sig.replace(parameters=params, return_annotation=_Text(
            ret if isinstance(ret, str) else inspect.formatannotation(ret)))
    return name + str(new)


def own_doc(obj: object) -> str:
    """The object's own docstring, cleaned (never one inherited from a base)."""
    doc = vars(obj).get("__doc__") if inspect.isclass(obj) else getattr(obj, "__doc__", None)
    return inspect.cleandoc(doc) if isinstance(doc, str) else ""


def _block(lines: list[str], code: str, doc: str) -> None:
    lines += ["```", code, "```", ""]
    if doc:
        lines += [doc, ""]


def class_section(cls: type) -> list[str]:
    from enum import Enum

    name = cls.__name__
    lines = [f"## class {name}", ""]
    bases = [b.__name__ for b in cls.__bases__ if b is not object]
    if issubclass(cls, Enum):
        _block(lines, f"class {name}({', '.join(bases)})", own_doc(cls))
        members = ", ".join(f"`{m.name}`" for m in cls)  # type: ignore[var-annotated]
        lines += [f"Members: {members}", ""]
        return lines
    head = signature(cls, name).removesuffix(" -> None")
    if bases:
        head += f"    # bases: {', '.join(bases)}"
    _block(lines, head, own_doc(cls))
    for attr, member in vars(cls).items():
        if attr.startswith("_"):
            continue
        if isinstance(member, property):
            lines += [f"### {name}.{attr}", "", "*property*", ""]
            doc = inspect.cleandoc(member.__doc__) if member.__doc__ else ""
            if doc:
                lines += [doc, ""]
        elif isinstance(member, classmethod | staticmethod):
            fn = member.__func__
            kind = "classmethod" if isinstance(member, classmethod) else "staticmethod"
            lines += [f"### {name}.{attr}", "", f"*{kind}*", ""]
            _block(lines, signature(fn, f"{name}.{attr}", isinstance(member, classmethod)),
                   own_doc(fn))
        elif inspect.isfunction(member):
            lines += [f"### {name}.{attr}", ""]
            _block(lines, signature(member, f"{name}.{attr}", drop_first=True), own_doc(member))
    return lines


def constants(module: ModuleType) -> list[str]:
    """Upper-case names assigned at the top of the module, with their source text."""
    try:
        source = inspect.getsource(module)
    except (OSError, TypeError):
        return []
    found = []
    for node in ast.parse(source).body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target]
        value = getattr(node, "value", None)
        for target in targets:
            if target.id.isupper() and not target.id.startswith("_") and value is not None:
                text = " ".join((ast.get_source_segment(source, value) or "").split())
                if len(text) > MAX_VALUE:
                    text = text[:MAX_VALUE - 3] + "..."
                found.append(f"- `{target.id} = {text}`")
    return ["## Constants", "", *found, ""] if found else []


def module_page(name: str) -> str:
    module = importlib.import_module(name)
    path = Path(module.__file__ or "").resolve().relative_to(ROOT).as_posix()
    lines = [f"# {name}", "", f"Source: `{path}`", ""]
    doc = own_doc(module)
    if doc:
        lines += [doc, ""]
    classes, functions = [], []
    for attr, obj in vars(module).items():
        if attr.startswith("_") or getattr(obj, "__module__", None) != name:
            continue
        if inspect.isclass(obj):
            classes.append(obj)
        elif inspect.isfunction(obj):
            functions.append(obj)
    for cls in classes:
        lines += class_section(cls)
    for fn in functions:
        lines += [f"## {fn.__name__}", ""]
        _block(lines, signature(fn, fn.__name__), own_doc(fn))
    lines += constants(module)
    lines += ["---", "", "Generated by `tools/make_api_docs.py` from the docstrings; do not edit.", ""]
    return "\n".join(lines)


def index_page(names: list[str]) -> str:
    lines = ["# API reference", "",
             "One page per module, generated from the docstrings by `tools/make_api_docs.py`.",
             "Start with `py_vision_free` (the main names), `py_vision_free.app` (the program and the",
             "event loop), `py_vision_free.views` and `py_vision_free.widgets`. Coordinates: "
             "`docs/COORDINATES.md`; keys: `docs/KEYS.md`.", ""]
    for name in names:
        doc = own_doc(importlib.import_module(name))
        first = doc.split("\n\n")[0].replace("\n", " ") if doc else ""
        lines.append(f"- [{name}]({name}.md) {first}".rstrip())
    lines += ["", "---", "", "Generated; do not edit.", ""]
    return "\n".join(lines)


def build() -> dict[str, str]:
    """Every page as {file name: text}."""
    names = module_names()
    pages = {f"{name}.md": module_page(name) for name in names}
    pages["README.md"] = index_page(names)
    return pages


def main(argv: list[str]) -> int:
    pages = build()
    if "--check" in argv:
        stale = [name for name, text in pages.items()
                 if not (OUT / name).is_file()
                 or (OUT / name).read_text(encoding="utf-8") != text]
        extra = sorted(p.name for p in OUT.glob("*.md") if p.name not in pages)
        for name in stale:
            print(f"stale or missing: docs/api/{name}")
        for name in extra:
            print(f"not generated any more: docs/api/{name}")
        if stale or extra:
            print("run: python tools/make_api_docs.py")
            return 1
        print(f"docs/api: {len(pages)} pages up to date")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.md"):
        if old.name not in pages:
            old.unlink()
    for name, text in pages.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"docs/api: wrote {len(pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
