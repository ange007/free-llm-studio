# -*- coding: utf-8 -*-
"""`rig-model-91`: install the fixed `rpm_gate.py`, closing the check-then-act race `rig-model-63`'s
own closing measurement found (14 of 24 losing calls in a synthetic N=4 burst against an isolated
`rpm: 1` deployment slipped through the fast path unheld). Re-measured live at the start of this task,
before any change: 4 of 9 losers across three fresh rounds against `flash-3` (today's isolated `rpm: 1`
deployment) slipped through the same way. A deterministic unit check against a fake router (no network,
no timing luck) made it starkest: 8 truly-simultaneous callers against one `rpm: 1` deployment, run
through the *original* `rpm_gate.py`, were all 8 admitted immediately - 0 held. The same 8 calls through
the fixed module: exactly 1 admitted, 7 correctly queued.

The mechanism (see the fixed module's own docstring for the full account): this gate's own budget probe
reads the same `router.cache` counter the router's `_update_usage` writes, but the write only happens
*after* the router has actually picked a deployment - strictly later than this gate's own check, which
runs before the router has been asked anything at all. Two callers arriving in the same instant can both
read the counter before either of them has caused it to move, and both conclude there is room for a
deployment that only has room for one. The fix adds a second family of functions - `deployment_admit` /
`alias_admit` / `chain_admit` - that lock per deployment id and reserve a slot the instant this gate
itself decides "yes", so the next concurrent check for the same deployment sees the reservation even
though the router has not written its own counter yet. The pure, side-effect-free reads
(`deployment_has_budget` / `alias_has_budget` / `chain_has_budget`) are untouched - `.rpm-gate-cost.py`
and `.rpm-gate-test.py` still call them directly and still get the same answer every time they ask.

Only one file changes here: `/etc/litellm/rpm_gate.py` itself. `config.yaml`'s callback registration and
`model-bootstrap`'s wiring were already done by `rig-model-63`'s own installer
(`.a-lane-with-no-budget-waits-its-turn.py`) and are untouched by this task.

Backed up as `<name>.bak-rig-model-91-close-the-check-then-act-race`, mode read before the write and
restored before the rename - the same sequence `rig-model-63`'s installer already used, for the same
reason (a sibling tool once lost its executable bit to getting this wrong).
"""
import argparse
import ast
import os
import sys

SLUG = ".bak-rig-model-91-close-the-check-then-act-race"


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def place(path, text, label):
    """Write `text` to `path`, keeping the old copy and the old mode. Returns 1 if anything changed."""
    if os.path.exists(path) and read(path) == text:
        print("  %s: already what it should be - skipped" % os.path.basename(path))
        return 0
    mode = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else 0o644
    if os.path.exists(path):
        with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
            backup.write(read(path))
    tmp = path + ".tmp-rm91"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: %s (mode %o kept, backup at %s)"
          % (os.path.basename(path), label, mode, os.path.basename(path) + SLUG))
    return 1


def install_module(source, target):
    if not os.path.isfile(source):
        raise SystemExit("  [!!] %s: the module to install is not there" % source)
    text = read(source)
    ast.parse(text)                    # refuse to install something that does not even parse
    if "class RpmGate" not in text or "handler = RpmGate()" not in text:
        raise SystemExit("  [!!] %s: this is not rpm_gate.py" % source)
    if "deployment_admit" not in text or "chain_admit" not in text:
        raise SystemExit("  [!!] %s: missing the rig-model-91 fix, refusing to install a stale copy"
                         % source)
    return place(target, text, "the race-closed admission gate is installed")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--module", default=os.path.join(here, "..", "devtools-stacks", "litellm",
                                                          "rpm_gate.py"),
                        help="the rpm_gate.py to install")
    parser.add_argument("--target", default="/etc/litellm/rpm_gate.py")
    args = parser.parse_args()
    changed = install_module(args.module, args.target)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
