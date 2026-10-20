#!/usr/bin/env python3
"""Generic parity-checked installer, used for the three files rig-panel-2026-09-27 touched:
`review-server`, `panel.js`, `review.css`.

Why a whole-file installer and not `rig/.<slug>.py` anchor edits: this task's changes to
`review-server` add the project/task relation model (docs/TASKS `parent:`/`depends_on:`/
`blocked_on:` plus the id-suffix fallback), a one-line "why it waits" reason cross-referenced
from `dash_rooms()`, the card moved into the wide diff pane, a new `/tasks` page, and the same
`groupByProject()` used in the review list, the tasks page, the dash rooms table and cost-per-
task - dozens of edit sites across an 11,000-line file. An anchor list that size is harder to
verify by reading than the diff itself, which `git show origin/main:<path>..HEAD` already gives
directly. This script keeps the one property anchor patching is really for: it refuses to touch
a live file that is not the exact pre-image this task started from.

Usage (new content on stdin, from the repo's own copy of the file - so what lands live is
byte-for-byte what is committed, not a second, hand-typed copy of it):
    ssh host 'python3 - <target-path> <expected-pre-image-md5>' < repo/path/to/file

Never use this for /opt/stacks/oh-telegram/bridge.py - it is a single-file bind mount (rig-change
skill); write it in place instead, as the two rig-bridge/rig-panel bridge.py patch scripts beside
this one already do.
"""
import hashlib
import os
import sys
import tempfile

if len(sys.argv) != 3:
    sys.exit("usage: install-with-parity.py <target-path> <expected-pre-image-md5>")
target, expected = sys.argv[1], sys.argv[2]
new_content = sys.stdin.buffer.read()
if not new_content:
    sys.exit("no new content on stdin")
old = open(target, "rb").read()
old_md5 = hashlib.md5(old).hexdigest()
new_md5 = hashlib.md5(new_content).hexdigest()
if old_md5 == new_md5:
    print("%s: already installed, nothing to do (md5 %s)" % (target, new_md5[:8]))
    sys.exit(0)
if old_md5 != expected:
    sys.exit("%s: parity check failed - live md5 %s != expected pre-image %s (someone else, or an "
              "unfinished install, owns this difference - stopping)" % (target, old_md5, expected))
mode = os.stat(target).st_mode & 0o7777
directory = os.path.dirname(target) or "."
fd, tmp = tempfile.mkstemp(dir=directory, prefix="." + os.path.basename(target) + ".")
with os.fdopen(fd, "wb") as handle:
    handle.write(new_content)
    handle.flush()
    os.fsync(handle.fileno())
os.chmod(tmp, mode)
os.replace(tmp, target)
print("%s: installed, md5 %s -> %s" % (target, old_md5[:8], new_md5[:8]))
