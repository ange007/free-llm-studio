#!/usr/bin/env python3
"""Two things the rendered page measured wrong, and one setting added to prove the mechanism.

Measured on the settings page right after `.settings-one-schema.py` went in (2026-09-10, LXC 109):

  * every appearance field printed "поки ніхто це не читає — лежить на цьому хості, аж поки читач
    з'явиться" ("nothing reads this yet"). That was true when the fallback was written and is false
    now: `panel.js` reads all four through `setting()` and `PANEL_DEFAULTS`, which is the whole of
    what the appearance half of rig-panel-07 was for. A page that denies its own wiring is worse
    than one that says nothing.

  * the acceptance line asks for "a setting added to the schema appears in the page with no other
    code change - proven by adding one". This adds one: `filter`, the chip the review page opens on.
    Nothing outside SETTINGS_SCHEMA is touched for it to appear - `panel_defaults()` already returns
    every appearance-section key, `page_body()` already writes them into all four pages, and the
    page's one renderer already knows `kind: choice`. Wiring it to *act* is a separate patch, on
    purpose, so the two claims are not proved by the same edit.

Idempotent, asserts on what it found, `ast.parse` before installing, `.bak-<slug>` beside the file.
"""
import ast
import io
import os
import shutil
import sys

TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
SLUG = "settings-schema-adds-one"

FILTER_ENTRY = '''    {"section": "appearance", "key": "filter", "kind": "choice", "where": "host",
     "uk": "Стартовий фільтр рев'ю", "en": "Review page opens on", "default": "working",
     "hint_uk": "яку кнопку відкриває сторінка рев'ю в новому браузері",
     "hint_en": "which chip the review page opens on in a browser that has not chosen one",
     "choices": [{"value": "working", "uk": "у роботі", "en": "working"},
                 {"value": "live", "uk": "живе", "en": "live"},
                 {"value": "merged", "uk": "злито", "en": "merged"},
                 {"value": "gone", "uk": "гілки немає", "en": "branch gone"},
                 {"value": "all", "uk": "усі", "en": "all"}]},
]
'''

APPEARANCE_READS = '''        "reads": {
            # What actually reads each value, per field, because who reads it decides whether
            # setting it does anything. The four appearance keys had "nothing reads this yet" under
            # them, which stopped being true the moment panel.js started falling back to them.
            "theme": "panel.js applyAppearance() on all four pages - this is the default a browser "
                     "with nothing stored starts from",
            "density": "panel.js applyAppearance() on all four pages - the default for a fresh "
                       "browser",
            "lang": "panel.js, as the language a browser starts in until it uses the EN/UK switch",
            "refresh": "panel.js refreshSeconds(), which drives the dashboard's refresh timer",
            "filter": "the review page, as the chip it opens on when this browser has not picked one",
            "platform": reads.get("platform", ""),
            "token": reads.get("token", ""),
            "chat": reads.get("chat", ""),
            "notify_models": "model-watch-notify reads notify_models before it sends",
            "notify_holds": "canvas-lane-follow reads notify_holds before it sends",
            "notify_rooms": "room-outcome-audit reads notify_rooms before it sends",
        },
'''


def cut(lines, first, last, expect_first, expect_last, replacement):
    got_first, got_last = lines[first - 1].rstrip("\n"), lines[last - 1].rstrip("\n")
    assert got_first.strip() == expect_first.strip(), \
        "line %d is %r, not %r" % (first, got_first, expect_first)
    assert got_last.strip() == expect_last.strip(), \
        "line %d is %r, not %r" % (last, got_last, expect_last)
    lines[first - 1:last] = [replacement] if isinstance(replacement, str) else replacement


def main():
    body = io.open(TARGET, encoding="utf-8").read()
    if '"key": "filter"' in body:
        print("already patched: the `filter` schema entry is in place")
        return 0
    assert "def settings_answer(" in body, "run .settings-one-schema.py first"
    lines = body.splitlines(True)
    assert len(lines) == 5924, \
        "expected the 5924-line review-server this was written against, got %d" % len(lines)

    # Bottom up.
    cut(lines, 2189, 2196, '"reads": {',
        '},', APPEARANCE_READS)

    # One schema entry, and nothing else, is what makes a setting appear in the page.
    cut(lines, 2093, 2093, ']', ']', FILTER_ENTRY)

    out = "".join(lines)
    ast.parse(out)

    backup = TARGET + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)
    temporary = TARGET + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(TARGET, temporary)
    os.replace(temporary, TARGET)
    print("patched %s: %d lines, backup at %s" % (TARGET, out.count("\n"), backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
