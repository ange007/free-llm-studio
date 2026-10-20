#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-health on the gateway reports host memory, per-guest memory and the iGPU's GTT beside them.

Task: rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see (its open half).

MEASURED 2026-09-23: rig-health printed no memory figure of any kind - not the host's, not a guest's,
not GTT. CT 104 cannot see the hypervisor's cgroups, but serv1 now pushes `rig-host-memory --json`
into /var/lib/rig-host-memory/latest.json every 10 min (rig/.gtt-beside-guest-memory-hypervisor.py).
CT 104 can also read GTT itself: /sys/class/drm/card0/device/mem_info_gtt_used answered 6981738496
there at 00:24, the same number serv1 read. rig-health now prints both: the fresh GTT read here, and
serv1's snapshot with every guest's memory and swap, its age stated. A snapshot missing or older than
an hour is listed under "needs attention" - a report that silently goes stale is the thing this task is
about. Nothing here decides or refuses anything; ollama-floor on CT 110 does that.

Patches /usr/local/bin/rig-health in place: exact anchors, exit non-zero on a miss, ast.parse before
install, mode preserved, temp + os.replace, .bak-gtt-beside-guest-memory, post-install run asserted.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "gtt-beside-guest-memory"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/rig-health"

A_MAIN = "def main():\n    routes, counts = routes_from_config()\n"
B_MAIN = '''HOST_MEMORY = "/var/lib/rig-host-memory/latest.json"
HOST_MEMORY_STALE = 3600
GTT_HERE = "/sys/class/drm/card0/device/mem_info_gtt_used"


def host_memory():
    """Host, per-guest and iGPU GTT memory - GTT is host RAM that no guest's limit counts.

    rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see: loading a 7B model
    in a container moved GTT 12 -> 5498 MB and that container's memory.current by nothing. The per-guest
    figures come from serv1 (`rig-host-memory --push 104`, every 10 min); GTT is also read here, live.
    """
    import time
    here = ""
    try:
        here = "iGPU GTT now %d MB (read here)" % (int(io.open(GTT_HERE).read().strip()) // (1024 * 1024))
    except (OSError, ValueError):
        pass
    try:
        snap = json.load(io.open(HOST_MEMORY, encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append("serv1's memory snapshot is not here (%s) - is rig-host-memory.timer running on the "
                        "hypervisor?" % str(e)[:80])
        if here:
            notes.append("host memory: " + here)
        return
    age = time.time() - float(snap.get("at") or 0)
    mem, gpu = snap.get("memory") or {}, snap.get("gpu") or {}
    notes.append("host memory (%s, %s ago): %s of %s MB available, swap %s/%s MB used; iGPU GTT %s/%s MB, "
                 "charged to no guest%s" % (snap.get("host"), span(age), mem.get("available_mb"),
                                            mem.get("total_mb"), mem.get("swap_used_mb"), mem.get("swap_total_mb"),
                                            gpu.get("gtt_used_mb"), gpu.get("gtt_total_mb"),
                                            ("; " + here) if here else ""))
    notes.append("  per guest: " + ", ".join(
        "%s %s %s %s MB%s" % (g.get("kind"), g.get("id"), g.get("name") or "-", g.get("current_mb"),
                              (" +%s swap" % g["swap_mb"]) if g.get("swap_mb") else "")
        for g in (snap.get("guests") or [])))
    if age > HOST_MEMORY_STALE:
        problems.append("serv1's memory snapshot is %s old - rig-host-memory.timer on the hypervisor has "
                        "stopped pushing it" % span(age))


def main():
    routes, counts = routes_from_config()
'''

A_CALL = "    # The bridge: is it alive, and is it spewing tracebacks\n"
B_CALL = "    host_memory()\n\n    # The bridge: is it alive, and is it spewing tracebacks\n"


def die(msg):
    sys.exit("FAIL: " + msg)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def main():
    text = open(TARGET, encoding="utf-8").read()
    if "def host_memory():" in text:
        print("  = %s already patched (md5 %s)" % (TARGET, md5(TARGET)))
    else:
        for name, anchor in (("main", A_MAIN), ("bridge comment", A_CALL)):
            if text.count(anchor) != 1:
                die("anchor '%s' found %d times in %s (want exactly 1)" % (name, text.count(anchor), TARGET))
        for needed in ("def span(", "problems, notes, errors = [], [], []", "import io", "import json"):
            if needed not in text:
                die("anchor miss: %r not in %s" % (needed, TARGET))
        new = text.replace(A_MAIN, B_MAIN).replace(A_CALL, B_CALL)
        ast.parse(new)
        mode = os.stat(TARGET).st_mode & 0o7777
        bak = TARGET + ".bak-" + SLUG
        if not os.path.exists(bak):
            shutil.copy2(TARGET, bak)
            print("  backup %s" % bak)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(TARGET), prefix=".rig-health.")
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(new)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, TARGET)
        print("  + %s patched, md5 %s, mode %o" % (TARGET, md5(TARGET), mode))

    # post-install assertion: the real tool, run the way its unit runs it, shows the numbers
    done = subprocess.run([TARGET], capture_output=True, text=True, timeout=240)
    shown = [l for l in done.stdout.splitlines() if "host memory" in l or "per guest" in l]
    # exit 1 = some other check could not read its input (model-plan is being edited by another agent
    # tonight); that is not this patch's business, the memory lines are.
    if done.returncode not in (0, 1) or not any("GTT" in l for l in shown) or not any("per guest" in l for l in shown):
        die("rig-health (exit %s) does not show GTT beside per-guest memory:\n%s"
            % (done.returncode, done.stdout[-1500:] + done.stderr[-500:]))
    print("ok: rig-health exit %d" % done.returncode)
    for line in shown:
        print("   " + line)


if __name__ == "__main__":
    main()
