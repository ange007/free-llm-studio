#!/usr/bin/env python3
r"""A deleted room whose branch carries work keeps its record until its owner has been asked.

Measured 2026-09-23 17:34-17:36 on LXC 109, right after .a-finished-room-commits-what-it-left.py went
live: room 902c23b8 (pie-js-15) - conversation deleted from the canvas (404), 376 lines of work in its
tree - got its salvage commit 4f3528b and was led to the ending ("розмови немає, гілка несе роботу -
веду до кінцівки").  In the same pass `retire_gone_record()` counted its first 404
("канва не знає цю розмову (1 з 3)"); at three spaced 404s it moves the record to `.goal.json.gone`.
The ending (own run, independent reviewer, merge card) takes several passes - one reviewer per pass,
and a reviewer runs for minutes - so the record, which holds `review_cid`, the verdict and the
`mrg:`/`nomrg:` callbacks' only way back to the branch, would be set aside mid-ending and the owner
would never be asked.

The retirement exists for a good reason (four dead records polled 14,784 times in five days), so this
is narrow: goal-watch marks `ending_open` only on a confirmed-gone record whose branch now carries
commits, and only such a record, and only until its merge question has been asked (`merge_asked`) or
it has been merged, is kept.  One request per overseer pass for a handful of rooms, bounded by the
owner's answer.

Idempotent, exact anchors, exits non-zero on a miss, ast-parsed before install, temp + os.replace,
mode preserved, `.bak-<slug>` beside each file.

Usage:  python3 rig/.a-gone-room-keeps-its-record-until-asked.py [bridge.py] [goal-watch.py]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-gone-room-keeps-its-record-until-asked"
MARK = SLUG

HERE = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram"
BRIDGE = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "bridge.py"
WATCH = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "goal-watch.py"

B = [(
    '''    path = os.path.join(SNAP_DIR, cid + ".goal.json")
    row = recall_goal(cid)
    if row is None:
        return False                    # no record - nothing to retire
    now = time.time()
''',
    '''    path = os.path.join(SNAP_DIR, cid + ".goal.json")
    row = recall_goal(cid)
    if row is None:
        return False                    # no record - nothing to retire
    # a-gone-room-keeps-its-record-until-asked: a deleted room whose branch carries work is being led
    # through its ending by goal-watch (`ending_open`); the record is that ending's only memory and
    # the merge card's only way back to the branch. Kept until the owner has been asked, or merged.
    if row.get("ending_open") and not row.get("merge_asked") and not row.get("merged"):
        return False
    now = time.time()
''',
)]

W = [(
    '''            if empty is False and confirmed and not row.get("review_of"):
                gone_room = True
                status = "finished"
''',
    '''            if empty is False and confirmed and not row.get("review_of"):
                gone_room = True
                status = "finished"
                # a-gone-room-keeps-its-record-until-asked: the bridge's 404 retirement leaves
                # this record alone until the merge question is out.
                if not row.get("ending_open"):
                    row["ending_open"] = True
                    save_row(path, row)
''',
)]


def patch(path, pairs, label):
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % label)
        return
    for old, _new in pairs:
        if text.count(old) != 1:
            print("%s: anchor found %d times (want 1):\n%s" % (label, text.count(old), old[:200]))
            sys.exit(2)
    for old, new in pairs:
        text = text.replace(old, new, 1)
    ast.parse(text, filename=str(path))
    mode = os.stat(path).st_mode & 0o7777
    bak = path.with_name(path.name + ".bak-" + SLUG)
    if not bak.exists():
        shutil.copy2(path, bak)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("%s: patched (%d), backup %s" % (label, len(pairs), bak.name))


patch(BRIDGE, B, "bridge.py")
patch(WATCH, W, "goal-watch.py")
for path, needle in ((BRIDGE, 'if row.get("ending_open") and not row.get("merge_asked")'),
                     (WATCH, 'row["ending_open"] = True')):
    text = path.read_text(encoding="utf-8")
    ast.parse(text)
    if needle not in text:
        print("post-install check failed: %s lacks %s" % (path.name, needle))
        sys.exit(3)
print("ok")
