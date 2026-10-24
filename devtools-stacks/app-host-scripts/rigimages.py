#!/usr/bin/env python3
"""rigimages - a one-release shim: the image table became toolchain packs (rigpacks.py, beside this file; design 2026-10-25, step s1).

Every caller in the repository asks rigpacks now. This file stays one release so that a script installed before the ship that still says
`rigimages.py ensure node` keeps getting the same answer while the ship is half-way; it is removed with the table's last lines (design s10).
The verbs are rigpacks's: base, tag, ref, ensure [--stable], keep (and resolve, lint).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rigpacks import aliases, base, ensure, has_image, keep, main, ref, tag  # noqa: E402,F401

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
