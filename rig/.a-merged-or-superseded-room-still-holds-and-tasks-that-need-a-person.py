#!/usr/bin/env python3
"""review-server: the panel-side half of two fixes.

rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it: `dispatch_room_
holds()`/`dispatch_project_guard()` never looked at a room's `merged` tag or at which attempt of a
task is recommended - pie-js-19's room 0b043ca4 (`merged: true`) and pie-js-15's room 0c6429f5 (the
legacy, broken-tree attempt superseded by 902c23b8) both still refused a re-dispatch with "room X is
already on it". `close_task_on_verdict()` also now closes a task file the moment the bridge records
its branch as merged, whatever the gate itself said (pie-js-19: merged=true, mergeok=false - the
owner overruled a shut gate by hand - and the file stayed open regardless).

rig-panel-2026-09-27-tasks-that-need-a-person: a task room-outcome-audit excluded ("told"/"retried"/
"replaced", left the file untouched) or whose checklist is fully ticked was held out of the dispatch
pool forever and shown nowhere a person would see it needed one. `task_audit_hold()` (new),
`dash_tasks()`, `attach_task_relations()` and `task_detail()` now carry that reason; a new POST
`/api/dash/task-hold` offers "скинути позначку, спробувати ще раз" (`clear_audit_mark()`, already
used by a room's own run/continue action) and "закрити як зроблене" (`close_task_by_hand()`, new);
"відкрити файл задачі" needs no new endpoint (`/api/dash/task`'s own `raw` field, opened client-side).
Wired into both the /tasks page (`showTask()`) and the review list's card (`loadCard()`).

Whole-file replace, not a line-anchor patch, for the same reason the sibling rig-autodispatch install
script gives: this touches roughly twenty separate places in one already-huge file, and a per-anchor
patch would be dozens of near-duplicate diffs for one coherent pair of changes. Safety comes from the
md5 gate: only writes when the live file is exactly the known pre-image (confirmed identical to
origin/main before this ran); a second run finds the new content already installed and does nothing.

Full test coverage before install (`rig/run-tests` tiers 1-3, all green):
tests/test_review_server_merged_or_superseded_room.py, tests/test_review_server_task_audit_hold.py,
tests/tier2/test_task_hold_actions.py, tests/tier3/test_panel_rendering.py's two new cases, plus every
pre-existing test in tests/test_project_parallel_dispatch.py and tests/tier2/test_review_server_api.py.

Run on devtools (109) as root:
    python3 .a-merged-or-superseded-room-still-holds-and-tasks-that-need-a-person.py \\
        --source /tmp/.new-review-server [/usr/local/bin/review-server]
"""
import argparse
import ast
import hashlib
import os
import sys
import tempfile

PRE_IMAGE_MD5 = "ba05845f6c474e720e0b4476ef3f06a7"
MARK = "rig-panel-2026-09-27-tasks-that-need-a-person"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default="/usr/local/bin/review-server")
    parser.add_argument("--source", required=True, help="path to the new file content")
    args = parser.parse_args()

    with open(args.source, encoding="utf-8") as fh:
        new_text = fh.read()
    if MARK not in new_text:
        sys.exit("the source file does not carry the marker %r - wrong file?" % MARK)
    new_md5 = hashlib.md5(new_text.encode("utf-8")).hexdigest()

    with open(args.target, encoding="utf-8") as fh:
        live_text = fh.read()
    live_md5 = hashlib.md5(live_text.encode("utf-8")).hexdigest()

    if live_md5 == new_md5:
        print("already installed, nothing to do (md5 %s)" % live_md5[:8])
        return
    if live_md5 != PRE_IMAGE_MD5:
        sys.exit("anchor miss: %s is %s, expected the known pre-image %s - someone else, or an "
                 "unfinished install, owns this difference" % (args.target, live_md5, PRE_IMAGE_MD5))

    ast.parse(new_text)  # the whole file is Python (the pages' own JS lives in triple-quoted strings)

    bak = args.target + ".bak-a-merged-or-superseded-room-and-tasks-that-need-a-person"
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8") as out:
            out.write(live_text)

    mode = os.stat(args.target).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(args.target), prefix=".review-server.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(new_text)
    os.chmod(tmp, mode)
    os.replace(tmp, args.target)

    with open(args.target, encoding="utf-8") as fh:
        after = fh.read()
    assert hashlib.md5(after.encode("utf-8")).hexdigest() == new_md5, "post-install md5 mismatch"
    print("installed (md5 %s -> %s), backup at %s" % (live_md5[:8], new_md5[:8], bak))


if __name__ == "__main__":
    main()
