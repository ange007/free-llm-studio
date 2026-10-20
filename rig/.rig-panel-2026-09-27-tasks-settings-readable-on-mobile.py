#!/usr/bin/env python3
"""/tasks group-header settings are unreadable at 390px, and the top nav wraps onto 3 rows.

Measurement (owner report, 2026-09-27, live screenshot at 390x844, review-server md5 71f2b976...): the
group header's <summary> put the project name, the whole status summary, the automation select and a
bare "1 v" select in one flex row - squeezing the summary to a 1-3-word-per-line column. The
"паралельно безпечний" checkbox floated alone, centred, label pushed right. The parallel-rooms select
carried no label at all. `.topbar` (panel.css, shared by every page) wrapped onto 3 rows instead of 1.

Fix, in three files:
  - review-server (PAGE_TASKS): the group header is 3 rows now - name+count / a full-width status
    summary (`.grp-line2`) / a settings strip (`.grp-settings`) with labelled, tooltipped controls
    ("автоматизація:", "кімнат паралельно:", "☐ безпечно паралельно"), collapsed by default behind a
    "⚙ налаштування" toggle and remembered per project (`grpSettings:tasks:<project>`, the same idea
    as `groupOpen()`). The parallel-rooms select is `disabled` while "безпечно паралельно" is unticked,
    kept in sync live when the checkbox changes.
  - panel.css: `.topbar` scrolls sideways at <=640px instead of wrapping to a 2nd/3rd row.
  - panel.js: `drawTopbar()` scrolls the active tab into view after every redraw.

This installs the three files whole rather than as anchored edits - the diff touches nearly every part
of the group header's markup, its CSS and its JS handlers, which made a line-anchored patch more
fragile than the file it would have produced. Idempotent: a marker string in the target skips a repeat
install; a pre-image backup is kept once. Run on devtools (109) as root:

    python3 this.py /path/to/staged/review-server /path/to/staged/panel.css /path/to/staged/panel.js
"""
import ast
import hashlib
import os
import subprocess
import sys
import tempfile

MARK = "rig-panel-2026-09-27-tasks-settings-readable-on-mobile"

TARGETS = {
    "review-server": ("/usr/local/bin/review-server", "py"),
    "panel.css": ("/usr/local/share/review-panel/panel.css", "css"),
    "panel.js": ("/usr/local/share/review-panel/panel.js", "js"),
}


def install_one(src_path, dst_path, kind):
    new_text = open(src_path, encoding="utf-8").read()
    if MARK not in new_text:
        sys.exit("%s: marker %r not found in the staged copy - wrong file?" % (src_path, MARK))
    old_text = open(dst_path, encoding="utf-8").read() if os.path.exists(dst_path) else ""
    if MARK in old_text:
        print("%s: already installed, nothing to do (md5 %s)" % (
            dst_path, hashlib.md5(old_text.encode()).hexdigest()[:8]))
        return
    if kind == "py":
        ast.parse(new_text)
    bak = dst_path + ".bak-" + MARK
    if not os.path.exists(bak) and old_text:
        with open(bak, "w", encoding="utf-8") as out:
            out.write(old_text)
    mode = os.stat(dst_path).st_mode & 0o777 if os.path.exists(dst_path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dst_path), prefix="." + os.path.basename(dst_path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(new_text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, dst_path)
    check = open(dst_path, encoding="utf-8").read()
    if MARK not in check:
        sys.exit("%s: post-install assertion failed (marker missing after write)" % dst_path)
    print("%s: installed, md5 %s" % (dst_path, hashlib.md5(check.encode()).hexdigest()[:8]))


def main():
    args = sys.argv[1:]
    if len(args) != 3:
        sys.exit("usage: %s <staged review-server> <staged panel.css> <staged panel.js>" % sys.argv[0])
    by_name = {os.path.basename(p): p for p in args}
    for name, (dst, kind) in TARGETS.items():
        if name not in by_name:
            sys.exit("missing staged file for %s" % name)
        install_one(by_name[name], dst, kind)


if __name__ == "__main__":
    main()
