#!/usr/bin/env python3
"""Wire the `filter` setting the schema just gained, so it acts and not only appears.

Deliberately separate from `.settings-schema-adds-one.py`. That patch added one SETTINGS_SCHEMA
entry and nothing else, and the field appeared in the page fully rendered - label, `host` badge, five
choices, hint and reader line - which is the acceptance line "a setting added to the schema appears
in the page with no other code change", proven by adding one. This is the other half of the task
file's own sentence: "one schema entry plus, where relevant, one line in the applier that knows how
to write it". Here the applier is the review page, and the line is one.

Before: `let filter = localStorage.getItem("reviewFilter") || "working";` - the default a fresh
browser got was a literal in the page, which is the same shape of bug `panel.js` had for the theme.
After: the operator's stored choice, then the host's default (already in every page's
`panel-defaults` meta, because `panel_defaults()` returns every appearance-section key), then the
literal.
"""
import ast
import io
import os
import shutil
import sys

TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
SLUG = "review-filter-from-settings"

NEW = '''// Three terms, same order as everywhere else on this panel: this browser's own choice, then the
// host's default out of the `panel-defaults` meta, then the literal. `working` and not `live`:
// measured 2026-09-09, all seven rooms on this rig had `ahead == 0` because the agents commit
// nothing, so `live` was empty and the page opened on "nothing live - all merged, or the branches
// are gone" while seven worktrees held uncommitted work.
let filter = localStorage.getItem("reviewFilter") || PANEL_DEFAULTS.filter || "working";
'''


def main():
    body = io.open(TARGET, encoding="utf-8").read()
    if "PANEL_DEFAULTS.filter" in body:
        print("already patched: the review page reads PANEL_DEFAULTS.filter")
        return 0
    lines = body.splitlines(True)
    assert len(lines) == 5943, \
        "expected the 5943-line review-server this was written against, got %d" % len(lines)
    # The three comment lines above it go too: they said `working, not live`, which the new comment
    # keeps, and nothing else.
    assert lines[769].strip().startswith("// `working`, not `live`"), \
        "line 770 is %r, not the comment this replaces" % lines[769].strip()
    assert lines[772].rstrip("\n") == 'let filter = localStorage.getItem("reviewFilter") || "working";', \
        "line 773 is %r" % lines[772].rstrip("\n")
    lines[769:773] = [NEW]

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
