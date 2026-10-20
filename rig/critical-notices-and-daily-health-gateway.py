#!/usr/bin/env python3
"""Critical notices ignore the category mute and the quiet hours (the gateway, CT 104: the notifier that holds the Telegram token).

On 2026-10-03 the thin pool reached 100% and VM 105 hung; on 2026-10-04 109's root disk hit 100% (every canvas room call failed with ENOSPC), the pool reached
91.5% and the nightly backup of 109 failed with 'CT is locked (fstrim)' - and the notice for it was logged 'not sent - muted', because the owner had switched the
infra category off. rig-notify's severity `critical` now ignores the category mute and the quiet hours (and the repeat counter); it is limited to one notice per
incident key per hour. The emitters give it: a guest or host root filesystem at 95%, the thin pool at 90% (rig-storage-guard), ENOSPC in the agent-canvas log
(canvas-watch), the gateway failing its readiness for more than 5 minutes (rig-gateway-watch), a failed or stale nightly backup (rig-backup-notify). The
settings registry drops `quiet_mute_all` ("mute everything, critical too"), which contradicted this. The daily health snapshot is rig-health-daily (serv1).

Host: gateway. Files:
  /usr/local/bin/rig-notify

A file is touched only when its live md5 is exactly the 'from' md5 (measured on the host on 2026-10-05, equal to origin/main at BASE); the 'to' md5 means "already
installed"; anything else is drift and NOTHING is written. A new file ('from' = none) is created only when it does not exist. The patched text must come out with
the 'to' md5 (the repo's file) before it is written. A first backup `.bak-critical-health` is kept beside each file that existed; --rollback restores them (and removes
the files this script created). Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import subprocess
import sys

SLUG = "critical-health"
BASE = "a8858b3"
# [(repo path, live path, md5 'from' = the live file now (None: a new file), md5 'to' = the repo's file after this change, python?)]
FILES = [
    ("devtools-stacks/litellm/rig-notify", "/usr/local/bin/rig-notify", "00857e47e5e3b459b156775a0f9ff0aa", "5795525d6c3ecef2648fdf6c25512b92", True),
]
UNITS = ()         # (systemctl argv, ...) run after an --apply that wrote a unit file, only on the real host

STEPS = """
Installed. Now:
  1. rig-notify --self-test        (a test message is never held)
  2. a critical notice is not held by the muted infra category: `rig-notify --severity critical --kind probe "probe"`, once (a second call within the hour says held)
Rollback:  python3 this.py --rollback --apply
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/rig-notify b/devtools-stacks/litellm/rig-notify
index 0eb61c6..5dbac2f 100755
--- a/devtools-stacks/litellm/rig-notify
+++ b/devtools-stacks/litellm/rig-notify
@@ -42,14 +42,15 @@ litellm-usage-push carries a copy to the same path every 15 minutes. Absent: Tel
 quiet hours. `platform: none` = notices file only; `platform: ntfy` posts to ntfy instead of Telegram.
 Every notice has a category (`--category`/`--event`, else SOURCE_CATEGORY by its source, else the script
 named at the head of its text, else `infra`); `notify_<category>: false` mutes its Telegram leg, and the
-row says `muted`. Categories: models holds rooms reviews worktrees overseer sites updates routing infra
+row says `muted` - except a critical notice (below), which a muted category never silences. Categories: models holds rooms reviews worktrees overseer sites updates routing infra
 security, plus `replies` (an answer to a command), which has no switch.
 
 Quiet hours are the panel's too: `quiet_hours` (default off), `quiet_from`/`quiet_to` (HH:MM, Europe/Kyiv),
-`quiet_mute_all`. Inside them the Telegram leg is written to `/var/lib/rig-notify/queue.json` instead of
-sent; a critical notice (the gateway down or OOM-killed, the NFS deadlock guard, the runaway engine, a
-rolled-back update: CRITICAL_SOURCES/CRITICAL_TEXT, or `--severity critical`) still goes out alone, unless
-`quiet_mute_all`. `--self-test` is never queued. The queue goes out as one digest (split only if Telegram's
+Inside them the Telegram leg is written to `/var/lib/rig-notify/queue.json` instead of
+sent; a critical notice (`--severity critical`, or CRITICAL_SOURCES/CRITICAL_TEXT: the gateway down or
+OOM-killed, the NFS deadlock guard, the runaway engine, a rolled-back update) goes out alone, always: it
+ignores the category mute and the quiet hours, and also the repeat counter below. Its only limit is one per
+incident key (`--kind`, else the text's folded shape) per hour, `critical.json` in the state directory. `--self-test` is never queued. The queue goes out as one digest (split only if Telegram's
 ~4096-char limit requires it) on the first call after the window - at the latest the `--flush` that
 litellm-usage-push runs on every host every 15 minutes. Each entry keeps its own timestamp, so the digest
 reads as a timeline. A chunk that fails to send stays queued. `recent()` and `hold_kind()` still decide
@@ -86,6 +87,8 @@ STATE_DIR = os.environ.get("RIG_NOTIFY_STATE_DIR", "/var/lib/rig-notify")   # te
 STATE = os.path.join(STATE_DIR, "sent.json")
 KINDS = os.path.join(STATE_DIR, "kinds.json")
 QUEUE = os.path.join(STATE_DIR, "queue.json")
+CRITICAL = os.path.join(STATE_DIR, "critical.json")   # incident key -> when its critical notice last went out
+CRITICAL_EVERY = 3600                                # at most one critical notice per incident key per hour
 CONF = os.environ.get("RIG_NOTIFY_CONF", "/etc/rig-notify.conf")
 NTFY_URL = os.environ.get("PANEL_NTFY", "http://localhost:8934/openhands")
 NOTICES_MAX = 512 * 1024     # bytes; past this the file is trimmed to its newest half
@@ -125,9 +128,8 @@ KIND_TTL = 30 * 86400        # how long a kind stays "known"; after this it is a
 REPEAT_MERGE_WINDOW = 24 * 3600
 
 # Quiet hours are the panel's setting now (owner, 2026-09-24): `quiet_hours` on/off (default OFF),
-# `quiet_from`/`quiet_to` as HH:MM in Europe/Kyiv, and `quiet_mute_all`. Inside them a notice's Telegram
-# leg is queued for one digest when they end - except a critical one, which still goes out unless
-# `quiet_mute_all` is on. The notices file records everything regardless. The old env pair
+# `quiet_from`/`quiet_to` as HH:MM in Europe/Kyiv. Inside them a notice's Telegram
+# leg is queued for one digest when they end - except a critical one, which always goes out. The notices file records everything regardless. The old env pair
 # `RIG_NOTIFY_QUIET_FROM_UTC`/`_TO_UTC` is honoured only when set explicitly, and only when the panel's
 # settings do not say anything about quiet hours.
 QUIET_ENV = (os.environ.get("RIG_NOTIFY_QUIET_FROM_UTC"), os.environ.get("RIG_NOTIFY_QUIET_TO_UTC"))
@@ -205,6 +207,20 @@ def recent(text, key=None):
     return bool(was and now - was < REPEAT_AFTER)
 
 
+def critical_due(key):
+    """May a critical notice for this incident key reach the chat now? Once per `CRITICAL_EVERY`, whatever the
+    category switch or the quiet hours say; the clock starts only when a send succeeds (critical_sent), so a
+    Telegram outage does not spend the hour."""
+    return time.time() - float(_read(CRITICAL).get(key) or 0) >= CRITICAL_EVERY
+
+
+def critical_sent(key):
+    now = time.time()
+    book = {k: v for k, v in _read(CRITICAL).items() if isinstance(v, (int, float)) and now - v < CRITICAL_EVERY}
+    book[key] = now
+    _write(CRITICAL, book)
+
+
 def _read(path):
     try:
         found = json.load(io.open(path, encoding="utf-8"))
@@ -380,7 +396,7 @@ def _minutes(value):
 
 
 def quiet_status(settings=None, now=None):
-    """(in quiet hours now?, mute everything?, a sentence describing the window and the current time).
+    """(in quiet hours now?, a sentence describing the window and the current time).
 
     The panel's `quiet_hours`/`quiet_from`/`quiet_to` (Europe/Kyiv) decide; off when the panel says
     nothing, unless the old UTC env pair is set explicitly. A `FROM > TO` window crosses midnight, so
@@ -390,14 +406,14 @@ def quiet_status(settings=None, now=None):
     now = now or time.time()
     if "quiet_hours" in settings:
         if not settings.get("quiet_hours"):
-            return False, False, "quiet hours are off in the panel settings"
+            return False, "quiet hours are off in the panel settings"
         # The page shows its schema defaults for a value nobody changed, and stores only what changed -
         # measured 2026-09-24: settings.json held `quiet_hours: true` and no window at all. So the same
         # defaults apply here, or the switch the owner turned on would do nothing.
         window = (settings.get("quiet_from") or QUIET_DEFAULT[0], settings.get("quiet_to") or QUIET_DEFAULT[1])
         start, end = _minutes(window[0]), _minutes(window[1])
         if start is None or end is None or start == end:
-            return False, False, "quiet hours are on but %r-%r is not a window - treated as off" % window
+            return False, "quiet hours are on but %r-%r is not a window - treated as off" % window
         try:
             from zoneinfo import ZoneInfo
             import datetime
@@ -410,13 +426,13 @@ def quiet_status(settings=None, now=None):
         here = local.hour * 60 + local.minute
         quiet = (here >= start or here < end) if start > end else (start <= here < end)
         desc = "%s-%s %s, now %02d:%02d" % (window[0], window[1], zone, local.hour, local.minute)
-        return quiet, bool(settings.get("quiet_mute_all")), desc
+        return quiet, desc
     if QUIET_ENV[0] and QUIET_ENV[1]:
         start, end, utc = int(QUIET_ENV[0]), int(QUIET_ENV[1]), time.gmtime(now)
         quiet = (utc.tm_hour >= start or utc.tm_hour < end) if start > end else (start <= utc.tm_hour < end)
-        return quiet, False, "%02d:00-%02d:00 UTC (environment), now %02d:%02d UTC" % (
+        return quiet, "%02d:00-%02d:00 UTC (environment), now %02d:%02d UTC" % (
             start, end, utc.tm_hour, utc.tm_min)
-    return False, False, "no quiet hours set"
+    return False, "no quiet hours set"
 
 
 def queue_add(text, nid=""):
@@ -948,15 +964,21 @@ def main():
     # out to be, and at the latest the `--flush` litellm-usage-push runs on every host each 15 minutes.
     # Inside quiet hours nothing flushes: a critical notice that goes through goes alone, it does not
     # drag the night's backlog along with it.
-    hushed, mute_all, hushed_desc = quiet_status(settings)
+    hushed, hushed_desc = quiet_status(settings)
     if not hushed:
         flush_queue(token, chats, quiet)
     if flush_only:
         return 0
 
-    if not self_test and not no_hold and recent(text, subject):
+    # A critical notice has its own rule instead of the two above: it is held back only by its incident's
+    # hour (critical_due), never by the repeat counter that would hide the first two of a new outage.
+    critical = severity == "critical" and not self_test
+    if critical and not critical_due(dedup):
+        say(quiet, "held: this incident already reached the chat less than %d min ago" % (CRITICAL_EVERY // 60))
+        return finish("held", "a critical notice for this incident went out less than %d min ago" % (CRITICAL_EVERY // 60))
+    if not critical and not self_test and not no_hold and recent(text, subject):
         return finish("duplicate", "the same text went out less than %d min ago" % (REPEAT_AFTER // 60))
-    if not self_test and not urgent and not no_hold:
+    if not critical and not self_test and not urgent and not no_hold:
         go, prefix = hold_kind(text, subject)
         if not go:
             say(quiet, "held: this kind of failure has been reported before and has not repeated "
@@ -965,11 +987,11 @@ def main():
                           % (REPEAT_N, REPEAT_WINDOW // 3600))       # counted, not paged - see hold_kind()
         text = prefix + text
 
-    if hushed and not self_test and (severity != "critical" or mute_all):
+    if hushed and not self_test and not critical:
         waiting = queue_add(text, nid)
         say(quiet, "queued (quiet hours %s) - %d message(s) waiting for the digest" % (hushed_desc, waiting))
-        return finish("queued", "quiet hours %s%s" % (hushed_desc, ", mute everything" if mute_all else ""))
-    if hushed and severity == "critical" and not self_test:
+        return finish("queued", "quiet hours %s" % hushed_desc)
+    if hushed and critical:
         say(quiet, "critical: sent inside quiet hours (%s)" % hushed_desc)
 
     sent = 0
@@ -985,6 +1007,8 @@ def main():
             if self_test:
                 print("  chat #%d delivered" % number)
     if sent:
+        if critical:
+            critical_sent(dedup)
         say(quiet and not self_test, "telegram: sent to %s, message id(s) %s"
             % (how, ", ".join(str(m) for m in DELIVERED)))
         return finish("sent", how)'''

NEW = {}


def split_diff(text):
    """{repo path: [hunk, ...]} where a hunk is [(op, line), ...], from a `git diff`."""
    files, hunks, hunk = {}, None, None
    for line in text.strip("\n").split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line == "":
            hunk.append((" ", ""))
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """The patched text; exits on a context that is not found exactly once."""
    lines = src.split("\n")
    for hunk in hunks:
        old, new = sides(hunk)
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file is not the one this was written against): %r"
                     % (path, len(where), old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text, executable):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there (a new file has none)."""
    tmp = real + ".tmp-" + SLUG
    os.makedirs(os.path.dirname(real), exist_ok=True)
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if os.path.exists(real):
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        shutil.copymode(real, tmp)
    else:
        os.chmod(tmp, 0o755 if executable else 0o644)
    os.replace(tmp, real)


def systemd(root):
    if root:
        return
    for cmd in UNITS:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        print("%s: %s" % (" ".join(cmd), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))


def rollback(root, apply):
    for _repo, live, before, _after, _py in FILES:
        real = root + live
        backup = real + ".bak-" + SLUG
        if before is None:
            what = "remove the file this script created" if os.path.exists(real) else "not there: nothing to undo"
        else:
            what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and before is None and os.path.exists(real):
            os.unlink(real)
        elif apply and before is not None and os.path.exists(backup):
            shutil.copy2(backup, real)
    if apply:
        systemd(root)
        print("\nRolled back.")
    else:
        print("\n(nothing was changed: add --apply)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, live, before, after, is_python in FILES:
        real = root + live
        exists = os.path.exists(real)
        if before is None and not exists:
            new = NEW[repo]
            if md5_text(new) != after:
                drift.append("%s: the embedded file has md5 %s, not the repo's %s" % (repo, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new, is_python))
                print("%s: a new file" % real)
            continue
        if not exists:
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif before is None or have != before:
            drift.append("%s: md5 %s is neither the file this was written against (%s) nor the installed file (%s)"
                         % (real, have, before or "absent", after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new, is_python))
                print("%s: md5 %s as expected" % (real, have))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new, is_python in plan:
        if not args.apply:
            print("%s: would be written" % real)
        else:
            write(real, new, is_python)
            print("%s: written (first backup %s.bak-%s, if it existed)" % (real, real, SLUG))
    if args.apply:
        if any(real.endswith((".timer", ".service")) for real, _new, _py in plan):
            systemd(root)
        print(STEPS)
    else:
        print("\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
