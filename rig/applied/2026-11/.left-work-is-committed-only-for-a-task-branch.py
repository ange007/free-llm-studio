#!/usr/bin/env python3
r"""The salvage commit is made only for a room that has a task branch of its own.

Measured 2026-09-23 18:22 on LXC 109, the first pass after .a-finished-room-commits-what-it-left.py:
the overseer walked `ab5fe151` and `b0999862` - another agent's pilot rooms (`tags.source = pilot`,
branch `openhands/<id>`, no `task/...` branch) whose goal records the bridge had rebuilt from tags on its
own - through the ending ("план закритий (-)").  Nothing was committed, only because those records carry
no `projects`.  But `commit_left_work()` ran before any branch test, and with the new `task_root()`
fallback a record with `projects` and no `branch` would resolve to the pilot's own tree, and
`git_commit_task()` checks the tree's branch only when the record names one - i.e. it would have
committed somebody else's measurement.  A salvage commit belongs on a room's task branch; no branch in
the record, no commit.

goal-watch.py only (it is loaded fresh on every pass - no restart).  Idempotent, exact anchor, exits
non-zero on a miss, ast-parsed, temp + os.replace, mode kept, `.bak-<slug>`.

Usage:  python3 rig/.left-work-is-committed-only-for-a-task-branch.py [goal-watch.py]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "left-work-is-committed-only-for-a-task-branch"
PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else (
    pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram" / "goal-watch.py")

OLD = '''    projects = b.row_projects(row)
    dirty = b.tree_dirty(cid, projects)
    if not dirty or not any(dirty.values()):
        return []
'''
NEW = '''    # left-work-is-committed-only-for-a-task-branch: no task branch in the record (a pilot, a bare
    # record rebuilt from one tag) - not a room whose work this rig may commit.
    if not str(row.get("branch") or "").startswith("task/"):
        return []
    projects = b.row_projects(row)
    dirty = b.tree_dirty(cid, projects)
    if not dirty or not any(dirty.values()):
        return []
'''

text = PATH.read_text(encoding="utf-8")
if SLUG in text:
    print("goal-watch.py: already patched - nothing changed")
else:
    if text.count(OLD) != 1:
        print("goal-watch.py: anchor found %d times (want 1)" % text.count(OLD))
        sys.exit(2)
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    mode = os.stat(PATH).st_mode & 0o7777
    bak = PATH.with_name(PATH.name + ".bak-" + SLUG)
    if not bak.exists():
        shutil.copy2(PATH, bak)
    fd, tmp = tempfile.mkstemp(dir=str(PATH.parent), prefix="." + PATH.name + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    print("goal-watch.py: patched, backup %s" % bak.name)
final = PATH.read_text(encoding="utf-8")
ast.parse(final)
if 'startswith("task/")' not in final:
    print("post-install check failed")
    sys.exit(3)
print("ok")
