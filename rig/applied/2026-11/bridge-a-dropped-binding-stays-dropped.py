#!/usr/bin/env python3
"""rig-bridge-40: the two sweeps that drop a binding leave a tombstone, so a restart cannot undo them.

Measured on the production rig (LXC 109) before this was written, from the bridge's own log and its own
state file. `prune_dead_topics()` logged `topic 10765 зник - привʼязку прибрано` at 04:57:44, 04:59:28,
10:04:00, 10:16:45, 11:38:55, 11:43:41 and 11:57:05 - seven times, once per bridge start - and
`bindings["-1004363991898:10765"]` was still in `data/state.json` afterwards, together with 10762 and
10773, which were dropped on the same passes. `prune_duplicate_bindings()` drops the same two keys for a
second reason (10762 duplicates 10760 and 10765 duplicates 10773, same `conversation_id` on each pair)
and they survive that too.

Why: both sweeps remove the key with a bare `pop()` and then call `save_state()`. `save_state()` merges
with the file under the lock, and `_merge_state()`'s own rule - "a binding with a conversation carries
more than one without" - reads the gap we just made as a thinner record of ours losing to the fuller one
still on disk, and copies the binding back in. The deletion is undone by the same write meant to persist
it. `forget_key()` is the function that records a tombstone; `rig-bridge-38` has since taught both halves
of the merge to honour one (`_apply_tombstones` when saving, `_buried_keys()` when reading another
process's file), so it is now genuinely the mechanism that works and this fix is two call sites.

Deliberately not changed: the duplicate sweep inside `bind()` (the `pop(other, None)` there) already
carries its own comment saying a tombstone was tried and taken back out - two processes agreeing about
the same conversation destroyed each other's bindings and left it with no topic at all. That is a race
between two writers; the two sweeps here run once at start, against a topic Telegram has confirmed gone
or a duplicate whose conversation keeps its newer topic, so nothing is racing to re-add the key.

Idempotent: a second run finds the patched text already in place and writes nothing.
"""
import ast
import os
import shutil
import sys

SLUG = "a-dropped-binding-stays-dropped"

# (what must be there, what replaces it, why) - each old text is unique in the file.
EDITS = [
    (
        # prune_dead_topics: the topic_alive sweep.
        """        if not topic_alive(chat_id, thread):
            with LOCK:
                STATE["bindings"].pop(key, None)
                save_state(STATE)
""",
        """        if not topic_alive(chat_id, thread):
            with LOCK:
                # rig-bridge-40: forget_key, not pop - it leaves the tombstone `_merge_state`
                # recognises. A bare pop made a binding with no conversation, which the merge's own
                # "fuller wins" rule then restored from the copy still on disk, on the very save
                # meant to persist the removal. Measured: the same three topics were swept away on
                # seven consecutive starts and were in the state file after every one of them.
                forget_key(STATE, "bindings", key)
                save_state(STATE)
""",
    ),
    (
        # prune_duplicate_bindings: the duplicate-binding sweep.
        """        for key in drop:
            rows.pop(key, None)
        if drop:
            save_state(STATE)
""",
        """        for key in drop:
            # rig-bridge-40: the same tombstone as the topic sweep above, for the same reason - the
            # older topic loses here on purpose, and without a mark the next merge reads that as our
            # thinner record and hands the duplicate back. Safe to bury: the conversation keeps its
            # newer binding, so nothing is left with no topic (which is why `bind()`'s own duplicate
            # removal, where two writers race to create one, still deliberately does not do this).
            forget_key(STATE, "bindings", key)
        if drop:
            save_state(STATE)
""",
    ),
]


def patch(path):
    with open(path, encoding="utf-8", newline="") as handle:
        text = handle.read()
    out, did = text, 0
    for old, new in EDITS:
        if new in out:
            continue
        if out.count(old) != 1:
            print("%s: anchor not found exactly once - refusing" % path)
            return False
        out = out.replace(old, new, 1)
        did += 1
    if not did:
        print("%s: nothing to write" % path)
        return True
    try:
        ast.parse(out, filename=path)
    except SyntaxError as bad:
        print("%s: patched text does not parse (%s) - nothing written" % (path, bad))
        return False
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    tmp = "%s.tmp-%s" % (path, SLUG)
    # newline="" so the file keeps the line endings it had: this script runs both on the rig and
    # against the repo mirror, and a Windows checkout would otherwise rewrite all 13,819 lines.
    with open(tmp, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    print("%s: %d edit(s) written, backup %s" % (path, did, os.path.basename(backup)))
    return True


if __name__ == "__main__":
    targets = sys.argv[1:] or ["/opt/stacks/studio-bridge/bridge.py"]
    sys.exit(0 if all(patch(t) for t in targets) else 1)
