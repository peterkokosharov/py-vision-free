# Notice

py-vision-free
Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
Licensed under the MIT License (see LICENSE).

py-vision-free is an independent Python implementation of a text-mode UI toolkit
in the style of Turbo Vision. Its Python code was written from the documented and
observed behaviour of Turbo Vision; it is not a translation of the C++ source code.
It is not affiliated with or endorsed by Borland, Embarcadero or magiblot.

## Thanks

- Borland International, whose Turbo Vision (1990-1994) defined this way of building
  text-mode programs, and who made its source code public.
- magiblot and the contributors of magiblot/tvision
  (https://github.com/magiblot/tvision), the modern cross-platform Turbo Vision that
  served as the behaviour reference for this package.

## The C++ code in cpp/tvision

cpp/tvision is a git submodule that points to magiblot/tvision, pinned to commit
af3a4295a88502aef39fc7e2b238c7d078d34688 (2026-11-14; see cpp/README.md). It is not part of
the Python package and is not included in the files published on PyPI. Its terms are
in cpp/tvision/COPYRIGHT and are summarised here:

- The original Turbo Vision source code was made public by Borland International
  with a disclaimer of warranty and liability only; no licence grant accompanies it.
- Modifications by magiblot and other contributors, and code written from scratch:
  MIT License, Copyright 2019-2025 magiblot <magiblot@hotmail.com>.
- Included third-party components: fast utoa() (Copyright (C) 2014 Milo Yip, MIT);
  wcwidth() (Markus Kuhn, 2007); Flexible and Economical UTF-8 Decoder
  (Copyright (c) 2008-2010 Bjoern Hoehrmann, MIT).

The build scripts and patches in cpp/build and cpp/patches are part of this project
and are MIT licensed like the rest of it.
