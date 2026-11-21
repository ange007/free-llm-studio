#!/usr/bin/env python3
"""The settings page says who reads `notify_reviews` now: the bridge's gate.

THE MEASUREMENT (2026-09-24, review-server 990ddabe on 109): the per-field `reads` line for notify_reviews
said "no rig-notify caller sends one today; the bridge's review cards do not go through rig-notify". Since
rig/.the-bridge-speaks-through-the-one-gate.py the bridge's cards and notes are category `reviews` and obey
that switch, so the line was false. One hunk; the anchor must occur exactly once.

Idempotent (marker); ast.parse before install; mode kept; temp + os.replace; `.bak-<slug>`.
"""
import ast
import hashlib
import os
import shutil
import sys

SLUG = "the-reviews-switch-names-the-bridge"
LIVE = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
OLD = '''            "notify_reviews": "rig-notify, category reviews - no rig-notify caller sends one today; the "
                              "bridge's review cards do not go through rig-notify",'''
NEW = '''            "notify_reviews": "the bridge's gate (tg() in bridge.py): verdict and merge cards, the notes "
                              "under them, merge outcomes - and rig-notify, category reviews",'''


def main():
    text = open(LIVE, encoding="utf-8").read()
    if NEW in text:
        print("already in place in %s (%s)" % (LIVE, hashlib.md5(text.encode()).hexdigest()))
        return
    if text.count(OLD) != 1:
        sys.exit("MISS: the notify_reviews reads line occurs %d times" % text.count(OLD))
    text = text.replace(OLD, NEW, 1)
    ast.parse(text, LIVE)
    mode = os.stat(LIVE).st_mode & 0o7777
    shutil.copy2(LIVE, LIVE + ".bak-" + SLUG)
    tmp = LIVE + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, LIVE)
    print("patched %s: 1 hunk, mode %o, md5 %s" % (LIVE, mode, hashlib.md5(open(LIVE, "rb").read()).hexdigest()))


if __name__ == "__main__":
    main()
