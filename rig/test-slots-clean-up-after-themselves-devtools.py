#!/usr/bin/env python3
"""Test slots clean up after themselves (LXC 109, plus the hypervisor's storage guard). `rig-test-env` and its library `slotenv.py` gain a `remove`
verb, a sweep (`gc`: slots idle past `tests.slot_ttl_hours`, then the least recently used past `tests.slots_max_gb`, never a slot a run holds) that every
run does first, a refusal to start under 10 GB free, and a `usage` verb. `rig-worktree-gc.service` runs `rig-test-env gc` before its own sweep and its
timer goes from daily to hourly: one cleanup unit, not two. On 2026-10-04 at about 23:20, 88 slots left by one day of runs (20 GB) filled the 69 GB
root disk of 109 and every room call failed with ENOSPC.

Files, by --host:
  devtools (default; run on 109)   /usr/local/lib/slotenv.py, /usr/local/bin/rig-test-env, the rig-worktree-gc service and timer
  hypervisor (run on serv1)        /usr/local/bin/rig-storage-guard (one line when the slots take more than half their cap)

A file is touched only when its live md5 is exactly the 'from' md5 (measured on the host on 2026-10-05; for slotenv.py, the unit files and the guard it is
origin/main at BASE; for rig-test-env it is the live file, which lacks only the tier "1b" choice origin/main has); the 'to' md5 means "already
installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is written. A
first backup `.bak-slot-gc` is kept beside each file; --rollback restores them. Writes only with --apply.

A slot a run holds (its lock file is held for the whole run) is never removed, so the slots another agent is working in right now
(`free-llm-rig__refactor`, `refactor-t1`) survive this install and every sweep after it while that agent's run is going. Between runs a slot is
protected only by its last-use stamp: one idle longer than the TTL (2 h) goes. This script itself deletes nothing and starts no sweep; look first with
`rig-test-env gc --dry-run` after the install.

Usage:  python3 this.py [--host devtools|hypervisor] [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import subprocess
import sys

SLUG = "slot-gc"
BASE = "3fb26ce"
# host -> [(repo path, live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change, python?)], in install order:
# the library before the tool that calls it.
FILES = {
    "devtools": [
        ("devtools-stacks/app-host-scripts/slotenv.py", "/usr/local/lib/slotenv.py", "a903001e1e122ca1d3edadf47d05096c", "0f884232876d769a06ab0950d9b2a1fa", True),
        ("devtools-stacks/app-host-scripts/rig-test-env", "/usr/local/bin/rig-test-env", "33e6e1c905c9301164ea0df508c0241c", "e4c830e1ce3b816eb2bd95b33257ab44", True),
        ("devtools-stacks/host-scripts/rig-worktree-gc.service", "/etc/systemd/system/rig-worktree-gc.service", "242a64a8bcb94a0e78dad43d22841622", "b1544c3d91c99d0924c35566f79d1370", False),
        ("devtools-stacks/host-scripts/rig-worktree-gc.timer", "/etc/systemd/system/rig-worktree-gc.timer", "f3d51a72f08c8246fa16c6899717fe50", "712e905971b1fb900aa09ff1753c8af9", False),
    ],
    "hypervisor": [
        ("devtools-stacks/host-scripts/rig-storage-guard", "/usr/local/bin/rig-storage-guard", "b833a09b0b9777ab5471b4a172905f88", "b8830578318321261ffdadcb00459f5d", True),
    ],
}

STEPS = """
Installed. Now:
  1. rig-test-env usage --json ; rig-test-env gc --dry-run      (what the slots take, and what the next sweep would remove: check the slots you
     still need are not on the list - a slot idle past the TTL is, one a run holds never is)
  2. systemctl list-timers rig-worktree-gc.timer                 (hourly; the next sweep runs `rig-test-env gc`, then the .worktrees pass)
  3. the settings `tests.slot_ttl_hours` / `tests.slots_max_gb` take effect on 109 only once the rig-core install carries them
     (devtools-stacks/rig-core/install --ref <sha>); until then the constants 2 h / 8 GB apply
  4. on serv1: python3 this.py --host hypervisor --apply, then `rig-storage-guard` (a line appears only above half the cap)
Rollback:  python3 this.py --rollback --apply   (restores each file's backup, then reloads systemd and restarts the timer)
"""
ROLLBACK_STEPS = """
Rolled back: the slots are no longer swept by themselves, the timer is daily again. A slotenv.py older than the tool is fine (the old tool needs
nothing new from it).
"""

DIFF = r'''diff --git a/devtools-stacks/app-host-scripts/slotenv.py b/devtools-stacks/app-host-scripts/slotenv.py
index e131ed5..0ae10f9 100644
--- a/devtools-stacks/app-host-scripts/slotenv.py
+++ b/devtools-stacks/app-host-scripts/slotenv.py
@@ -19,7 +19,9 @@ CLI (also used as `python3 slotenv.py <subcommand> ...` from bash, e.g. sk-run):
   slotenv.py create <project> <key> [--branch REF] [--worktree PATH]   # --worktree wraps, never copies
   slotenv.py load <project> <key> --from-bundle                        # git bundle/tar on stdin
   slotenv.py reset <project> <key> [--full]
-  slotenv.py gc [--days N] [--dry-run]
+  slotenv.py remove <project> <key>                  # delete one slot and everything registered for it
+  slotenv.py gc [--days N] [--dry-run]               # idle past the TTL, then least recently used past the cap
+  slotenv.py usage [--json]                          # what the slots take against the cap
   slotenv.py reset-all [--yes]
   slotenv.py status [--json]
   slotenv.py port alloc <project> <key>
@@ -63,7 +65,9 @@ _DEFAULTS = {
     "SLOTENV_SKRUN_HEAVY_LOCK": "/var/lock/sk-heavy.lock",
     "SLOTENV_PORT_LOW": "20000",
     "SLOTENV_PORT_HIGH": "20999",
-    "SLOTENV_GC_DAYS": "14",
+    # Where the rig's own package lives on a host that has it: the TTL and the cap below are owner settings
+    # (`tests.slot_ttl_hours`, `tests.slots_max_gb`) when `rigcore.common.settings` can be imported from here.
+    "SLOTENV_RIGCORE": "/usr/local/lib/free-llm",
     "SLOTENV_LOCK_TIMEOUT": "900",
     "SLOTENV_QUEUE_TIMEOUT": "900",
 }
@@ -111,8 +115,30 @@ def heavy_jobs():
     return max(1, int(conf("SLOTENV_HEAVY_JOBS")))
 
 
-def gc_days():
-    return int(conf("SLOTENV_GC_DAYS"))
+# What an idle slot costs is measured: 88 slots left by one day of test runs were 20 GB and filled a 69 GB root disk
+# (2026-10-04, every room call on the host failed with ENOSPC). These are the values used when the registry is not
+# importable; the registry's default for each key is the same number.
+SLOT_TTL_HOURS = 2
+SLOTS_MAX_GB = 8
+MIN_FREE_GB = 10
+
+
+def setting(key, fallback):
+    """`key` from the settings registry when it can be imported here, else `fallback`: slotenv is copied to hosts
+    that have no rigcore, and a registry that does not know the key yet (an older rigcore) is the same case."""
+    rigcore = conf("SLOTENV_RIGCORE")
+    if rigcore and os.path.isdir(rigcore) and rigcore not in sys.path:
+        sys.path.append(rigcore)
+    try:
+        from rigcore.common import settings
+        return settings.get(key)
+    except Exception:  # noqa: BLE001 - no package, no key, no store: the constant
+        return fallback
+
+
+def slot_limits():
+    """(TTL in hours, cap in GB) in force."""
+    return setting("tests.slot_ttl_hours", SLOT_TTL_HOURS), setting("tests.slots_max_gb", SLOTS_MAX_GB)
 
 
 def lock_timeout():
@@ -723,25 +749,83 @@ def _git_worktree_owner(path):
     return os.path.dirname(common)  # the repo root, one level above its .git
 
 
-def reset_slot(project, key, full=False):
-    d = slot_dir(project, key)
-    if full:
-        real = os.path.realpath(d) if os.path.islink(d) else d
-        if os.path.isdir(real):
+class SlotBusy(RuntimeError):
+    """A run holds the slot's lock right now."""
+
+
+def _slot_path(name):
+    """The directory of slot `name` under the slots root, or ValueError for anything that is not a slot's own name:
+    a path, a parent reference, a hidden bookkeeping directory. Nothing outside the root is ever deleted."""
+    root = os.path.realpath(slots_root())
+    if not name or name != os.path.basename(name) or name in (".", "..") or name.startswith("."):
+        raise ValueError("%r is not a slot name under %s" % (name, root))
+    path = os.path.join(root, name)
+    if os.path.dirname(os.path.abspath(path)) != root:
+        raise ValueError("%r is outside %s" % (name, root))
+    return path
+
+
+def _slot_lock_file(name):
+    return os.path.join(os.path.realpath(slots_root()), ".locks", name + ".lock")
+
+
+def _try_lock(name):
+    """An open fd holding the slot's lock, or None when a run has it. The lock file is made when missing."""
+    path = _slot_lock_file(name)
+    _ensure_dir(os.path.dirname(path))
+    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
+    try:
+        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
+    except BlockingIOError:
+        os.close(fd)
+        return None
+    return fd
+
+
+def remove_slot(name):
+    """Delete slot `name` and everything registered for it: its git worktree and branch, its port, its lock file,
+    and the directory itself (never across a mount). A slot that is a link to somebody's tree loses the link, not
+    the tree. Raises SlotBusy, deleting nothing, when a run holds the slot; the lock is held for the whole delete,
+    so a run cannot start in a half-deleted slot."""
+    path = _slot_path(name)
+    fd = _try_lock(name)
+    if fd is None:
+        raise SlotBusy("slot %s is in use right now" % name)
+    try:
+        if os.path.islink(path):
+            os.unlink(path)
+        elif os.path.isdir(path):
             # The recorded canonical repo is the fallback: a slot whose worktree admin entry is already
             # broken cannot answer `rev-parse` itself (measured 2026-09-30), and its branch would stay.
-            owner = _git_worktree_owner(real) or read_meta(project, key).get("canonical")
+            try:
+                with open(os.path.join(path, ".slotenv-meta.json")) as fh:
+                    canonical = json.load(fh).get("canonical")
+            except (OSError, ValueError):
+                canonical = None
+            owner = _git_worktree_owner(path) or canonical
             if owner and os.path.isdir(owner):
-                subprocess.run(["git", "-C", owner, "worktree", "remove", "--force", "--force", real],
-                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
-                subprocess.run(["git", "-C", owner, "branch", "-D", "slot/%s" % slot_name(project, key)],
-                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
-        if os.path.islink(d):
-            os.unlink(d)
-        elif os.path.isdir(d):
-            shutil.rmtree(d, ignore_errors=True)
-        # No write_meta here: the slot directory (which holds the meta file) is gone, and a full reset
-        # means exactly that - nothing survives, not even the record of when it was last used.
+                subprocess.run(["git", "-C", owner, "worktree", "remove", "--force", "--force", path],
+                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
+                subprocess.run(["git", "-C", owner, "branch", "-D", "slot/%s" % name],
+                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
+            subprocess.run(["rm", "-rf", "--one-file-system", path], stdout=subprocess.DEVNULL,
+                           stderr=subprocess.DEVNULL)
+            if os.path.isdir(path):
+                raise RuntimeError("could not remove %s" % path)
+        elif os.path.lexists(path):
+            os.remove(path)
+        for leftover in (os.path.join(_port_dir(), name), _slot_lock_file(name)):
+            with contextlib.suppress(OSError):
+                os.remove(leftover)
+    finally:
+        os.close(fd)
+
+
+def reset_slot(project, key, full=False):
+    d = slot_dir(project, key)
+    if full:
+        # Nothing survives, not even the record of when it was last used.
+        remove_slot(slot_name(project, key))
         return
     real = os.path.realpath(d) if os.path.islink(d) else d
     if os.path.isdir(os.path.join(real, ".git")):
@@ -750,44 +834,100 @@ def reset_slot(project, key, full=False):
     write_meta(project, key, kind="reset")
 
 
-def gc(days=None, dry_run=False):
-    days = gc_days() if days is None else days
-    cutoff = _now() - days * 86400
-    removed = []
+def _lock_held(name):
+    if not os.path.exists(_slot_lock_file(name)):
+        return False
+    fd = _try_lock(name)
+    if fd is None:
+        return True
+    os.close(fd)
+    return False
+
+
+def slot_rows(now=None):
+    """One row per slot: when it was last used (the stamp every run touches, else the directory's mtime), what it
+    weighs, whether a run holds it right now."""
     root = slots_root()
     if not os.path.isdir(root):
-        return removed
+        return []
+    now = _now() if now is None else now
+    rows = []
     for name in sorted(os.listdir(root)):
         if name.startswith("."):
             continue
         path = os.path.join(root, name)
-        meta_path = os.path.join(path, ".slotenv-meta.json") if not os.path.islink(path) else None
-        last_used = None
-        if meta_path and os.path.exists(meta_path):
+        used = None
+        if not os.path.islink(path):
             try:
-                with open(meta_path) as fh:
-                    last_used = json.load(fh).get("last_used")
+                with open(os.path.join(path, ".slotenv-meta.json")) as fh:
+                    used = json.load(fh).get("last_used")
             except (OSError, ValueError):
                 pass
-        if last_used is None:
+        if used is None:
             try:
-                last_used = os.path.getmtime(path)
+                used = os.lstat(path).st_mtime
             except OSError:
-                last_used = 0
-        if last_used < cutoff:
-            removed.append(name)
+                used = 0
+        rows.append({"name": name, "used": used, "idle_s": now - used, "busy": _lock_held(name),
+                     "bytes": 0 if os.path.islink(path) else _dir_size(path)})
+    return rows
+
+
+def gc(ttl_hours=None, max_gb=None, dry_run=False, now=None):
+    """Remove the slots idle past `ttl_hours`, then the least recently used ones until what is left fits in
+    `max_gb`. Returns [(name, why)]. A slot a run holds is never touched, whatever its age or size; the lock is
+    taken per slot for the delete itself, so one that starts between the look and the delete is still safe.
+    Both limits default to the owner's settings (`slot_limits`)."""
+    ttl, cap = slot_limits()
+    ttl = ttl if ttl_hours is None else ttl_hours
+    cap = cap if max_gb is None else max_gb
+    removed = []
+
+    def drop(row, why):
+        if row["busy"]:
+            return False
+        try:
             if not dry_run:
-                if "__" in name:
-                    project, key = name.split("__", 1)
-                    try:
-                        reset_slot(project, key, full=True)
-                        continue
-                    except (OSError, subprocess.SubprocessError):
-                        pass
-                _rm_any(path)
+                remove_slot(row["name"])
+        except SlotBusy:
+            return False
+        removed.append((row["name"], why))
+        return True
+
+    rows = sorted(slot_rows(now), key=lambda row: row["used"])           # least recently used first
+    kept = [row for row in rows if not (row["idle_s"] > ttl * 3600 and drop(row, "idle %dh" % (row["idle_s"] // 3600)))]
+    total = sum(row["bytes"] for row in kept)
+    for row in kept:
+        if total <= cap * 1e9:
+            break
+        if drop(row, "over the %s GB cap" % cap):
+            total -= row["bytes"]
+    root = slots_root()
+    for name in os.listdir(root) if os.path.isdir(root) and not dry_run else ():
+        # a bundle `load` was cut off in the middle of: temp files are slot-registered leftovers too
+        if name.startswith(".tmp-") and (now or _now()) - os.lstat(os.path.join(root, name)).st_mtime > 3600:
+            _rm_any(os.path.join(root, name))
     return removed
 
 
+def usage():
+    """(bytes the slots take, the cap in bytes, how many slots)."""
+    rows = slot_rows()
+    return sum(row["bytes"] for row in rows), slot_limits()[1] * 1e9, len(rows)
+
+
+def ensure_free_space(min_gb=MIN_FREE_GB):
+    """Refuse (RuntimeError) when the disk under the slots has less than `min_gb` free: a full root disk stops every
+    room on the host, which costs far more than one refused test."""
+    root = slots_root()
+    os.makedirs(root, exist_ok=True)
+    free = shutil.disk_usage(root).free
+    if free < min_gb * 1e9:
+        raise RuntimeError("only %.1f GB free under %s (need %s GB): not starting a test. "
+                           "`rig-test-env gc` frees idle slots, `rig-test-env status` lists them"
+                           % (free / 1e9, root, min_gb))
+
+
 def _rm_any(path):
     if os.path.islink(path):
         os.unlink(path)
@@ -803,19 +943,17 @@ def reset_all(confirm=False):
     root, cache = slots_root(), cache_root()
     if os.path.isdir(root):
         for name in os.listdir(root):
-            # Every actual slot (not slotenv's own bookkeeping dirs: .locks, .heavy, .ports) is routed
-            # through reset_slot(full=True), not a bare rmtree: a branch-worktree slot
-            # (create_from_branch) leaves a `git worktree` registration and a `slot/<name>` branch behind
-            # that a plain directory delete does not touch, and the next `create_from_branch` for the
-            # same name then fails with "already used by worktree" (measured 2026-09-30).
-            if not name.startswith(".") and "__" in name:
-                project, key = name.split("__", 1)
+            # A slot goes through remove_slot, not a bare rmtree: a branch-worktree slot leaves a `git
+            # worktree` registration and a `slot/<name>` branch behind that a plain delete does not touch,
+            # and the next `create_from_branch` for the same name then fails with "already used by worktree"
+            # (measured 2026-09-30). A slot a run holds stays, and is said so.
+            if not name.startswith("."):
                 try:
-                    reset_slot(project, key, full=True)
-                    continue
-                except (OSError, subprocess.SubprocessError):
-                    pass
-            _rm_any(os.path.join(root, name))
+                    remove_slot(name)
+                except SlotBusy as busy:
+                    print("kept: %s" % busy, file=sys.stderr)
+            elif name.startswith(".tmp-"):
+                _rm_any(os.path.join(root, name))
     if os.path.isdir(cache):
         for name in os.listdir(cache):
             _rm_any(os.path.join(cache, name))
@@ -886,7 +1024,7 @@ def status():
 # --------------------------------------------------------------------------------------------------
 # CLI
 
-LIFECYCLE_VERBS = ("status", "reset", "gc", "reset-all")
+LIFECYCLE_VERBS = ("status", "reset", "remove", "gc", "usage", "reset-all")
 
 
 def cache_versions():
@@ -899,13 +1037,44 @@ def cache_versions():
     return out
 
 
+def _gc_cli(days, dry_run):
+    ttl, cap = slot_limits()
+    removed = gc(ttl_hours=None if days is None else days * 24, dry_run=dry_run)
+    for name, why in removed:
+        print("%s %s (%s)" % ("would remove" if dry_run else "removed", name, why))
+    if not removed:
+        print("nothing idle past %s h, and the slots fit in %s GB" % (ttl if days is None else days * 24, cap))
+    return 0
+
+
+def _usage_cli(as_json):
+    used, cap, count = usage()
+    if as_json:
+        print(json.dumps({"used_bytes": int(used), "cap_bytes": int(cap), "slots": count}))
+    else:
+        print("%d slot(s) take %.1f GB of the %.0f GB cap" % (count, used / 1e9, cap / 1e9))
+    return 0
+
+
+def _remove_cli(project, key):
+    try:
+        remove_slot(slot_name(project, key))
+    except SlotBusy as busy:
+        print("slotenv: %s" % busy, file=sys.stderr)
+        return 3
+    print("removed: " + slot_name(project, key))
+    return 0
+
+
 def lifecycle_main(argv, default_project=None):
-    """Shared by proj-test and rig-test-env: `status`, `reset`, `gc`, `reset-all`.
+    """Shared by proj-test and rig-test-env: `status`, `reset`, `remove`, `gc`, `usage`, `reset-all`.
 
       status [--project P] [--json]
       reset  [PROJECT] --slot KEY [--full]     (default_project when PROJECT is omitted)
       reset  --all [--yes]                     same as reset-all: every slot AND every cache
-      gc     [--days N] [--dry-run]
+      remove [PROJECT] --slot KEY              delete the slot and everything registered for it (refused while a run holds it)
+      gc     [--days N] [--dry-run]            idle past the TTL, then least recently used past the cap
+      usage  [--json]                          what the slots take against the cap
     """
     p = argparse.ArgumentParser(prog=argv[0])
     p.add_argument("verb", choices=LIFECYCLE_VERBS)
@@ -938,12 +1107,9 @@ def lifecycle_main(argv, default_project=None):
         print("caches: " + ", ".join("%s %d entries %sM" % (k, v["entries"], v["mb"]) for k, v in st["caches"].items()))
         return 0
     if a.verb == "gc":
-        removed = gc(days=a.days, dry_run=a.dry_run)
-        for n in removed:
-            print(("would remove " if a.dry_run else "removed ") + n)
-        if not removed:
-            print("nothing idle past %d day(s)" % (a.days if a.days is not None else gc_days()))
-        return 0
+        return _gc_cli(a.days, a.dry_run)
+    if a.verb == "usage":
+        return _usage_cli(a.json)
     if a.verb == "reset-all" or (a.verb == "reset" and a.all):
         if not a.yes:
             print("reset --all wipes every slot and every shared cache; pass --yes", file=sys.stderr)
@@ -955,6 +1121,8 @@ def lifecycle_main(argv, default_project=None):
     if not project or not a.slot:
         print("reset needs --slot KEY (and a PROJECT unless this front-end has a default), or --all", file=sys.stderr)
         return 2
+    if a.verb == "remove":
+        return _remove_cli(project, a.slot)
     reset_slot(project, a.slot, full=a.full)
     print("reset%s: %s" % (" --full" if a.full else " (clean head, caches kept)", slot_name(project, a.slot)))
     return 0
@@ -988,11 +1156,15 @@ def _cmd_reset(a):
 
 
 def _cmd_gc(a):
-    removed = gc(days=a.days, dry_run=a.dry_run)
-    for name in removed:
-        print(("would remove " if a.dry_run else "removed ") + name)
-    if not removed:
-        print("nothing idle past %d day(s)" % (a.days if a.days is not None else gc_days()))
+    _gc_cli(a.days, a.dry_run)
+
+
+def _cmd_remove(a):
+    sys.exit(_remove_cli(a.project, a.key))
+
+
+def _cmd_usage(a):
+    _usage_cli(a.json)
 
 
 def _cmd_reset_all(a):
@@ -1080,6 +1252,10 @@ def main(argv=None):
     s = sub.add_parser("gc"); s.add_argument("--days", type=int, default=None)
     s.add_argument("--dry-run", action="store_true"); s.set_defaults(fn=_cmd_gc)
 
+    s = sub.add_parser("remove"); s.add_argument("project"); s.add_argument("key"); s.set_defaults(fn=_cmd_remove)
+
+    s = sub.add_parser("usage"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=_cmd_usage)
+
     s = sub.add_parser("reset-all"); s.add_argument("--yes", action="store_true"); s.set_defaults(fn=_cmd_reset_all)
 
     s = sub.add_parser("status"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=_cmd_status)
diff --git a/.scratch/live-rte b/devtools-stacks/app-host-scripts/rig-test-env
index 20b324f..b9ee628 100644
--- a/.scratch/live-rte
+++ b/devtools-stacks/app-host-scripts/rig-test-env
@@ -15,6 +15,10 @@ Code reaches the slot by:
   (neither)           reuse the slot if it already exists (a second call against the same key resumes
                       the same checkout - this is the "warm" path the timing proof measures).
 
+Every run first frees what earlier runs left (slots idle past `tests.slot_ttl_hours`, then the least recently
+used past `tests.slots_max_gb`; never one a run holds) and refuses to start with under 10 GB free on the disk. The same
+sweep is `rig-test-env gc`, which rig-worktree-gc.service runs each hour; `remove --slot K` deletes one slot.
+
 Tier 4 is never implied by `all` - same rule as `rig/run-tests` itself: it is a live, read-only smoke
 test against production and is run by name only.
 """
@@ -53,20 +57,26 @@ def _cache_env(slot_dir):
 
 
 def run(tier, key, branch, do_load, json_out):
-    if do_load:
-        data = sys.stdin.buffer.read()
-        slot_dir = slotenv.load_from_stdin_bundle(PROJECT, key, data)
-    elif not os.path.exists(slotenv.slot_dir(PROJECT, key)) and not os.path.islink(slotenv.slot_dir(PROJECT, key)):
-        slot_dir = slotenv.create_from_branch(PROJECT, key, CANONICAL, branch or "main")
-    else:
-        slot_dir = slotenv.slot_dir(PROJECT, key)
-        slotenv.write_meta(PROJECT, key)
-
-    real_slot = os.path.realpath(slot_dir) if os.path.islink(slot_dir) else slot_dir
-    env = _cache_env(real_slot)
-
     t0 = time.time()
+    # The slot's lock is held for the whole run, loading included: it is what tells the collector this slot is in
+    # use, so no sweep (ours or the timer's) can delete it under the run.
     with slotenv.slot_lock(PROJECT, key, why="rig-test-env %s" % tier):
+        # Cleanup never depends on the caller: every run first frees what the others left, then refuses to start
+        # on a disk too full to take it (a full root disk stops every room on this host).
+        for name, why in slotenv.gc():
+            print("rig-test-env: removed idle slot %s (%s)" % (name, why), file=sys.stderr)
+        slotenv.ensure_free_space()
+        if do_load:
+            data = sys.stdin.buffer.read()
+            slot_dir = slotenv.load_from_stdin_bundle(PROJECT, key, data)
+        elif not os.path.exists(slotenv.slot_dir(PROJECT, key)) and not os.path.islink(slotenv.slot_dir(PROJECT, key)):
+            slot_dir = slotenv.create_from_branch(PROJECT, key, CANONICAL, branch or "main")
+        else:
+            slot_dir = slotenv.slot_dir(PROJECT, key)
+            slotenv.write_meta(PROJECT, key)
+
+        real_slot = os.path.realpath(slot_dir) if os.path.islink(slot_dir) else slot_dir
+        env = _cache_env(real_slot)
         mode = "x" if tier == "all" else "s"
         ticket = slotenv.heavy_acquire("rig-test-env:%s" % tier, mode=mode)
         try:
@@ -77,6 +87,7 @@ def run(tier, key, branch, do_load, json_out):
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
         finally:
             slotenv.heavy_release(ticket)
+        slotenv.write_meta(PROJECT, key)       # the stamp the TTL and the cap read: a run just ended
     dt = time.time() - t0
 
     result = {"tier": tier, "slot": slotenv.slot_name(PROJECT, key), "rc": got.returncode, "seconds": round(dt, 1)}
@@ -92,16 +103,20 @@ def run(tier, key, branch, do_load, json_out):
 def main(argv=None):
     args = list(sys.argv[1:] if argv is None else argv)
     if args and args[0] in slotenv.LIFECYCLE_VERBS:
-        # rig-test-env status | reset --slot K [--full] | reset --all --yes | gc [--days N]
+        # rig-test-env status | reset --slot K [--full] | remove --slot K | gc [--days N] | usage | reset --all --yes
         sys.exit(slotenv.lifecycle_main(["rig-test-env"] + args, default_project=PROJECT))
     p = argparse.ArgumentParser(prog="rig-test-env")
-    p.add_argument("tier", choices=["1", "2", "3", "4", "all"])
+    p.add_argument("tier", choices=["1", "1b", "2", "3", "4", "all"])
     p.add_argument("--slot", required=True, dest="key")
     p.add_argument("--branch")
     p.add_argument("--load", action="store_true")
     p.add_argument("--json", action="store_true")
     a = p.parse_args(argv)
-    sys.exit(run(a.tier, a.key, a.branch, a.load, a.json))
+    try:
+        sys.exit(run(a.tier, a.key, a.branch, a.load, a.json))
+    except (RuntimeError, TimeoutError) as exc:      # a refused start (disk too full, slot busy), not a crash
+        print("rig-test-env: %s" % exc, file=sys.stderr)
+        sys.exit(3)
 
 
 if __name__ == "__main__":
diff --git a/devtools-stacks/host-scripts/rig-storage-guard b/devtools-stacks/host-scripts/rig-storage-guard
index 3704fbe..7ba5001 100644
--- a/devtools-stacks/host-scripts/rig-storage-guard
+++ b/devtools-stacks/host-scripts/rig-storage-guard
@@ -44,6 +44,8 @@ SOURCE = "rig-storage-guard"
 DATA_LIMIT = 80.0
 META_LIMIT = 60.0
 FS_LIMIT = 85.0
+SLOT_GUEST = "109"        # the guest whose test slots (rig-test-env, slotenv) are capped
+SLOT_TOOL = "/usr/local/bin/rig-test-env"
 
 
 def run(cmd, timeout=30):
@@ -152,6 +154,20 @@ def guest_root_percent(vmid):
     return _parse_df_percent(str(data.get("out-data") or ""), "guest %s" % vmid)
 
 
+def slot_usage():
+    """One sentence when the test slots on 109 take more than half their cap, else "": the cap is what keeps them
+    from filling the root disk (2026-10-04: 88 slots, 20 GB, every room call failed), so half of it is the early word."""
+    rc, out, _err = run(["pct", "exec", SLOT_GUEST, "--", SLOT_TOOL, "usage", "--json"])
+    try:
+        found = json.loads(out)
+        used, cap, count = found["used_bytes"], found["cap_bytes"], found["slots"]
+    except (ValueError, KeyError, TypeError):
+        return ""                      # no tool or a stopped guest: not a reading, not a problem
+    if rc or used * 2 <= cap:
+        return ""
+    return "test slots on %s take %.1f GB of their %.0f GB cap (%d slots)" % (SLOT_GUEST, used / 1e9, cap / 1e9, count)
+
+
 def collect(guest_ids, pool, backup_mount):
     """The list of problem sentences - empty when every threshold is ok."""
     problems = []
@@ -173,6 +189,9 @@ def collect(guest_ids, pool, backup_mount):
         problems.append("could not read backup storage %s: %s" % (backup_mount, err))
     elif backup_pct > FS_LIMIT:
         problems.append("backup storage %s %.0f%% (limit %.0f%%)" % (backup_mount, backup_pct, FS_LIMIT))
+    slots = slot_usage()
+    if slots:
+        problems.append(slots)
     for vmid in guest_ids:
         pct_used, _err = guest_root_percent(vmid)
         if pct_used is None:
diff --git a/devtools-stacks/host-scripts/rig-worktree-gc.service b/devtools-stacks/host-scripts/rig-worktree-gc.service
index db42475..41a1e86 100644
--- a/devtools-stacks/host-scripts/rig-worktree-gc.service
+++ b/devtools-stacks/host-scripts/rig-worktree-gc.service
@@ -1,5 +1,5 @@
 [Unit]
-Description=Sweep merged/deleted/abandoned .worktrees directories (docs/TASKS/done/rig-bridge-2026-09-28-...)
+Description=Hourly cleanup of what finished work leaves on this host: merged/deleted/abandoned .worktrees directories (docs/TASKS/done/rig-bridge-2026-09-28-...) and idle test slots
 # The trees live under the NFS-mounted project tree; without it this run finds nothing to scan and
 # a canvas read for a real room's state would be meaningless too.
 After=network-online.target
@@ -7,6 +7,10 @@ Wants=network-online.target
 
 [Service]
 Type=oneshot
+# Test slots first, and `-` so neither a failure here nor the tree sweep's exit code (1 when the NFS is not
+# mounted) stops the other: a full root disk takes the canvas down for every room, whatever happened to NFS.
+# Slots a run holds are never removed (rig-test-env gc, slotenv.gc).
+ExecStartPre=-/usr/local/bin/rig-test-env gc
 ExecStart=/usr/local/bin/rig-worktree-gc --apply
 # A removal over NFS can take minutes (a2553a3: measured up to ten); a whole run scanning dozens of
 # directories gets a generous ceiling rather than being cut off mid-sweep.
diff --git a/devtools-stacks/host-scripts/rig-worktree-gc.timer b/devtools-stacks/host-scripts/rig-worktree-gc.timer
index 5ed108e..269273f 100644
--- a/devtools-stacks/host-scripts/rig-worktree-gc.timer
+++ b/devtools-stacks/host-scripts/rig-worktree-gc.timer
@@ -1,9 +1,9 @@
 [Unit]
-Description=Daily sweep of merged/deleted/abandoned .worktrees directories
+Description=Hourly cleanup of merged/deleted/abandoned .worktrees directories and idle test slots
 
 [Timer]
-OnCalendar=*-*-* 04:20
-RandomizedDelaySec=15min
+OnCalendar=hourly
+RandomizedDelaySec=5min
 Persistent=true
 
 [Install]'''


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


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(real, backup)
    shutil.copymode(real, tmp)
    os.replace(tmp, real)


def systemd(root):
    """Reload systemd and restart the timer so the new schedule is the one in force; only on the real host."""
    if root:
        return
    for cmd in (("systemctl", "daemon-reload"), ("systemctl", "enable", "rig-worktree-gc.timer"),
                ("systemctl", "restart", "rig-worktree-gc.timer")):
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        print("%s: %s" % (" ".join(cmd), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))


def rollback(root, files, apply):
    for _repo, live, _before, _after, _py in files:
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    if apply:
        if any(live.endswith((".timer", ".service")) for _r, live, _b, _a, _p in files):
            systemd(root)
        print(ROLLBACK_STEPS)
    else:
        print("\n(nothing was changed: add --apply)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=sorted(FILES), default="devtools")
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root, files = args.root, FILES[args.host]
    if args.rollback:
        return rollback(root, files, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, live, before, after, is_python in files:
        real = root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have != before:
            drift.append("%s: md5 %s is neither the file this was written against (%s) nor the installed file (%s)" % (real, have, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s as expected" % (real, have))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    if args.apply:
        if any(real.endswith((".timer", ".service")) for real, _new in plan):
            systemd(root)
        print(STEPS)
    else:
        print("\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
