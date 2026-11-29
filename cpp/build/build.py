#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""Build the C++ Turbo Vision demos from the cpp/tvision submodule (standard library only).

    python cpp/build/build.py               # zig as the compiler, cmake + ninja from a venv
    python cpp/build/build.py --native      # the system's cmake and C++ compiler instead
    python cpp/build/build.py --no-patches  # build upstream exactly as it is
    python cpp/build/build.py --source DIR  # another tvision checkout instead of cpp/tvision

Steps: copy ``cpp/tvision`` to ``cpp/_work/src`` (the submodule stays untouched),
apply every ``cpp/patches/*.patch`` to the copy with ``git apply``, configure with
cmake (examples on, Release, static), build with ninja. Programs land in
``cpp/_work/build/``. Without ``--native`` a virtual environment
``cpp/_work/venv`` gets the pinned ``cmake``, ``ninja`` and ``ziglang`` packages from
PyPI, and small wrapper scripts make ``zig cc`` / ``zig c++`` the compilers. Nothing
outside ``cpp/_work`` is written; deleting that folder removes everything.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

CPP = Path(__file__).resolve().parent.parent
SUBMODULE = CPP / "tvision"
WORK = CPP / "_work"
PINS = ("cmake==4.4.5", "ninja==1.13.2", "ziglang==0.17.1")
WINDOWS = os.name == "nt"


def run(cmd: list[str], **kwargs) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kwargs)


def tools_venv() -> Path:
    """The build venv's scripts folder, created and filled on first use."""
    env = WORK / "venv"
    scripts = env / ("Scripts" if WINDOWS else "bin")
    python = scripts / ("python.exe" if WINDOWS else "python")
    if not python.exists():
        venv.create(env, with_pip=True)
        run([str(python), "-m", "pip", "install", "--disable-pip-version-check", *PINS])
    return scripts


def zig_wrappers(scripts: Path) -> dict[str, Path]:
    """Wrapper scripts that run ``python -m ziglang <tool>`` for cmake."""
    python = scripts / ("python.exe" if WINDOWS else "python")
    target = ["-target", "x86_64-windows-gnu"] if WINDOWS else []
    out: dict[str, Path] = {}
    for name, args in (("cc", ["cc", *target]), ("c++", ["c++", *target]),
                       ("ar", ["ar"]), ("ranlib", ["ranlib"])):
        stem = "zig" + name.replace("+", "x")
        if WINDOWS:
            path = WORK / f"{stem}.cmd"
            path.write_text(f'@echo off\r\n"{python}" -m ziglang {" ".join(args)} %*\r\n',
                            encoding="ascii")
        else:
            path = WORK / stem
            path.write_text(f'#!/bin/sh\nexec "{python}" -m ziglang {" ".join(args)} "$@"\n',
                            encoding="ascii")
            path.chmod(0o755)
        out[name] = path
    return out


def prepare_source(patches: bool, source: Path = SUBMODULE) -> Path:
    if not (source / "CMakeLists.txt").is_file():
        raise SystemExit(f"{source} has no CMakeLists.txt: add the submodule first "
                         "(see cpp/README.md)")
    src = WORK / "src"
    if src.exists():
        shutil.rmtree(src)
    shutil.copytree(source, src, ignore=shutil.ignore_patterns(".git"))
    if patches:
        for patch in sorted((CPP / "patches").glob("*.patch")):
            run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=src)
    return src


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--native", action="store_true", help="use the system cmake and compiler")
    parser.add_argument("--no-patches", action="store_true", help="do not apply cpp/patches")
    parser.add_argument("--source", type=Path, default=SUBMODULE,
                        help="another tvision checkout instead of cpp/tvision")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    WORK.mkdir(exist_ok=True)
    src = prepare_source(patches=not args.no_patches, source=args.source)
    build = WORK / "build"
    configure = ["-S", str(src), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release",
                 "-DTV_BUILD_EXAMPLES=ON"]
    if args.native:
        cmake = shutil.which("cmake") or "cmake"
    else:
        scripts = tools_venv()
        cmake = str(scripts / ("cmake.exe" if WINDOWS else "cmake"))
        os.environ["PATH"] = str(scripts) + os.pathsep + os.environ.get("PATH", "")
        z = zig_wrappers(scripts)
        configure += ["-G", "Ninja",
                      f"-DCMAKE_C_COMPILER={z['cc'].as_posix()}",
                      f"-DCMAKE_CXX_COMPILER={z['c++'].as_posix()}",
                      f"-DCMAKE_AR={z['ar'].as_posix()}",
                      f"-DCMAKE_RANLIB={z['ranlib'].as_posix()}"]
        if WINDOWS:
            configure.append("-DCMAKE_EXE_LINKER_FLAGS=-static")
    run([cmake, *configure])
    run([cmake, "--build", str(build), "-j", str(args.jobs)])
    print(f"done: programs are in {build}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
