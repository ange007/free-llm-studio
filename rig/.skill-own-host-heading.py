#!/usr/bin/env python3
"""One heading in `self-infrastructure/SKILL.md` still asserts what the table above it stopped asserting.

`e94ed90` (rig-host-29) rewrote the topology table so it no longer tells an agent that another rig's
machine is its own: the middle column is headed *"One example rig's id/address"*, an HTML comment says
the table is one installation's measured values, a paragraph tells the agent to read `/etc/rig.conf`
and cross-check ids with `get_containers`/`get_vms`, and the line under the table says to use *"the id
you actually found ... not the examples in the middle column"*.

Verified live tonight on LXC 125 (`free-rig-fresh125`, 192.168.1.239), a throwaway provisioned from
this rig's own mirror — the first time any of that has been read on a fresh host rather than inferred
from the repository. It holds, with one exception, four lines further down:

    ## Your own config (all on LXC 109)

which is a flat assertion of exactly the fact the rest of the section spent a paragraph disclaiming,
and it is wrong on 125 in the same way it was wrong on 122: the agent's own host is 192.168.1.239 and
no container 109 is its own. Prompt text contradicting itself is worse than prompt text that is merely
stale, because the model has no way to tell which half to believe.

The heading now points at the table's first row instead of naming a number. Applied identically to both
copies (`openhands-canvas/` and `openhands/`), which is how `e94ed90` applied its own change.

Idempotent: the old text is what it looks for, so a second run finds nothing to do.

    python3 rig/.skill-own-host-heading.py            # dry run
    python3 rig/.skill-own-host-heading.py --apply
"""

import os
import sys

SLUG = "ownhost"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPLY = "--apply" in sys.argv[1:]

TARGETS = [
    os.path.join(ROOT, "devtools-stacks", "openhands-canvas", "skills",
                 "self-infrastructure", "SKILL.md"),
    os.path.join(ROOT, "devtools-stacks", "openhands", "skills",
                 "self-infrastructure", "SKILL.md"),
]

OLD = "## Your own config (all on LXC 109)"
NEW = "## Your own config (all on your own host, whichever id that turned out to be)"


def main():
    rc = 0
    for target in TARGETS:
        name = os.path.relpath(target, ROOT).replace("\\", "/")
        if not os.path.exists(target):
            print("  [!!] %s: not found" % name)
            rc = 1
            continue
        with open(target, encoding="utf-8", newline="") as fh:
            before = fh.read()
        if OLD not in before:
            if NEW.splitlines()[0] in before:
                print("  %s: already patched -- skipped" % name)
            else:
                print("  [!!] %s: anchor not found and not already patched" % name)
                rc = 1
            continue
        found = before.count(OLD)
        if found != 1:
            print("  [!!] %s: anchor appears %d times, expected 1" % (name, found))
            rc = 1
            continue
        line = before[:before.index(OLD)].count("\n") + 1
        text = before.replace(OLD, NEW, 1)
        print("  %s: line %d" % (name, line))
        if not APPLY:
            print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
            continue
        bak = target + ".bak-" + SLUG
        if not os.path.exists(bak):
            with open(bak, "w", encoding="utf-8", newline="") as fh:
                fh.write(before)
                fh.flush()
                os.fsync(fh.fileno())
        tmp = target + ".tmp-" + SLUG
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        print("       [ -> ] written, SKILL.md.bak-%s kept" % SLUG)
    return rc


if __name__ == "__main__":
    sys.exit(main())
