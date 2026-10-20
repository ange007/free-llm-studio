#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Put the iGPU's GTT beside per-guest memory on serv1, where the rig reads host memory.

Task: rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see (its open half).

MEASURED (serv1, 2026-09-23 00:25): /sys/class/drm/card0/device/mem_info_gtt_used = 6658 MB of 15746,
while the per-guest cgroups read VM 105 6412 MB (+3100 swap), CT 110 5136 MB, VM 100 3970 MB (+2620
swap) ... and host swap 7834 of 8191 MB used. GTT is RAM the amdgpu driver maps for the iGPU on behalf
of Ollama in CT 110; it is charged to no cgroup, so the 6658 MB appear in no guest's number. Before
this, the only place on serv1 that reported host memory at all was rig-vhost-nfs-guard's reclaim
reading (allocstall, PSI) - with neither GTT nor any per-guest figure beside it. There was no separate
memory collector to extend (grep of /usr/local/bin and the systemd units, 2026-09-23).

Installs (from the staging dir argv[1], default /tmp/gtt-beside):
  /usr/local/bin/rig-host-memory                       host / per-guest / GTT, table|--line|--json|--push
  /etc/systemd/system/rig-host-memory.{service,timer}  every 10 min: --push 104, for rig-health there
Patches /usr/local/bin/rig-vhost-nfs-guard in place (exact anchors, exit non-zero on a miss):
  collect() gains report["host_memory"] = `rig-host-memory --line` (10 s bound; empty if absent), and
  decide() appends it as the last line, so every alert the guard sends - reclaim pressure above all -
  carries GTT beside each guest's memory, and --json/--no-act show it.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "gtt-beside-guest-memory"
STAGE = sys.argv[1] if len(sys.argv) > 1 else "/tmp/gtt-beside"
GUARD = "/usr/local/bin/rig-vhost-nfs-guard"
FILES = [
    ("rig-host-memory", "/usr/local/bin/rig-host-memory", 0o755, "python"),
    ("rig-host-memory.service", "/etc/systemd/system/rig-host-memory.service", 0o644, "unit"),
    ("rig-host-memory.timer", "/etc/systemd/system/rig-host-memory.timer", 0o644, "unit"),
]

A_COLLECT = ('    report["nfs_inode_cache"] = parse_nfs_inodes(read_text(SLABINFO))\n'
             '    return report\n')
B_COLLECT = ('    report["nfs_inode_cache"] = parse_nfs_inodes(read_text(SLABINFO))\n'
             '    report["host_memory"] = host_memory_line()\n'
             '    return report\n')

A_DECIDE_DEF = 'def decide(report, previous):\n'
B_DECIDE_DEF = '''HOST_MEMORY = os.environ.get("RIG_HOST_MEMORY", "/usr/local/bin/rig-host-memory")


def host_memory_line():
    """Host, per-guest and iGPU GTT memory in one line, from rig-host-memory (procfs/sysfs/cgroupfs only).

    rig-host-2026-09-22-a-local-model-spends-host-memory-no-container-limit-can-see: GTT is host RAM no
    guest is charged for (6658 MB on 2026-09-23 00:25, with swap 7834/8191 MB used). A reclaim alert
    without it names every consumer but the one no limit can see. Empty if the tool is absent or slow.
    """
    if not os.access(HOST_MEMORY, os.X_OK):
        return ""
    try:
        done = subprocess.run([HOST_MEMORY, "--line"], capture_output=True, text=True, timeout=10)
        return (done.stdout or "").strip()[:700]
    except Exception:                                            # noqa: BLE001
        return ""


def decide(report, previous):
'''

A_DECIDE_END = ('    return (code, lines)\n'
                '\n'
                '\n'
                'HEADLINE = {\n')
B_DECIDE_END = ('    if report.get("host_memory"):\n'
                '        lines.append(report["host_memory"])\n'
                '    return (code, lines)\n'
                '\n'
                '\n'
                'HEADLINE = {\n')


def die(msg):
    sys.exit("FAIL: " + msg)


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def write_atomic(dst, data, mode):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dst), prefix="." + os.path.basename(dst) + ".")
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, dst)


def backup(dst):
    bak = dst + ".bak-" + SLUG
    if os.path.exists(dst) and not os.path.exists(bak):
        shutil.copy2(dst, bak)
        print("  backup %s" % bak)


def patch_guard():
    text = open(GUARD, encoding="utf-8").read()
    if "def host_memory_line():" in text:
        print("  = %s already patched" % GUARD)
        return
    for name, anchor in (("collect", A_COLLECT), ("decide def", A_DECIDE_DEF), ("decide end", A_DECIDE_END)):
        if text.count(anchor) != 1:
            die("anchor '%s' found %d times in %s (want exactly 1)" % (name, text.count(anchor), GUARD))
    new = (text.replace(A_COLLECT, B_COLLECT).replace(A_DECIDE_DEF, B_DECIDE_DEF)
           .replace(A_DECIDE_END, B_DECIDE_END))
    ast.parse(new)
    mode = os.stat(GUARD).st_mode & 0o7777
    backup(GUARD)
    write_atomic(GUARD, new.encode("utf-8"), mode)
    print("  + %s patched, md5 %s, mode %o" % (GUARD, md5(GUARD), mode))


def main():
    for name, _dst, _mode, kind in FILES:
        src = os.path.join(STAGE, name)
        if not os.path.isfile(src):
            die("staged file missing: %s" % src)
        body = open(src, encoding="utf-8").read()
        if kind == "python":
            ast.parse(body)
        elif "[Unit]" not in body:
            die("%s is not a unit" % src)
    if not os.path.isfile(GUARD):
        die("anchor miss: %s does not exist - is this serv1?" % GUARD)
    if not os.path.isfile("/etc/systemd/system/rig-notify@.service"):
        die("anchor miss: serv1's rig-notify@.service template is missing")

    for name, dst, mode, _kind in FILES:
        src = os.path.join(STAGE, name)
        if os.path.exists(dst) and md5(dst) == md5(src):
            print("  = %s already current" % dst)
            continue
        backup(dst)
        write_atomic(dst, open(src, "rb").read(), mode)
        print("  + %s md5 %s" % (dst, md5(dst)))
    patch_guard()

    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", "rig-host-memory.timer"], check=True)

    # post-install assertions
    for name, dst, mode, _kind in FILES:
        if md5(dst) != md5(os.path.join(STAGE, name)) or (os.stat(dst).st_mode & 0o777) != mode:
            die("%s does not match its staged copy / mode" % dst)
    selftest = subprocess.run([GUARD, "--self-test"], capture_output=True, text=True, timeout=60)
    if selftest.returncode != 0 or ", 0 failed" not in selftest.stdout:
        die("guard self-test failed after the patch:\n" + selftest.stdout[-800:])
    probe = subprocess.run([GUARD, "--no-act"], capture_output=True, text=True, timeout=120)
    if "iGPU GTT" not in probe.stdout:
        die("guard --no-act does not show GTT:\n" + probe.stdout[-800:])
    run = subprocess.run(["systemctl", "start", "rig-host-memory.service"], capture_output=True, text=True,
                         timeout=120)
    if run.returncode:
        die("rig-host-memory.service failed: " + run.stderr.strip()[:300])
    if subprocess.run(["systemctl", "is-active", "rig-host-memory.timer"],
                      capture_output=True, text=True).stdout.strip() != "active":
        die("rig-host-memory.timer is not active")
    print("ok: guard self-test %s; guard --no-act last line: %s"
          % (selftest.stdout.strip().splitlines()[-1], probe.stdout.strip().splitlines()[-1][:160]))


if __name__ == "__main__":
    main()
