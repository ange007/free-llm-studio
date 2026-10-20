#!/usr/bin/env python3
"""rig-autodispatch: classify a refused dispatch (infra-transient vs project-caused), replace the flat
12h project/task cool-off with an escalating 30/60/120/240 min per-project back-off (capped, reset on
success), and stop counting a merged or superseded room as "on it".

Measurement (2026-09-27 ~16:30 UTC, owner brief, `rig-autodispatch --dry-run`):
  1. ~06:40 UTC a canvas connection reset ("no profile to start with ... [Errno 104] Connection reset
     by peer", HTTP 502 from `dispatch_task()`) put components/pie-js into a flat 12h project cool-off
     and pie-js-13 into a 24h same-task cool-off, although no room was ever created.
  2. pie-js-19 is MERGED (room 0b043ca4) yet `judge_task()` held it with "room 0b043ca4 is on it", its
     task file still open.
  3. pie-js-15 is held by "room 0c6429f5 is on it" - the superseded legacy attempt (broken tree); the
     recommended attempt is 902c23b8.

This is a whole-file replace, not a line-anchor patch: the change touches dispatch(), judge_task(),
project_usable(), run()'s init/failure/success handling and adds three new functions
(classify_dispatch_failure, apply_dispatch_refusal, room_still_holds) - anchoring each edit separately
would be dozens of near-duplicate anchors for one coherent change. Idempotency and safety instead come
from the md5 gate below: this only ever writes when the live file is *exactly* the known pre-image
(the origin/main copy this was branched from, confirmed identical to the live file before this ran),
and does nothing (prints "already installed") once the live file already matches the new content.

Full test coverage: tests/test_rig_autodispatch_refusal_backoff.py (16 cases) plus the existing
tests/test_rig_autodispatch_core.py and tests/test_project_parallel_dispatch.py, all green against
this file before it was installed (`rig/run-tests` tiers 1-3).

Run on devtools (109) as root:
    python3 .a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with.py \\
        --source /tmp/.new-rig-autodispatch [/usr/local/bin/rig-autodispatch]
"""
import argparse
import ast
import hashlib
import os
import sys
import tempfile

PRE_IMAGE_MD5 = "7c6b447e731b02d4e25b2344a569bf56"
MARK = "rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default="/usr/local/bin/rig-autodispatch")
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

    ast.parse(new_text)  # never write text that does not even parse

    bak = args.target + ".bak-a-refused-dispatch-should-not-hold-back-a-task"
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8") as out:
            out.write(live_text)

    mode = os.stat(args.target).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(args.target), prefix=".rig-autodispatch.")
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
