# 0001: ansiwrit.cpp keeps its buffer valid when realloc fails

File: `source/platform/ansiwrit.cpp`, `AnsiScreenWriter::Buffer::reserve()`.

What it changes: the capacity is raised only after `realloc` succeeds, the old block
stays reachable until then, and a size that would wrap around is refused.

Why: cppcheck reports `memleakOnRealloc` there. In practice the old code calls `abort()`
right after a failed `realloc`, so nothing dereferences a null pointer; the patch is
hardening and a static-analysis cleanup, **not a crash fix**. If `abort()` were ever
replaced by an error handler, the old order would leave `head`, `capacity` and `tail`
inconsistent.

Checked: a stress program with a canary behind every block wrote 2,000,000 worst-case
cells (94 MB buffered) without touching the canary; UBSan clean; `realloc` forced to fail
reaches `abort()` with no null write, before and after the patch. Upstream had the same
code when checked (2026-11-26); this patch may be offered to magiblot/tvision.

The patch is applied to a copy of the submodule by `cpp/build/build.py`; the submodule
itself is never changed. `--no-patches` builds upstream exactly.
