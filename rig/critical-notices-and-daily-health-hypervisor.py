#!/usr/bin/env python3
"""Critical notices ignore the category mute and the quiet hours; the daily health snapshot (the hypervisor, serv1).

On 2026-10-03 the thin pool reached 100% and VM 105 hung; on 2026-10-04 109's root disk hit 100% (every canvas room call failed with ENOSPC), the pool reached
91.5% and the nightly backup of 109 failed with 'CT is locked (fstrim)' - and the notice for it was logged 'not sent - muted', because the owner had switched the
infra category off. rig-notify's severity `critical` now ignores the category mute and the quiet hours (and the repeat counter); it is limited to one notice per
incident key per hour. The emitters give it: a guest or host root filesystem at 95%, the thin pool at 90% (rig-storage-guard), ENOSPC in the agent-canvas log
(canvas-watch), the gateway failing its readiness for more than 5 minutes (rig-gateway-watch), a failed or stale nightly backup (rig-backup-notify). The
settings registry drops `quiet_mute_all` ("mute everything, critical too"), which contradicted this. The daily health snapshot is rig-health-daily (serv1).

Host: hypervisor. Files:
  /usr/local/bin/rig-notify
  /usr/local/bin/rig-storage-guard
  /usr/local/bin/rig-backup-notify
  /usr/local/bin/rig-gateway-watch
  /usr/local/bin/rig-health-daily  (new)
  /etc/systemd/system/rig-health-daily.service  (new)
  /etc/systemd/system/rig-health-daily.timer  (new)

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
    ("devtools-stacks/host-scripts/rig-storage-guard", "/usr/local/bin/rig-storage-guard", "b8830578318321261ffdadcb00459f5d", "4ac4488f9f8ed2373fa5514379ca313e", True),
    ("devtools-stacks/host-scripts/rig-backup-notify", "/usr/local/bin/rig-backup-notify", "222b14aac90d6ddd748a96bb402370b2", "181b717006dbb7ed74e006f8e760de3b", True),
    ("devtools-stacks/host-scripts/rig-gateway-watch", "/usr/local/bin/rig-gateway-watch", "430f244ff2b0024bd5e52fbbefd45075", "2f98e600561aecf2fb5956f680c6fd58", True),
    ("devtools-stacks/host-scripts/rig-health-daily", "/usr/local/bin/rig-health-daily", None, "43cc15bf2b06b1f3913f2b7f0095ff65", True),
    ("devtools-stacks/host-scripts/rig-health-daily.service", "/etc/systemd/system/rig-health-daily.service", None, "2e401db6cb912dbbd72635a0a69a8459", False),
    ("devtools-stacks/host-scripts/rig-health-daily.timer", "/etc/systemd/system/rig-health-daily.timer", None, "fb928d178243aae3cbc96cb73d58c534", False),
]
UNITS = (("systemctl", "daemon-reload",), ("systemctl", "enable", "--now", "rig-health-daily.timer",),)         # (systemctl argv, ...) run after an --apply that wrote a unit file, only on the real host

STEPS = """
Installed. Now:
  1. rig-storage-guard            (silent when every number is under its limit; a critical line per resource at 95% / 90% otherwise)
  2. systemctl list-timers rig-health-daily.timer           (23:55 UTC daily)
  3. the baseline, once, by hand:  rig-health-daily --day 2026-10-04     (prints the Ukrainian summary and files the line in CT 109;
     rig-health-daily --dry-run first prints the record and writes nothing)
  4. rig-gateway-watch now pages only after 5 minutes of failing readiness; its state file gains `since` (older files are read as before)
Rollback:  python3 this.py --rollback --apply
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/rig-backup-notify b/devtools-stacks/host-scripts/rig-backup-notify
index c19eee4..87c5d47 100755
--- a/devtools-stacks/host-scripts/rig-backup-notify
+++ b/devtools-stacks/host-scripts/rig-backup-notify
@@ -52,14 +52,13 @@ SOURCE = "rig-backup-notify"
 VZDUMP_LOG_DIR = "/var/log/vzdump"
 
 
-def notify(text, urgent=True):
+def notify(text, kind):
     """CT 104 first (records the notice as host `hypervisor`, has the Telegram token); serv1's own
     rig-notify (notices file only, no Telegram here) if that fails - same fallback as
     rig-notify-unit-failed, the pattern every host-resident guard on serv1 already uses."""
-    flag = "--urgent" if urgent else "--quiet"
     try:
         rc = subprocess.call(["timeout", "60", "pct", "exec", GATEWAY_CT, "--",
-                               RIG_NOTIFY, flag, "--source", SOURCE, text])
+                               RIG_NOTIFY, "--severity", "critical", "--kind", kind, "--source", SOURCE, text])
     except OSError:
         rc = 127
     if rc in (0, 3):          # 3: recorded in CT 104, its Telegram leg itself failed - still recorded
@@ -67,7 +66,7 @@ def notify(text, urgent=True):
     if not os.path.exists(RIG_NOTIFY):
         return rc
     try:
-        return subprocess.call([RIG_NOTIFY, flag, "--source", SOURCE,
+        return subprocess.call([RIG_NOTIFY, "--severity", "critical", "--kind", kind, "--source", SOURCE,
                                  text + " [recorded on the hypervisor: CT 104 rig-notify exited %d]" % rc])
     except OSError:
         return rc
@@ -105,10 +104,10 @@ def hook(argv):
         detail = guest_log_tail(vmid)
         if detail:
             text += ": %s" % detail
-        notify(text)
+        notify(text, "backup:" + vmid)
         return 0
     if phase == "job-abort":
-        notify("nightly rig backup: the job on %s aborted before every guest finished" % host)
+        notify("nightly rig backup: the job on %s aborted before every guest finished" % host, "backup:job")
         return 0
     # job-init, job-start, job-end, backup-start, backup-end, log-end, pre-stop, pre-restart,
     # post-restart: routine or successful - nothing to say.
@@ -146,7 +145,7 @@ def check_stale(argv):
         return 0
     text = ("nightly rig backup: no archive under %gh old for: %s"
             % (opts.max_age_hours, "; ".join(stale)))
-    notify(text)
+    notify(text, "backup-stale")
     if not opts.quiet:
         print(text)
     return 1
diff --git a/devtools-stacks/host-scripts/rig-gateway-watch b/devtools-stacks/host-scripts/rig-gateway-watch
index ea3a9de..38aa84a 100755
--- a/devtools-stacks/host-scripts/rig-gateway-watch
+++ b/devtools-stacks/host-scripts/rig-gateway-watch
@@ -7,7 +7,8 @@ because `rig-notify`, which lives inside the gateway, cannot report a gateway th
 for its existence: the host rebooted, 104 had `onboot: 0`, and the fleet had no models for 1 h 43 min
 before a human noticed.
 
-Reports only on a change of state, so silence means healthy.
+Silence means healthy. A gateway that stays down for DOWN_AFTER seconds is a critical notice (one per hour
+while it lasts, rig-notify's own limit); the recovery is told once.
 """
 import io
 import json
@@ -22,6 +23,7 @@ GATEWAY = "104"
 BRIDGE = "109"                      # keeps running independently: its .env holds the chat and the token
 STATE = "/var/lib/rig-gateway-watch/state.json"
 READINESS = "http://127.0.0.1:4000/health/readiness"
+DOWN_AFTER = 300                    # seconds of failing readiness before it is worth a page
 
 
 def run(*command, **kwargs):
@@ -38,12 +40,13 @@ def telegram(text, critical=True):
     rig-panel-2026-09-24: this used to read the bridge's token and post to EVERY paired chat itself - so
     the owner got a gateway-down alert twice, and with no token it printed "nobody to tell" and the alert
     was gone. rig-notify in CT 109 records it in the notices file the panel reads, then sends it to the one
-    destination the panel names. Critical, so quiet hours do not hold it back (unless the owner chose
-    "mute everything"). If CT 109 keeps nothing, this host's own rig-notify records it, and
+    destination the panel names. Critical, so neither a muted category nor quiet hours hold it back.
+    If CT 109 keeps nothing, this host's own rig-notify records it, and
     litellm-usage-push carries that file to the panel.
     """
     argv = [NOTIFY_BIN, "--urgent", "--source", "rig-gateway-watch",
-            "--severity", "critical" if critical else "warning"]
+            "--severity", "critical" if critical else "warning",
+            "--kind", "gateway-down" if critical else "gateway-up"]
     why = ""
     try:
         rc = run("pct", "exec", BRIDGE, "--", *(argv + [text]), timeout=90).returncode
@@ -75,10 +78,16 @@ def remember(data):
     os.replace(STATE + ".tmp", STATE)
 
 
+def down_since(was, now):
+    """When this outage began: the first failing run's time, kept across runs."""
+    return now if was.get("healthy", True) else int(was.get("since") or was.get("when") or now)
+
+
 def main():
     was = state()
     healthy_before = bool(was.get("healthy", True))
     notes = []
+    began = time.time()
 
     status = (run("pct", "status", GATEWAY).stdout or "").strip()
     if "running" not in status:
@@ -87,10 +96,11 @@ def main():
         if started.returncode:
             healthy = False
             notes.append("`pct start` failed: %s" % (started.stderr or "").strip()[:120])
-            if healthy_before:
-                telegram("the LLM gateway (CT %s) is down and could not be started: %s"
-                         % (GATEWAY, "; ".join(notes)))
-            remember({"healthy": False, "when": int(time.time()), "why": "; ".join(notes)})
+            since = down_since(was, began)
+            if time.time() - since >= DOWN_AFTER:
+                telegram("the LLM gateway (CT %s) has been down for %d min and could not be started: %s"
+                         % (GATEWAY, (time.time() - since) // 60, "; ".join(notes)))
+            remember({"healthy": False, "when": int(time.time()), "since": int(since), "why": "; ".join(notes)})
             return 1
         time.sleep(40)
 
@@ -107,12 +117,14 @@ def main():
         notes.append("after a restart of litellm it answered %s" % (code or "nothing"))
 
     healthy = code == "200"
-    if healthy and not healthy_before:
+    if healthy and not healthy_before and began - down_since(was, began) >= DOWN_AFTER:
         telegram("the LLM gateway is answering again (%s)" % ("; ".join(notes) or "no detail"), critical=False)
-    elif not healthy and healthy_before:
-        telegram("the LLM gateway is not answering: %s" % ("; ".join(notes) or "no detail"))
+    since = down_since(was, began)
+    if not healthy and time.time() - since >= DOWN_AFTER:
+        telegram("the LLM gateway has not answered for %d min: %s" % ((time.time() - since) // 60,
+                                                                      "; ".join(notes) or "no detail"))
 
-    remember({"healthy": healthy, "when": int(time.time()), "why": "; ".join(notes)})
+    remember({"healthy": healthy, "when": int(time.time()), "since": int(since), "why": "; ".join(notes)})
     print("gateway %s%s" % ("healthy" if healthy else "DOWN",
                             (" - " + "; ".join(notes)) if notes else ""))
     return 0 if healthy else 1
diff --git a/devtools-stacks/host-scripts/rig-storage-guard b/devtools-stacks/host-scripts/rig-storage-guard
index 7ba5001..0a896a4 100644
--- a/devtools-stacks/host-scripts/rig-storage-guard
+++ b/devtools-stacks/host-scripts/rig-storage-guard
@@ -23,7 +23,10 @@ by hand)
 
 Says nothing when every number is under its limit. One warn notice (rig-notify --severity warning,
 not the action tier rig-backup-notify's own failure/staleness notices already carry - a threshold
-crossed is a warning to look soon, not a guest currently unprotected) naming every problem found, sent
+crossed is a warning to look soon, not a guest currently unprotected) naming every problem found. A thin
+pool at DATA_CRIT or a root filesystem at FS_CRIT is not a warning: it is one critical notice of its own per
+resource (rig-notify --severity critical, which no muted category or quiet hour holds back, once an hour
+per --kind), sent
 the same way every host-resident guard on serv1 already does: CT 104 first (Telegram, records host
 `hypervisor`), this host's own rig-notify as a fallback.
 
@@ -44,6 +47,8 @@ SOURCE = "rig-storage-guard"
 DATA_LIMIT = 80.0
 META_LIMIT = 60.0
 FS_LIMIT = 85.0
+DATA_CRIT = 90.0          # pool data at or above this, or a root filesystem at FS_CRIT, is critical
+FS_CRIT = 95.0
 SLOT_GUEST = "109"        # the guest whose test slots (rig-test-env, slotenv) are capped
 SLOT_TOOL = "/usr/local/bin/rig-test-env"
 
@@ -56,14 +61,14 @@ def run(cmd, timeout=30):
         return 1, "", str(error)
 
 
-def notify(text, severity="warning"):
+def notify(text, severity="warning", kind="storage-threshold"):
     """CT 104 first (records the notice as host `hypervisor`, has the Telegram token); serv1's own
     rig-notify (notices file only, no Telegram here) if that fails - same fallback rig-backup-notify's
     own notify() and rig-notify-unit-failed already use."""
     try:
         rc = subprocess.call(["timeout", "60", "pct", "exec", GATEWAY_CT, "--", RIG_NOTIFY,
                                "--severity", severity, "--source", SOURCE,
-                               "--kind", "storage-threshold", text])
+                               "--kind", kind, text])
     except OSError:
         rc = 127
     if rc in (0, 3):          # 3: recorded in CT 104, its Telegram leg itself failed - still recorded
@@ -72,7 +77,7 @@ def notify(text, severity="warning"):
         return rc
     try:
         return subprocess.call([RIG_NOTIFY, "--severity", severity, "--source", SOURCE,
-                                 "--kind", "storage-threshold",
+                                 "--kind", kind,
                                  text + " [recorded on the hypervisor: CT %s rig-notify exited %d]"
                                  % (GATEWAY_CT, rc)])
     except OSError:
@@ -168,36 +173,45 @@ def slot_usage():
     return "test slots on %s take %.1f GB of their %.0f GB cap (%d slots)" % (SLOT_GUEST, used / 1e9, cap / 1e9, count)
 
 
+def over(problems, text, value, limit, crit, key):
+    """Add one problem as (sentence, incident key), the key set only when the value is critical."""
+    if value >= crit:
+        problems.append(("%s (critical from %.0f%%)" % (text % value, crit), key))
+    elif value > limit:
+        problems.append(("%s (limit %.0f%%)" % (text % value, limit), ""))
+
+
 def collect(guest_ids, pool, backup_mount):
-    """The list of problem sentences - empty when every threshold is ok."""
+    """The problems as (sentence, incident key) - empty when every threshold is ok; the key is "" for a
+    warning and names the resource for a critical one."""
     problems = []
     data_pct, meta_pct, err = thin_pool_percent(pool)
     if err:
-        problems.append("could not read thin pool %s: %s" % (pool, err))
+        problems.append(("could not read thin pool %s: %s" % (pool, err), ""))
     else:
-        if data_pct is not None and data_pct > DATA_LIMIT:
-            problems.append("thin pool %s data %.1f%% (limit %.0f%%)" % (pool, data_pct, DATA_LIMIT))
+        if data_pct is not None:
+            over(problems, "thin pool %s data %%.1f%%%%" % pool, data_pct, DATA_LIMIT, DATA_CRIT, "pool")
         if meta_pct is not None and meta_pct > META_LIMIT:
-            problems.append("thin pool %s metadata %.1f%% (limit %.0f%%)" % (pool, meta_pct, META_LIMIT))
+            problems.append(("thin pool %s metadata %.1f%% (limit %.0f%%)" % (pool, meta_pct, META_LIMIT), ""))
     root_pct, err = df_percent("/")
     if err:
-        problems.append("could not read serv1 root filesystem: %s" % err)
-    elif root_pct > FS_LIMIT:
-        problems.append("serv1 root filesystem %.0f%% (limit %.0f%%)" % (root_pct, FS_LIMIT))
+        problems.append(("could not read serv1 root filesystem: %s" % err, ""))
+    else:
+        over(problems, "serv1 root filesystem %.0f%%", root_pct, FS_LIMIT, FS_CRIT, "serv1-root")
     backup_pct, err = df_percent(backup_mount)
     if err:
-        problems.append("could not read backup storage %s: %s" % (backup_mount, err))
+        problems.append(("could not read backup storage %s: %s" % (backup_mount, err), ""))
     elif backup_pct > FS_LIMIT:
-        problems.append("backup storage %s %.0f%% (limit %.0f%%)" % (backup_mount, backup_pct, FS_LIMIT))
+        problems.append(("backup storage %s %.0f%% (limit %.0f%%)" % (backup_mount, backup_pct, FS_LIMIT), ""))
     slots = slot_usage()
     if slots:
-        problems.append(slots)
+        problems.append((slots, ""))
     for vmid in guest_ids:
         pct_used, _err = guest_root_percent(vmid)
         if pct_used is None:
             continue                       # not running / unknown - nothing to warn about here
-        if pct_used > FS_LIMIT:
-            problems.append("guest %s root filesystem %.0f%% (limit %.0f%%)" % (vmid, pct_used, FS_LIMIT))
+        over(problems, "guest %s root filesystem %%.0f%%%%" % vmid, pct_used, FS_LIMIT, FS_CRIT,
+             "guest-" + vmid)
     return problems
 
 
@@ -215,13 +229,16 @@ def main(argv=None):
             print("rig-storage-guard: every threshold ok (pool %s, backup %s, guests %s)"
                   % (opts.pool, opts.backup_mount, ", ".join(guest_ids)))
         return 0
-    text = "rig storage thresholds: " + "; ".join(problems)
-    # 90%+ on the pool is minutes from every guest taking write errors: critical, which a muted
-    # category does not silence (rig-notify panel_leg).
-    data, _meta, _err = thin_pool_percent(opts.pool)
-    notify(text, "critical" if (data is not None and data >= 90) else "warning")
+    # A full pool or root filesystem is minutes from write errors everywhere: each is its own critical
+    # notice, which a muted category and quiet hours do not hold back (rig-notify, once an hour per kind).
+    for text, key in problems:
+        if key:
+            notify(text, "critical", "storage-critical:" + key)
+    warnings = [text for text, key in problems if not key]
+    if warnings:
+        notify("rig storage thresholds: " + "; ".join(warnings))
     if not opts.quiet:
-        print(text)
+        print("rig storage thresholds: " + "; ".join(text for text, _key in problems))
     return 1
 
 
diff --git a/devtools-stacks/litellm/rig-notify b/devtools-stacks/litellm/rig-notify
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

NEW = {
    "devtools-stacks/host-scripts/rig-health-daily": r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One line a day of how the rig is doing, to compare one day with the next.

Runs on the hypervisor, the one place that reaches every number: the gateway (CT 104) has the stall log and the
usage snapshot, the devtools host (CT 109) has the rooms, the autodispatch journal, the git trees and the slots,
and the thin pool is serv1's own. Every number comes from a reader that already exists; this program only asks
and adds up:

    merges per project     git log --merges by the merge identity, over the trees under PROJECTS_ROOT
    rooms                  /api/dash/rooms (opened, finished, errored, stuck) and the roomburn ledger (empty)
    gateway                `llm-stats --stall 24`: caller-visible 429 share, lane_wait gave up
    model calls, tokens    /etc/litellm/usage.json, the file model-usage-json writes (day totals), per merge
    autodispatch           the rig-autodispatch journal: ticks, dispatched, refusals by reason
    disk                   109's root, the thin pool, the test slots (`rig-test-env usage --json`)

and appends ONE JSON line per day to /var/lib/rig/health-daily.jsonl in CT 109 (a second run the same day replaces
that day's line). `summary` in the line is the short Ukrainian text the Now page's «За добу» fold shows. A source
that cannot be read is named in `missing` and its numbers are null - an unknown is never written as zero.

    rig-health-daily [--day YYYY-MM-DD] [--dry-run]
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import time

PANEL_CT = "109"
GATEWAY_CT = "104"
OUT = "/var/lib/rig/health-daily.jsonl"
KEEP_DAYS = 400
WINDOW = 86400
PROJECTS_ROOT = "/mnt/mega"
BURN = "/opt/stacks/studio-bridge/data/run-snapshots/room-burn.jsonl"
USAGE = "/etc/litellm/usage.json"
ROOMS_URL = "http://127.0.0.1:8099/api/dash/rooms"
POOL = "pve/data"
MERGE_IDENT = "agent@local"                  # what rigcore.merge.finish commits a merge as

# `<project>\t<merges in the window>` per git tree, one level or two under the root (libs/@foundation).
MERGES_SH = ('cd "%s" || exit 1; for g in */.git */*/.git; do [ -e "$g" ] || continue; p=${g%%/.git}; '
             'printf "%%s\\t%%s\\n" "$p" "$(git -C "$p" log --merges --author=%s --since="24 hours ago" '
             '--format=%%h 2>/dev/null | wc -l)"; done' % (PROJECTS_ROOT, MERGE_IDENT))


# ───────────────────────────── readers: ask, never decide ─────────────────────────────

def run(argv, timeout=120, stdin=None):
    """(returncode, stdout); a command that cannot run is rc 1 with no output - unknown, not zero."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, input=stdin)
        return done.returncode, done.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def ct(vmid, *argv, timeout=120, stdin=None):
    return run(["pct", "exec", vmid, "--"] + list(argv), timeout=timeout, stdin=stdin)


def gather():
    """{name: text or None} - every source's raw output; None when it could not be read."""
    asked = {
        "merges": lambda: ct(PANEL_CT, "sh", "-c", MERGES_SH, timeout=300),
        "rooms": lambda: ct(PANEL_CT, "curl", "-s", "-m", "90", ROOMS_URL, timeout=120),
        "burn": lambda: ct(PANEL_CT, "cat", BURN),
        "stall": lambda: ct(GATEWAY_CT, "/usr/local/bin/llm-stats", "--stall", "24", timeout=300),
        "usage": lambda: ct(GATEWAY_CT, "cat", USAGE),
        "journal": lambda: ct(PANEL_CT, "journalctl", "-u", "rig-autodispatch", "--since", "-24h", "--no-pager",
                              "-o", "cat", timeout=300),
        "root": lambda: ct(PANEL_CT, "df", "-P", "/"),
        "slots": lambda: ct(PANEL_CT, "/usr/local/bin/rig-test-env", "usage", "--json"),
        "pool": lambda: run(["lvs", "--noheadings", "-o", "lv_name,data_percent", POOL.split("/")[0]]),
    }
    out = {}
    for name, ask in asked.items():
        rc, text = ask()
        out[name] = text if rc == 0 and text.strip() else None
    return out


# ───────────────────────────── parsers: text in, numbers out ─────────────────────────────

def parse_merges(text):
    found = {}
    for line in (text or "").splitlines():
        project, _tab, count = line.partition("\t")
        if project and count.strip().isdigit() and int(count):
            found[project] = int(count)
    return found


def _epoch(stamp):
    try:
        return datetime.datetime.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return 0.0


def parse_rooms(text, now):
    """Rooms the panel lists (its newest 40): opened = created in the window; finished, errored and stuck = in that
    state and last touched in it."""
    try:
        rows = json.loads(text).get("rows") or []
    except (ValueError, AttributeError):
        return None
    out = {"listed": len(rows), "opened": 0, "finished": 0, "errored": 0, "stuck": 0}
    for row in rows:
        if _epoch(row.get("created")) >= now - WINDOW:
            out["opened"] += 1
        if _epoch(row.get("updated")) >= now - WINDOW:
            key = {"finished": "finished", "error": "errored", "stuck": "stuck"}.get(str(row.get("status")))
            if key:
                out[key] += 1
    return out


def parse_burn(text, now):
    """Empty rooms in the window, from the roomburn ledger (rigcore.common.roomburn)."""
    empty = 0
    for line in (text or "").splitlines():
        try:
            entry = json.loads(line)
            empty += entry.get("event") == "empty" and float(entry["at"]) >= now - WINDOW
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return empty


STALL_ROW = re.compile(r"^\d{4}-\d\d-\d\dT\d\d\s+(\d+)\s+(\d+)\s+(?:no lines|[\d.]+%)\s+(\d+)\s+(\d+)\s")


def parse_stall(text):
    """Posts, 429s, lane_wait waited and gave up, summed over the hourly rows of `llm-stats --stall`."""
    sums, rows = [0, 0, 0, 0], 0
    for line in (text or "").splitlines():
        found = STALL_ROW.match(line)
        if found:
            rows += 1
            sums = [a + int(b) for a, b in zip(sums, found.groups())]
    if not rows:
        return None
    posts, bad, waited, gave = sums
    return {"posts": posts, "answered_429": bad, "share_429": round(100.0 * bad / posts, 1) if posts else None,
            "lane_waited": waited, "lane_gave_up": gave}


def parse_usage(text):
    try:
        totals = json.loads(text)["day"]["totals"]
        return {key: int(totals[key]) for key in ("calls", "failed", "tok_in", "tok_out")}
    except (ValueError, KeyError, TypeError):
        return None


def fold_reason(sentence):
    """A refusal sentence without its numbers, ids and detail, so the same reason counts as one."""
    sentence = re.sub(r"\b[0-9a-f]{8}\b", "ID", sentence)
    sentence = re.sub(r"\d+(\.\d+)?", "N", sentence)
    return re.split(r" - | \(|: ", sentence)[0].strip()[:80]


def parse_dispatch(text):
    """Ticks (a `mode:` line each), dispatched, idle, and each tick's FIRST refusal by folded reason."""
    out = {"ticks": 0, "dispatched": 0, "idle": 0, "refused": {}}
    refused_this_tick = False
    for line in (text or "").splitlines():
        if line.startswith("mode: "):
            out["ticks"] += 1
            refused_this_tick = False
        elif line.startswith("dispatched: room"):
            out["dispatched"] += 1
        elif line.startswith("nothing to dispatch"):
            out["idle"] += 1
        elif line.startswith("refusing: ") and not refused_this_tick:
            refused_this_tick = True
            reason = fold_reason(line[len("refusing: "):])
            out["refused"][reason] = out["refused"].get(reason, 0) + 1
    return out if out["ticks"] else None


def parse_percent(text, name=None):
    """A percentage from `df -P` (last line, `Capacity`) or from `lvs` (the row named `name`)."""
    try:
        if name:
            row = next(line.split() for line in text.splitlines() if line.split()[:1] == [name])
            return float(row[1])
        return float(text.strip().splitlines()[-1].split()[4].rstrip("%"))
    except (StopIteration, ValueError, IndexError, AttributeError):
        return None


def parse_slots(text):
    try:
        found = json.loads(text)
        return {"slots_gb": round(found["used_bytes"] / 1e9, 1), "slots_cap_gb": round(found["cap_bytes"] / 1e9, 1),
                "slots": int(found["slots"])}
    except (ValueError, KeyError, TypeError):
        return None


# ───────────────────────────── the record and its Ukrainian summary ─────────────────────────────

def per(total, merges):
    return round(total / merges) if merges and total is not None else None


def compute(raw, now, day):
    """The day's record from `gather()`'s output. Pure: no host, no clock but `now`."""
    merges = parse_merges(raw.get("merges")) if raw.get("merges") is not None else None
    merged = sum(merges.values()) if merges is not None else None
    usage = parse_usage(raw["usage"]) if raw.get("usage") else None
    slots = (parse_slots(raw["slots"]) if raw.get("slots") else None) or {}
    rooms = parse_rooms(raw["rooms"], now) if raw.get("rooms") else None
    if rooms is not None and raw.get("burn") is not None:
        rooms["empty"] = parse_burn(raw["burn"], now)
    parsed = {"stall": parse_stall(raw.get("stall")), "dispatch": parse_dispatch(raw.get("journal"))}
    record = {
        "v": 1, "day": day, "at": int(now),
        "merges": merges, "merges_total": merged,
        "rooms": rooms,
        "gateway": parsed["stall"],
        "model": None if usage is None else dict(
            usage, calls_per_merge=per(usage["calls"], merged),
            tokens_per_merge=per(usage["tok_in"] + usage["tok_out"], merged)),
        "dispatch": parsed["dispatch"],
        "disk": {"root_109_pct": parse_percent(raw.get("root")) if raw.get("root") else None,
                 "pool_pct": parse_percent(raw["pool"], name=POOL.split("/")[1]) if raw.get("pool") else None,
                 "slots_gb": slots.get("slots_gb"), "slots_cap_gb": slots.get("slots_cap_gb")},
    }
    record["missing"] = sorted(name for name, value in (
        ("merges", merges), ("rooms", rooms), ("gateway", parsed["stall"]), ("model", usage),
        ("dispatch", parsed["dispatch"]), ("root_109", record["disk"]["root_109_pct"]),
        ("pool", record["disk"]["pool_pct"]), ("slots", slots.get("slots_gb"))) if value is None)
    record["summary"] = summary(record)
    return record


def _n(value, unit=""):
    return "немає даних" if value is None else "%s%s" % (value, unit)


def _big(value):
    if value is None:
        return "?"
    return "%.1f млн" % (value / 1e6) if value >= 1e6 else str(value)


def summary(record):
    """A few short Ukrainian lines: what the day was, in the same order as the record."""
    lines = []
    merges = record["merges"]
    if merges is None:
        lines.append("Злиття: немає даних")
    else:
        lines.append("Злито: %d%s" % (record["merges_total"], " (%s)" % ", ".join(
            "%s %d" % (name, merges[name]) for name in sorted(merges)) if merges else ""))
    rooms = record["rooms"]
    if rooms is not None:
        lines.append("Кімнати: відкрито %d, завершено %d, з помилкою %d, застрягло %d, порожніх %s" % (
            rooms["opened"], rooms["finished"], rooms["errored"], rooms["stuck"], _n(rooms.get("empty"))))
    gateway = record["gateway"]
    if gateway is not None:
        lines.append("Шлюз: відмов 429 для викликів %s (%d із %d), lane_wait здався %d разів" % (
            _n(gateway["share_429"], "%"), gateway["answered_429"], gateway["posts"], gateway["lane_gave_up"]))
    model = record["model"]
    if model is not None:
        lines.append("Моделі: викликів %d, токенів %s на вході і %s на виході; на одне злиття: %s викликів, %s токенів"
                     % (model["calls"], _big(model["tok_in"]), _big(model["tok_out"]), _n(model["calls_per_merge"]),
                        _n(model["tokens_per_merge"])))
    dispatch = record["dispatch"]
    if dispatch is not None:
        top = sorted(dispatch["refused"].items(), key=lambda pair: -pair[1])[:3]
        lines.append("Автозапуск: тиків %d, запущено %d, відмов %d%s" % (
            dispatch["ticks"], dispatch["dispatched"], sum(dispatch["refused"].values()),
            " (%s)" % "; ".join("%s: %d" % pair for pair in top) if top else ""))
    disk = record["disk"]
    lines.append("Диск: корінь 109 — %s, пул — %s, слоти — %s" % (
        _n(disk["root_109_pct"], "%"), _n(disk["pool_pct"], "%"),
        "немає даних" if disk["slots_gb"] is None else "%s ГБ із %s" % (disk["slots_gb"], disk["slots_cap_gb"])))
    if record["missing"]:
        lines.append("Не прочиталось: " + ", ".join(record["missing"]))
    return lines


# ───────────────────────────── the file ─────────────────────────────

def merge_log(existing, record, keep=KEEP_DAYS):
    """The file's text with this day's line put in the place of any line for the same day, oldest first."""
    kept = {}
    for line in (existing or "").splitlines():
        try:
            entry = json.loads(line)
            kept[str(entry["day"])] = line
        except (ValueError, KeyError, TypeError):
            continue
    kept[record["day"]] = json.dumps(record, ensure_ascii=False, sort_keys=True)
    return "".join(kept[day] + "\n" for day in sorted(kept)[-keep:])


WRITE_SH = 'mkdir -p "$(dirname "$1")" && cat > "$1.tmp" && mv "$1.tmp" "$1"'


def write(record):
    """Put the record in the file inside CT 109; (ok, what)."""
    rc, existing = ct(PANEL_CT, "cat", OUT)
    existing = existing if rc == 0 else ""
    text = merge_log(existing, record)
    rc, _out = ct(PANEL_CT, "sh", "-c", WRITE_SH, "sh", OUT, stdin=text)
    return rc == 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--day", help="the date the line is filed under (default: today, UTC)")
    ap.add_argument("--dry-run", action="store_true", help="print the line, write nothing")
    opts = ap.parse_args(argv)
    now = time.time()
    day = opts.day or datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d")
    record = compute(gather(), now, day)
    print("\n".join(record["summary"]))
    if opts.dry_run:
        print(json.dumps(record, ensure_ascii=False, sort_keys=True))
        return 0
    if not write(record):
        print("rig-health-daily: could not write %s in CT %s" % (OUT, PANEL_CT), file=sys.stderr)
        return 1
    print("recorded %s in CT %s: %s" % (day, PANEL_CT, OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
''',
    "devtools-stacks/host-scripts/rig-health-daily.service": r'''[Unit]
Description=One line of rig health a day, to compare one day with the next (/var/lib/rig/health-daily.jsonl on 109)
OnFailure=rig-notify@%n.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-health-daily
TimeoutStartSec=900
''',
    "devtools-stacks/host-scripts/rig-health-daily.timer": r'''[Unit]
Description=Daily rig health snapshot, filed under the UTC date it ends on

[Timer]
OnCalendar=*-*-* 23:55:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
''',
}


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
