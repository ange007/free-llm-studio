#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Does `--to`/`TG_TEST_CHATS` actually redirect delivery, and does the real chat stay untouched?

Answered the same way the hold/collapse mechanism was proven in rig-model-21: load the installed file as a
module, drive it through its real `main()`, replace only the network boundary (`send()`), and read the
chat id `send()` was actually called with - never by sending anything anywhere.

Four things must all be true:
  1. default path (no override): `send()` is called with the real `TG_ALLOWED_CHATS` id, unchanged.
  2. `TG_TEST_CHATS` set: `send()` is called with the test id, and the real id is called zero times.
  3. `--to` set: same, and `--to` wins when both are set.
  4. hold/collapse is untouched by the override: a kind already told about is still held on its second
     occurrence with the override active, and the real chat id appears in NO invocation across the whole
     run - not even the held ones, since a held occurrence never calls `send()` at all.
"""
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile

SOURCE = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/rig-notify"
REAL_CHAT = "999000111"       # stands in for the owner's real paired chat - must NEVER be dialled below
TEST_CHAT = "1"               # a throwaway id, the kind of value --to/TG_TEST_CHATS should carry


def fresh(extra_env=""):
    """A patched copy of the module's globals, pointed at a throwaway state dir so the live books are
    never touched."""
    work = tempfile.mkdtemp(prefix="notify-testchats-proof-")
    env = os.path.join(work, "fake.env")
    io.open(env, "w").write(
        "TG_BOT_TOKEN=0:not-a-real-token\nTG_ALLOWED_CHATS=%s\n%s" % (REAL_CHAT, extra_env))
    spec = importlib.util.spec_from_file_location(
        "notify_testchats_under_test", SOURCE,
        loader=importlib.machinery.SourceFileLoader("notify_testchats_under_test", SOURCE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.STATE = os.path.join(work, "sent.json")
    module.KINDS = os.path.join(work, "kinds.json")
    module.ENV = env
    return module, work


def occurrence(module, argv_tail, calls):
    """One real run of main(). Every `send()` call this run makes lands in `calls` as (chat, text)."""
    module.send = lambda token, chat, body: (calls.append((chat, body)), "")[1]
    del module.DELIVERED[:]
    kept, sys.stdout, argv = sys.stdout, io.StringIO(), sys.argv
    sys.argv = ["rig-notify"] + argv_tail
    try:
        rc = module.main()
    finally:
        printed = sys.stdout.getvalue()
        sys.stdout, sys.argv = kept, argv
    return rc, printed


def fail(msg):
    print("[!!] %s" % msg)
    sys.exit(1)


def main():
    # 1. Default path: unchanged, still dials the real (test-env) TG_ALLOWED_CHATS.
    module, work = fresh()
    calls = []
    occurrence(module, ["default path, no override"], calls)
    shutil.rmtree(work, ignore_errors=True)
    if calls != [(REAL_CHAT, "default path, no override")]:
        fail("default path regressed: expected one call to %r, got %r" % (REAL_CHAT, calls))
    print("1. default path (no override)            -> dials TG_ALLOWED_CHATS (%s), as before" % REAL_CHAT)

    # 2. TG_TEST_CHATS set: the real chat must be dialled zero times.
    module, work = fresh(extra_env="TG_TEST_CHATS=%s\n" % TEST_CHAT)
    calls = []
    rc, printed = occurrence(module, ["env override, brand-new kind"], calls)
    shutil.rmtree(work, ignore_errors=True)
    reals = [c for c, _ in calls if c == REAL_CHAT]
    if reals:
        fail("TG_TEST_CHATS set but the REAL chat was still dialled: %r" % calls)
    if calls != [(TEST_CHAT, "env override, brand-new kind")]:
        fail("TG_TEST_CHATS did not redirect: %r" % calls)
    if "NOT TG_ALLOWED_CHATS" not in printed:
        fail("no visible marker that the override was active: %r" % printed)
    print("2. TG_TEST_CHATS=%-10s (no --to)         -> dials %s only, real chat dialled 0 times"
          % (TEST_CHAT, TEST_CHAT))

    # 3. --to set, and it wins over TG_TEST_CHATS when both are given.
    module, work = fresh(extra_env="TG_TEST_CHATS=222333\n")
    calls = []
    occurrence(module, ["--to", TEST_CHAT, "cli override beats env, brand-new kind"], calls)
    shutil.rmtree(work, ignore_errors=True)
    if calls != [(TEST_CHAT, "cli override beats env, brand-new kind")]:
        fail("--to did not win over TG_TEST_CHATS, or leaked into the text: %r" % calls)
    print("3. --to %-10s (TG_TEST_CHATS also set)   -> --to wins, dials %s only" % (TEST_CHAT, TEST_CHAT))

    # 4. hold/collapse still applies with the override active - a repeat is still held, and the real chat
    #    is dialled zero times across the whole run, held occurrences included.
    module, work = fresh(extra_env="TG_TEST_CHATS=%s\n" % TEST_CHAT)
    calls = []
    base = "model-drill.service failed on openwebui: pid %d at 12:%02d:%02d"
    for n in range(1, 4):
        occurrence(module, [base % (90000 + n, n, n * 7)], calls)
    shutil.rmtree(work, ignore_errors=True)
    reals = [c for c, _ in calls if c == REAL_CHAT]
    if reals:
        fail("real chat dialled during a held/hold-collapse run: %r" % calls)
    if len(calls) != 1:
        fail("hold/collapse looks broken with the override active: expected 1 delivered call from 3 "
             "occurrences of one kind, got %d: %r" % (len(calls), calls))
    print("4. TG_TEST_CHATS + 3x one kind            -> 1 delivered (2 held), real chat dialled 0 times")

    print()
    print("all four checks passed - the override redirects delivery, never touches TG_ALLOWED_CHATS's "
          "real destination, and hold/collapse is unaffected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
