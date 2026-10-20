#!/usr/bin/env python3
"""Bound litellm.service's memory so a runaway Prisma engine kills the proxy, not the container.

Measurement (2026-09-22 23:01-23:16, gateway LXC 104): the litellm started at 23:01:09 grew its
query-engine child to 6.6 GB RSS in ten minutes ("7.5G memory peak" in the journal; every other stop
that day peaked at 760-913 MB). The unit had no MemoryMax, so the growth filled CT 104's 6000 MB cap,
sshd and `pct exec` stopped answering and /health/liveliness timed out. Recovery took kill -9 from the
hypervisor.

Installs devtools-stacks/litellm/92-memory-max.conf as a drop-in and applies it with daemon-reload -
no restart of the proxy is needed.
Run on the gateway as root, with the drop-in's repo copy beside this script's argv[1] or at the
default path. `daemon-reload` alone was measured not to re-apply the limit to the running unit, so the
same values are also set with `systemctl set-property --runtime`.
"""
import hashlib
import os
import subprocess
import sys
import tempfile

SRC = sys.argv[1] if len(sys.argv) > 1 else "/tmp/92-memory-max.conf"
DIR = "/etc/systemd/system/litellm.service.d"
DST = DIR + "/92-memory-max.conf"
CGROUP = "/sys/fs/cgroup/system.slice/litellm.service"
WANT_MAX = str(3 * 1024 ** 3)


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def main():
    if not os.path.isfile(SRC):
        sys.exit("source drop-in missing: %s" % SRC)
    text = open(SRC).read()
    if "MemoryMax=3G" not in text or "MemorySwapMax=0" not in text:
        sys.exit("anchor miss: source drop-in does not carry MemoryMax=3G / MemorySwapMax=0")
    if not os.path.isdir(DIR):
        sys.exit("anchor miss: %s does not exist - is this the gateway?" % DIR)

    if os.path.exists(DST) and md5(DST) == md5(SRC):
        print("already installed, nothing to write")
    else:
        if os.path.exists(DST):
            bak = DST + ".bak-a-runaway-engine-wedges-the-whole-gateway-container"
            if not os.path.exists(bak):
                with open(DST) as src, open(bak, "w") as out:
                    out.write(src.read())
        fd, tmp = tempfile.mkstemp(dir=DIR, prefix=".92-memory-max.")
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, DST)
        print("installed %s md5 %s" % (DST, md5(DST)))

    subprocess.run(["systemctl", "daemon-reload"], check=True)
    # Measured on install: daemon-reload loads the drop-in (`systemctl show` reports it) but leaves the
    # running unit's memory.max at `max`. The drop-in covers every future start; this covers the proxy
    # that is up now, without restarting it.
    subprocess.run(["systemctl", "set-property", "--runtime", "litellm",
                    "MemoryMax=3G", "MemorySwapMax=0"], check=True)

    got_max = open(CGROUP + "/memory.max").read().strip()
    got_swap = open(CGROUP + "/memory.swap.max").read().strip()
    shown = subprocess.run(["systemctl", "show", "litellm", "-p", "MemoryMax", "-p", "MemorySwapMax"],
                           capture_output=True, text=True).stdout.split()
    print("cgroup memory.max=%s memory.swap.max=%s | %s" % (got_max, got_swap, " ".join(shown)))
    if got_max != WANT_MAX or got_swap != "0":
        sys.exit("post-install assertion failed: the running unit's cgroup does not carry the bound")
    current = int(open(CGROUP + "/memory.current").read())
    print("running unit now at %d MB of 3072 MB" % (current // 1048576))


if __name__ == "__main__":
    main()
