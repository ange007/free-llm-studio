#!/usr/bin/env python3
"""bridge.py: the quota branch of `recover_conversation` moves a room through `switch_for_outage`.

rig-model-2026-10-03-a-room-talks-to-three-models, the bridge half: a forced switch is recorded in the goal
record's `model_switches` and the round restarts in a fresh room (s4 `request_clean_round`), so the new model does
not inherit another model's transcript. The logic is `rigcore.lanes.switch_for_outage`; this changes the one call
site in bridge.py (the refusal-streak site is already inside rigcore). Install rigcore first: the name comes from
`from rigcore.lanes import *`.

Usage: an-outage-switch-is-recorded-and-starts-a-clean-round.py [path to bridge.py]
Idempotent: a second run prints "already installed". Backs up to bridge.py.bak-<slug>. Write in place (the file is
a single-file bind mount), then `docker restart oh-telegram`.
"""
import ast
import os
import shutil
import sys

SLUG = "an-outage-switch-is-recorded-and-starts-a-clean-round"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
MARKER = "took, heir = switch_for_outage(cid, nxt,"

OLD = '''        if not switch_and_verify(cid, nxt):
            # Did not take - see switch_and_verify's own docstring. Do not spend a recovery attempt on
            # a switch that never happened, and do not say "moved to X" about a room that stayed put.
            log("recovery:", "%s: switch_llm %s -> %s не приліпилось - не рахую спробу"
                % (cid[:8], was, nxt))
            return False
        resume_or_push(cid)
'''
NEW = '''        took, heir = switch_for_outage(cid, nxt, "quota on %s" % was)
        if not took:
            # Did not take - see switch_and_verify's own docstring. Do not spend a recovery attempt on
            # a switch that never happened, and do not say "moved to X" about a room that stayed put.
            log("recovery:", "%s: switch_llm %s -> %s не приліпилось - не рахую спробу"
                % (cid[:8], was, nxt))
            return False
        if not heir:                       # a clean round already started the heir on the new lane
            resume_or_push(cid)
'''


def main():
    text = open(TARGET, encoding="utf-8").read()
    if MARKER in text:
        print("already installed")
        return 0
    if text.count(OLD) != 1:
        print("anchor not found exactly once (%d) - stop" % text.count(OLD))
        return 1
    patched = text.replace(OLD, NEW)
    ast.parse(patched)
    shutil.copy2(TARGET, TARGET + ".bak-" + SLUG)
    with open(TARGET, "r+", encoding="utf-8") as fh:        # in place: a single-file bind mount
        fh.seek(0)
        fh.write(patched)
        fh.truncate()
    assert MARKER in open(TARGET, encoding="utf-8").read()
    ast.parse(open(TARGET, encoding="utf-8").read())
    print("installed; restart: docker restart oh-telegram")
    return 0


if __name__ == "__main__":
    sys.exit(main())
