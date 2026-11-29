# The C++ Turbo Vision (reference)

`tvision/` is a git submodule pointing to [magiblot/tvision](https://github.com/magiblot/tvision),
the modern cross-platform Turbo Vision, pinned to commit
`af3a4295a88502aef39fc7e2b238c7d078d34688` (2026-11-14). No C++ file is copied into this
repository and none of it is part of the Python package. Its terms are in
`tvision/COPYRIGHT`; see also [../NOTICE.md](../NOTICE.md).

A fresh clone fetches it with `git submodule update --init`. `python cpp/build/build.py`
builds the C++ demos to compare with the Python examples (`COMPARE.md`).

## Our patch

`patches/0001-ansiwrit-keep-buffer-valid-on-realloc-failure.patch` changes
`AnsiScreenWriter::Buffer::reserve()` in `source/platform/ansiwrit.cpp`: the buffer
capacity is raised only after `realloc` succeeds, the old block stays valid until then,
and a size that would overflow is refused. Why: static analysis (cppcheck
`memleakOnRealloc`) flags the old order; today `abort()` follows a failed `realloc`, so this
is hardening, not a crash fix. The build applies it to a copy; the submodule is never
changed (`--no-patches` builds upstream exactly). Details in the `.md` next to the patch.
