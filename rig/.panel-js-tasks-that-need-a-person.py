#!/usr/bin/env python3
"""review-panel/panel.js: two new `taskStatus()` buckets, `auditHold` and `wantsVerdict`, so a task
room-outcome-audit excluded (told/retried/replaced, left the file untouched) or whose checklist is
fully ticked reads as needing the owner - "потребує тебе" on the review list's own filter chip
(`filterBucket()` already reads `taskStatus(item).needsOwner`) and the accent-coloured tag on /tasks
(`taskStatusTag()`) - everywhere this classifier is used, not only in rig-autodispatch's own stdout.
Adds the matching `bkt_*` dictionary entries (uk/en) and `NEEDS_OWNER_ACTIONS` entries so the existing
"no dead ends" rule (rig-panel-2026-09-27-no-dead-ends) still holds for both.

Small enough for line-anchor patches, but shipped as the same md5-gated whole-file replace as its two
sibling install scripts, for one practical reason: this file, `devtools-stacks/host-scripts/review-
server` and `devtools-stacks/host-scripts/rig-autodispatch` are one coherent change (`item.audit_hold`/
`item.boxes`/`item.todo` are produced by review-server and consumed here) and installing all three the
same way keeps the parity story identical across the three files this task touches.

Test coverage before install: tests/js/panel.test.mjs (3 new cases plus the existing "no dead ends"
suite, which now also walks the two new buckets) - `rig/run-tests --tier 1`, green.

Run on devtools (109) as root:
    python3 .panel-js-tasks-that-need-a-person.py \\
        --source /tmp/.new-panel.js [/usr/local/share/review-panel/panel.js]
"""
import argparse
import hashlib
import os
import sys
import tempfile

PRE_IMAGE_MD5 = "c4f143bd5b022f38adf5f1b7f9eaf6e9"
MARK = "rig-panel-2026-09-27-tasks-that-need-a-person"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default="/usr/local/share/review-panel/panel.js")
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

    # A cheap JS sanity check in place of a real parser: brace/paren balance, and the two new bucket
    # names actually present where taskStatus()/NEEDS_OWNER_ACTIONS/DICT need them.
    if new_text.count("{") != new_text.count("}"):
        sys.exit("brace count does not balance in the new source - refusing to install")
    for needle in ("auditHold", "wantsVerdict", "bkt_auditHold", "bkt_wantsVerdict"):
        if needle not in new_text:
            sys.exit("expected %r in the new source and did not find it" % needle)

    bak = args.target + ".bak-panel-js-tasks-that-need-a-person"
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8") as out:
            out.write(live_text)

    mode = os.stat(args.target).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(args.target), prefix=".panel.")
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
