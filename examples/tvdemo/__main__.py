# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5
"""Entry point: ``python examples/tvdemo`` or ``python -m tvdemo`` (from examples/)."""

import os
import sys

# Running the directory puts examples/tvdemo itself on the path; add examples/
# so that ``import tvdemo`` finds the package.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from tvdemo import main  # noqa: E402

raise SystemExit(main())
