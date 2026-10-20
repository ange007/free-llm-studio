#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Does `rig-notify` actually hold a repeat back, or does every occurrence reach a chat?

Answered by counting **messages Telegram would receive**, read out of the tool's own behaviour - never by
looking at a chat, and never by sending anything anywhere.

The installed file is loaded as a module and driven through its real `main()`. Its real `recent()`,
`kind_of()`, `hold_kind()` and `rollback_kind()` run untouched, against temporary copies of the state files
so the live books are not disturbed. The only thing replaced is the network boundary - `send()` - because
the question is how many times `send()` is *called*, and because the alternative is putting real messages
in somebody's chat to prove they should not be there.

Two runs, because the answer differs and both answers matter:

  * Telegram up   - `send()` succeeds. This is the spam question: 12 occurrences of one kind, how many
                    messages?
  * Telegram down - `send()` fails. This is the opposite failure: a kind must not be recorded as reported
                    when nobody was told, or an outage would silently eat a real fault for half an hour.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile

SOURCE = "/usr/local/bin/rig-notify"

BASE = ("model-guard.service failed on openwebui: Starting model-guard.service...|"
        "Traceback (most recent call last):|  File \"/usr/local/bin/model-guard\", line %d|"
        "RuntimeError: the lane went away|model-guard.service: Main process exited, "
        "code=exited, status=1/FAILURE|pid %d at 1%d:%02d:%02d")


def occurrence(module, text, outbox, working):
    """One real run of main(). Returns what it printed; anything sent lands in `outbox`."""
    module.send = lambda token, chat, body: (outbox.append(body), "")[1] if working else "HTTP 502 (down)"
    del module.DELIVERED[:]
    kept, sys.stdout, argv = sys.stdout, io.StringIO(), sys.argv
    sys.argv = ["rig-notify", text]
    try:
        module.main()
    finally:
        printed = sys.stdout.getvalue().strip()
        sys.stdout, sys.argv = kept, argv
    return printed.splitlines()[0][:76] if printed else ""


def fresh():
    work = tempfile.mkdtemp(prefix="notify-proof-")
    env = os.path.join(work, "fake.env")
    io.open(env, "w").write("TG_BOT_TOKEN=0:not-a-real-token\nTG_ALLOWED_CHATS=1\n")
    spec = importlib.util.spec_from_file_location(
        "notify_under_test", SOURCE,
        loader=importlib.machinery.SourceFileLoader("notify_under_test", SOURCE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.STATE = os.path.join(work, "sent.json")
    module.KINDS = os.path.join(work, "kinds.json")
    module.ENV = env
    return module, work


def verdict(line):
    """What the tool decided. An attempt that Telegram refused is still an attempt, not a hold."""
    if line.startswith("sent as"):
        return "SENT"
    return "held" if line.startswith("held:") else "TRIED"


def run(working, label):
    module, work = fresh()
    outbox, tried = [], 0
    print("=== %s: twelve occurrences of ONE kind, each with a different pid and clock ===" % label)
    for n in range(1, 13):
        line = occurrence(module, BASE % (600 + n, 90000 + n * 7, n % 10, (n * 13) % 60, (n * 29) % 60),
                          outbox, working)
        tried += 1 if verdict(line) != "held" else 0
        print("  %2d  %-5s %s" % (n, verdict(line), line))
    print("  -> %d message(s) would reach a chat, %d attempt(s), from 12 occurrences"
          % (len(outbox), tried))
    book = json.load(io.open(module.KINDS)) if os.path.exists(module.KINDS) else {}
    print("  -> the kind's book: %s" % (json.dumps(list(book.values())[0]) if book else "empty"))

    if working and book:
        key = list(book)[0]
        for field in ("first", "sent", "since"):
            book[key][field] -= module.REPEAT_AFTER + 60
        json.dump(book, io.open(module.KINDS, "w"))
        print("  === the same kind again, with only the clock moved past the quiet window ===")
        line = occurrence(module, BASE % (999, 91234, 7, 7, 7), outbox, True)
        print("  13  %-5s %s" % (verdict(line), line))
        print("  -> the message that would arrive: %r" % outbox[-1][:46])

    line = occurrence(module, "model-prune.service failed on openwebui: the catalogue was empty|pid 4242",
                      outbox, working)
    print("  === a DIFFERENT kind, never seen before ===")
    print("  --  %-5s %s" % (verdict(line), line))
    tried += 1 if verdict(line) != "held" else 0
    shutil.rmtree(work, ignore_errors=True)
    return len(outbox), tried


def main():
    up, _ = run(True, "TELEGRAM UP")
    print()
    _sent, down = run(False, "TELEGRAM DOWN")
    print()
    if up > 3:
        print("[!!] repeats are NOT held - %d messages for 13 occurrences of one kind" % up)
        return 1
    if down < 12:
        print("[!!] an outage silently ate a repeat: only %d of 13 occurrences were even tried" % down)
        return 1
    print("held while Telegram is up (%d messages for 13 occurrences of one kind + 1 of another);" % up)
    print("retried while Telegram is down (%d attempts) - an outage cannot eat a real fault" % down)
    return 0


if __name__ == "__main__":
    sys.exit(main())
