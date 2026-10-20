#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install the catcher for a growing Prisma engine, and make an OOM-kill of the proxy say its name.

Task: rig-model-2026-09-22-a-prisma-engine-grew-to-six-gigabytes-in-ten-minutes-and-nobody-knows-why.

MEASURED, not assumed (gateway LXC 104, systemd 257.13, 2026-09-23 00:11):
  a transient `oomtest-eat.service` with MemoryMax=40M, MemorySwapMax=0, Restart=always, RestartSec=3,
  StartLimitBurst=3 and OnFailure=oomtest-mark@%n.service allocated 8 MB chunks. Journal, every cycle:
  "A process of this unit has been killed by the OOM killer" -> "Failed with result 'oom-kill'" ->
  "Triggering OnFailure= dependencies" -> "Scheduled restart job". The mark unit ran 4 times for 3 OOM
  cycles + the final start-limit failure. So on this systemd, OnFailure= DOES fire on an OOM-kill that
  Restart=always absorbs - the existing 50-notify-on-failure.conf path is the right one. What it sent
  was the problem: the last six journal lines of litellm.service, which are uvicorn access lines
  carrying `api_key=<hash>` in the query string, with nothing saying "oom-kill". Also measured: a later
  drop-in cannot reset OnFailure= with an empty assignment (it stays additive), so the fix goes into the
  one template every rig unit already uses rather than a second, parallel notifier.

Installs (from the staging dir given as argv[1], default /tmp/prisma-catcher):
  /usr/local/bin/litellm-engine-watch                     the sampler (see its docstring)
  /etc/systemd/system/litellm-engine-watch.service        its loop, enabled and started
  /etc/default/litellm-engine-watch                       threshold etc., only if absent
  /usr/local/bin/rig-unit-failed                          the OnFailure message: Result, count, redaction
  /etc/systemd/system/rig-notify@.service                 now calls rig-unit-failed %i

Never restarts litellm.service; asserts its MainPID is unchanged afterwards.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "a-prisma-engine-is-photographed-while-it-grows"
STAGE = sys.argv[1] if len(sys.argv) > 1 else "/tmp/prisma-catcher"

FILES = [
    ("litellm-engine-watch", "/usr/local/bin/litellm-engine-watch", 0o755, "python"),
    ("rig-unit-failed", "/usr/local/bin/rig-unit-failed", 0o755, "python"),
    ("litellm-engine-watch.service", "/etc/systemd/system/litellm-engine-watch.service", 0o644, "unit"),
    ("rig-notify@.service", "/etc/systemd/system/rig-notify@.service", 0o644, "unit"),
]
TEMPLATE = "/etc/systemd/system/rig-notify@.service"
OLD_TEMPLATE_ANCHOR = "ExecStart=/bin/sh -c '/usr/local/bin/rig-notify \"%i failed on $(hostname)"
NEW_TEMPLATE_ANCHOR = "ExecStart=/usr/local/bin/rig-unit-failed %i"
MEMORY_DROPIN = "/etc/systemd/system/litellm.service.d/92-memory-max.conf"
DEFAULTS = "/etc/default/litellm-engine-watch"
DEFAULTS_BODY = """# litellm-engine-watch - see /usr/local/bin/litellm-engine-watch.
# 1024 MB: 30x the engine's measured normal RSS (~34 MB), about half of what it can reach before
# litellm.service's MemoryMax=3G kills the proxy (the proxy itself holds ~850 MB).
LITELLM_ENGINE_WATCH_MB=1024
LITELLM_ENGINE_WATCH_INTERVAL=5
LITELLM_ENGINE_WATCH_SNAP_EVERY=15
LITELLM_ENGINE_WATCH_NOTIFY=1
"""


def die(msg):
    sys.exit("FAIL: " + msg)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def sh(*argv):
    return subprocess.run(argv, capture_output=True, text=True)


def show(unit, prop):
    return sh("systemctl", "show", unit, "-p", prop, "--value").stdout.strip()


def check_syntax(src, kind):
    text = open(src, encoding="utf-8").read()
    if kind == "python":
        ast.parse(text)
    elif "[Service]" not in text or "ExecStart=" not in text:
        die("%s does not look like a service unit" % src)


def install(src, dst, mode):
    if os.path.exists(dst) and md5(dst) == md5(src):
        print("  = %s already current" % dst)
        return False
    if os.path.exists(dst):
        bak = dst + ".bak-" + SLUG
        if not os.path.exists(bak):
            shutil.copy2(dst, bak)
            print("  backup %s" % bak)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dst), prefix="." + os.path.basename(dst) + ".")
    with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
        out.write(inp.read())
        out.flush()
        os.fsync(out.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, dst)
    print("  + %s md5 %s" % (dst, md5(dst)))
    return True


def main():
    # anchors: this is the gateway, as measured
    for name, _dst, _mode, kind in FILES:
        src = os.path.join(STAGE, name)
        if not os.path.isfile(src):
            die("staged file missing: %s" % src)
        check_syntax(src, kind)
    if not os.path.isfile(MEMORY_DROPIN) or "MemoryMax=3G" not in open(MEMORY_DROPIN).read():
        die("anchor miss: %s with MemoryMax=3G - is this the gateway?" % MEMORY_DROPIN)
    template = open(TEMPLATE).read() if os.path.exists(TEMPLATE) else ""
    if OLD_TEMPLATE_ANCHOR not in template and NEW_TEMPLATE_ANCHOR not in template:
        die("anchor miss: %s carries neither the old inline sh nor rig-unit-failed" % TEMPLATE)
    if "rig-notify@litellm.service.service" not in show("litellm.service", "OnFailure"):
        die("anchor miss: litellm.service has no OnFailure=rig-notify@litellm.service.service")
    if not os.access("/usr/local/bin/rig-notify", os.X_OK):
        die("anchor miss: /usr/local/bin/rig-notify is not executable")
    main_pid = show("litellm.service", "MainPID")

    for name, dst, mode, _kind in FILES:
        install(os.path.join(STAGE, name), dst, mode)
    if not os.path.exists(DEFAULTS):
        with open(DEFAULTS + ".tmp", "w") as fh:
            fh.write(DEFAULTS_BODY)
        os.chmod(DEFAULTS + ".tmp", 0o644)
        os.replace(DEFAULTS + ".tmp", DEFAULTS)
        print("  + %s" % DEFAULTS)

    if sh("systemctl", "daemon-reload").returncode:
        die("daemon-reload failed")
    sh("systemctl", "enable", "litellm-engine-watch.service")
    done = sh("systemctl", "restart", "litellm-engine-watch.service")   # the watcher, never the proxy
    if done.returncode:
        die("litellm-engine-watch did not start: %s" % done.stderr.strip())

    # post-install assertions
    for name, dst, mode, _kind in FILES:
        if md5(dst) != md5(os.path.join(STAGE, name)):
            die("md5 mismatch after install: %s" % dst)
        if (os.stat(dst).st_mode & 0o777) != mode:
            die("mode of %s is %o, wanted %o" % (dst, os.stat(dst).st_mode & 0o777, mode))
    exec_start = show("rig-notify@litellm.service.service", "ExecStart")
    if "rig-unit-failed" not in exec_start:
        die("rig-notify@litellm.service.service does not run rig-unit-failed: %s" % exec_start[:200])
    if "rig-notify@litellm.service.service" not in show("litellm.service", "OnFailure"):
        die("litellm.service lost its OnFailure")
    if show("litellm-engine-watch.service", "ActiveState") != "active":
        die("litellm-engine-watch is not active")
    if show("litellm.service", "MainPID") != main_pid:
        die("litellm.service MainPID changed (%s -> %s) - this script must never restart it"
            % (main_pid, show("litellm.service", "MainPID")))
    print("ok: watcher active, OnFailure template runs rig-unit-failed, litellm MainPID %s untouched"
          % main_pid)


if __name__ == "__main__":
    main()
