# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""System information for an About box and a System info dialog (standard library only).

``sysinfo()`` returns a plain dict: the operating system, user, current folder, CPU name,
physical cores, threads, total and free memory, the ``PATH`` entries and every other
environment variable, sorted. Values of variables whose name looks secret (it contains
KEY, TOKEN, SECRET, PASSWORD, PASS, CREDENTIAL or AUTH) are replaced by ``***``.

Sources per system, all read-only and best effort (an unknown value is ``None``):

  Windows  GlobalMemoryStatusEx, GetLogicalProcessorInformation (ctypes), the registry
           (CPU name)
  Linux    /proc/meminfo, /proc/cpuinfo, /etc/os-release
  macOS    sysctl hw.memsize, hw.physicalcpu, machdep.cpu.brand_string; vm_stat
  BSD      sysctl hw.physmem, hw.usermem, hw.model, kern.smp.cores

Every source is injectable (``system``, ``environ``, ``read_text``, ``run`` and the three
Windows readers), so the module is tested on any machine. No py_vision_free import: it
is meant to move into a shared library unchanged.
"""

from __future__ import annotations

import os
import platform as _platform
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

SENSITIVE_PARTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS", "CREDENTIAL", "AUTH")
MASK = "***"
BSD_SYSTEMS = ("FreeBSD", "OpenBSD", "NetBSD", "DragonFly")


# -- small sources ----------------------------------------------------------------


def read_text(path: str) -> str:
    """The text of ``path``, or "" when it cannot be read."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def run(argv: list[str]) -> str:
    """The standard output of ``argv`` (5 s at most), or "" when it fails."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=5,
                              check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _int(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.isdigit() else None


def _sysctl(run_fn: Callable[[list[str]], str], name: str) -> str:
    return run_fn(["sysctl", "-n", name]).strip()


# -- environment ------------------------------------------------------------------


def is_sensitive(name: str) -> bool:
    """True when the variable name looks like it holds a secret."""
    upper = name.upper()
    return any(part in upper for part in SENSITIVE_PARTS)


def path_entries(environ: Mapping[str, str]) -> list[str]:
    """``PATH`` split into its entries (empty ones dropped), in order."""
    value = next((v for k, v in environ.items() if k.upper() == "PATH"), "")
    return [entry for entry in value.split(os.pathsep) if entry]


def environment(environ: Mapping[str, str]) -> list[tuple[str, str]]:
    """Every variable except ``PATH``, sorted by name, secrets masked."""
    rows = [(k, MASK if is_sensitive(k) else v) for k, v in environ.items()
            if k.upper() != "PATH"]
    return sorted(rows, key=lambda kv: kv[0].upper())


# -- operating system and user ----------------------------------------------------


def os_label(system: str, read_text_fn: Callable[[str], str] = read_text) -> str:
    """A short name of the operating system and its version."""
    if system == "Windows":
        return f"Windows {_platform.release()} ({_platform.version()})"
    if system == "Darwin":
        return f"macOS {_platform.mac_ver()[0] or _platform.release()}"
    if system == "Linux":
        match = re.search(r'^PRETTY_NAME="?([^"\n]*)"?', read_text_fn("/etc/os-release"), re.M)
        name = match.group(1) if match else "Linux"
        return f"{name} (kernel {_platform.release()})"
    return f"{system} {_platform.release()}".strip()


def user_name(environ: Mapping[str, str]) -> str:
    """The login name, from the environment first (no lookup in user databases)."""
    for key in ("USERNAME", "USER", "LOGNAME"):
        if environ.get(key):
            return environ[key]
    try:
        import getpass

        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return "?"


# -- memory -----------------------------------------------------------------------


def _linux_memory(read_text_fn) -> tuple[int | None, int | None]:
    text = read_text_fn("/proc/meminfo")

    def kib(field: str) -> int | None:
        m = re.search(rf"^{field}:\s+(\d+)\s*kB", text, re.M)
        return int(m.group(1)) * 1024 if m else None

    return kib("MemTotal"), kib("MemAvailable") or kib("MemFree")


def _mac_memory(run_fn) -> tuple[int | None, int | None]:
    total = _int(_sysctl(run_fn, "hw.memsize"))
    vm = run_fn(["vm_stat"])
    page = re.search(r"page size of (\d+) bytes", vm)
    pages = [re.search(rf"^{name}:\s+(\d+)", vm, re.M)
             for name in ("Pages free", "Pages inactive", "Pages speculative")]
    if not page or not any(pages):
        return total, None
    return total, int(page.group(1)) * sum(int(m.group(1)) for m in pages if m)


def _bsd_memory(run_fn) -> tuple[int | None, int | None]:
    return _int(_sysctl(run_fn, "hw.physmem")), _int(_sysctl(run_fn, "hw.usermem"))


def windows_memory() -> tuple[int | None, int | None]:
    """Total and available physical memory from GlobalMemoryStatusEx."""
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        return None, None
    return int(status.ullTotalPhys), int(status.ullAvailPhys)


# -- CPU --------------------------------------------------------------------------


def windows_cpu_name() -> str | None:
    """The processor name from the registry."""
    try:
        import winreg  # type: ignore[import-not-found,unused-ignore]

        key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:  # type: ignore[attr-defined,unused-ignore]
            return str(winreg.QueryValueEx(handle, "ProcessorNameString")[0]).strip()  # type: ignore[attr-defined,unused-ignore]
    except (OSError, ImportError):
        return None


def windows_cores() -> int | None:
    """Physical cores from GetLogicalProcessorInformation (RelationProcessorCore = 0)."""
    import ctypes

    class INFO(ctypes.Structure):
        _fields_ = [("mask", ctypes.c_size_t), ("relationship", ctypes.c_int),
                    ("rest", ctypes.c_ubyte * 16)]

    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    size = ctypes.c_ulong(0)
    kernel32.GetLogicalProcessorInformation(None, ctypes.byref(size))
    count = size.value // ctypes.sizeof(INFO)
    if count == 0:
        return None
    buf = (INFO * count)()
    if not kernel32.GetLogicalProcessorInformation(buf, ctypes.byref(size)):
        return None
    return sum(1 for item in buf if item.relationship == 0) or None


def _linux_cpu(read_text_fn) -> tuple[str | None, int | None]:
    text = read_text_fn("/proc/cpuinfo")
    name = re.search(r"^(?:model name|Hardware|Processor)\s*:\s*(.+)$", text, re.M)
    cores = set()
    for block in text.split("\n\n"):
        phys = re.search(r"^physical id\s*:\s*(\d+)", block, re.M)
        core = re.search(r"^core id\s*:\s*(\d+)", block, re.M)
        if phys and core:
            cores.add((phys.group(1), core.group(1)))
    return (name.group(1).strip() if name else None), (len(cores) or None)


def _mac_cpu(run_fn) -> tuple[str | None, int | None]:
    return (_sysctl(run_fn, "machdep.cpu.brand_string") or None,
            _int(_sysctl(run_fn, "hw.physicalcpu")))


def _bsd_cpu(run_fn) -> tuple[str | None, int | None]:
    return _sysctl(run_fn, "hw.model") or None, _int(_sysctl(run_fn, "kern.smp.cores"))


# -- all together -----------------------------------------------------------------


def _hardware(system: str, read_text_fn, run_fn, win) -> tuple:
    """(cpu name, physical cores, memory total, memory free) for ``system``."""
    if system == "Windows":
        return (win["cpu_name"](), win["cores"](), *win["memory"]())
    if system == "Linux":
        return (*_linux_cpu(read_text_fn), *_linux_memory(read_text_fn))
    if system == "Darwin":
        return (*_mac_cpu(run_fn), *_mac_memory(run_fn))
    if system in BSD_SYSTEMS:
        return (*_bsd_cpu(run_fn), *_bsd_memory(run_fn))
    return None, None, None, None


def sysinfo(*, system: str | None = None, environ: Mapping[str, str] | None = None,
            read_text_fn: Callable[[str], str] = read_text,
            run_fn: Callable[[list[str]], str] = run,
            windows: Mapping[str, Callable] | None = None,
            cwd: str | None = None, threads: int | None = None) -> dict:
    """Everything this module knows, as a plain dict (see the module docs)."""
    system = system or _platform.system()
    environ = os.environ if environ is None else environ
    win = {"cpu_name": windows_cpu_name, "cores": windows_cores, "memory": windows_memory,
           **(windows or {})}
    cpu, cores, total, free = _hardware(system, read_text_fn, run_fn, win)
    return {
        "os": os_label(system, read_text_fn),
        "user": user_name(environ),
        "cwd": cwd if cwd is not None else os.getcwd(),
        "cpu": cpu or _platform.processor() or None,
        "cores": cores,
        "threads": threads if threads is not None else os.cpu_count(),
        "memory_total": total,
        "memory_free": free,
        "path": path_entries(environ),
        "environment": environment(environ),
    }


# -- text for a dialog ------------------------------------------------------------


def format_bytes(n: int | None) -> str:
    """``n`` bytes as GiB or MiB with one decimal; "?" when unknown."""
    if n is None:
        return "?"
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f} GiB"
    return f"{n / (1 << 20):.1f} MiB"


def about_line(info: Mapping) -> str:
    """``User: <name>  ·  OS: <os>`` for an About box."""
    return f"User: {info['user']}  ·  OS: {info['os']}"


def summary_lines(info: Mapping) -> list[str]:
    """The dict as display lines: the facts, then PATH, then the other variables."""
    unknown = "?"
    lines = [
        f"OS:       {info['os']}",
        f"CPU:      {info['cpu'] or unknown}",
        f"Cores:    {info['cores'] or unknown} physical, {info['threads'] or unknown} threads",
        f"Memory:   {format_bytes(info['memory_total'])} total, "
        f"{format_bytes(info['memory_free'])} free",
        f"User:     {info['user']}",
        f"Folder:   {info['cwd']}",
        "",
        f"PATH ({len(info['path'])} entries):",
    ]
    lines += [f"  {entry}" for entry in info["path"]]
    lines += ["", f"Environment ({len(info['environment'])} variables):"]
    lines += [f"  {name}={value}" for name, value in info["environment"]]
    return lines


if __name__ == "__main__":  # pragma: no cover - a quick look from the command line
    sys.stdout.write("\n".join(summary_lines(sysinfo())) + "\n")
