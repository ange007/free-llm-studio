# -*- coding: utf-8 -*-
"""Remove the leaked serverkit key from the application host's `authorized_keys`.

The replacement (`SHA256:gGzOs4uDOXvb…`) is already authorised with the same forced command and has been
proven end to end - the MCP answers, `/api/dash/demos` shows the raised demo - so this removal cannot lock
the rig out. The operator's own key and `copilot-local` are untouched: the entry is matched by
**fingerprint**, not by comment and not by line number.

Carried as a file rather than typed into an ssh command line: a python heredoc nested inside an ssh
heredoc ate the surrounding shell's variables tonight and left `chmod` with no operand. A file has no
quoting.
"""
import io
import os
import shutil
import subprocess
import time

PATH = "/root/.ssh/authorized_keys"
LEAKED = "SHA256:zZwL5+M4CYkymw5zYpA+tBPIrviCrqM4pe38xAL0EVA"
KEPT = "SHA256:gGzOs4uDOXvb5GbmHwGD+IH2090a5hILYkZQ2WDpWvQ"


def fingerprint(line):
    io.open("/tmp/one.pub", "w", encoding="utf-8").write(line.rstrip("\n") + "\n")
    got = subprocess.run(["ssh-keygen", "-l", "-f", "/tmp/one.pub"], capture_output=True, text=True)
    return (got.stdout or "").strip()


lines = [l for l in io.open(PATH, encoding="utf-8").read().split("\n") if l.strip()]
prints = [(l, fingerprint(l)) for l in lines]

if not any(KEPT in fp for _, fp in prints):
    raise SystemExit("refusing: the replacement key is not authorised here, so removing the old one "
                     "would lock the MCP out")

keep = [l for l, fp in prints if LEAKED not in fp]
dropped = len(lines) - len(keep)
if dropped == 0:
    print("the leaked key is already gone")
else:
    shutil.copy2(PATH, PATH + ".bak-drop-leaked-%d" % int(time.time()))
    with io.open(PATH + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(keep) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(PATH + ".tmp", PATH)
    os.chmod(PATH, 0o600)
    print("dropped %d entry" % dropped)

os.path.exists("/tmp/one.pub") and os.remove("/tmp/one.pub")
print("--- authorised now")
for line in io.open(PATH, encoding="utf-8").read().split("\n"):
    if line.strip():
        print("   ", fingerprint(line).replace("AAAA", "")[:100])
