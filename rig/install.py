# -*- coding: utf-8 -*-
"""Retired (rig-core-2026-09-29 step 30). This file only says so and stops.

It used to splice four `*-page.html` sources into PAGE/PAGE_DASH/PAGE_PROVIDERS/PAGE_SETTINGS
string constants inside `/usr/local/bin/review-server` at release time. The panel has seven pages
now, and none of them live in a Python string any more: `devtools-stacks/review-panel/pages/*.html`
are the pages, read straight off disk by `page(name)` in `review-server` (cached until each file's
own mtime moves), served from `PANEL_PAGES` (default `/usr/local/share/review-panel/pages`). A
page-only change is now a file install with no Python edit and no service restart - the opposite of
what running this script again would do: it would read the four stale `*-page.html` files sitting
next to it back into `review-server` as literal strings, undoing the move.

The companion edits this script used to also apply (`messenger.py`, `panelauth.py`,
`routehealth.py`, the providers-row/settings/rooms-worktree patches) are all permanent parts of
`review-server` now; nothing here still needs applying.
"""
import sys

sys.exit(__doc__.strip() + "\n")
