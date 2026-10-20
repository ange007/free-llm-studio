# -*- coding: utf-8 -*-
"""Superseded by `install.py` in this directory. This file only says so and stops.

It used to splice `dash-page.html` into `PAGE_DASH`, and it knew about that one constant. The panel is
four pages now (`PAGE`, `PAGE_DASH`, `PAGE_PROVIDERS`, `PAGE_SETTINGS`), four static files and a handful
of edits to the server itself, and `install.py` does all of it in one pass with a check that the result
parses. Two splicers meant one of them was always the stale truth - which is the same failure this file
was written to prevent when the page lived in two places.

    python3 install.py        # from this directory
"""
import sys

sys.exit(__doc__.strip() + "\n")
