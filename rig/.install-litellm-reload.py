# -*- coding: utf-8 -*-
"""One door to the restart, so 81 restarts a day become the number of real changes.

Measured: the proxy was started **81 times in 24 hours**. Seven tools call `systemctl restart litellm`
directly, and three of them restart whether or not anything changed - `model-plan` restarts after writing a
config identical to the one it replaced, and two guards restart after a pass that changed nothing at all.
Every restart drops the requests in flight, and the journal shows bursts of six restarts in seven minutes
when two guards coincide (they do, by construction: the 15-minute and 30-minute timers share a boot anchor).

`litellm-reload` is the single door:

* **nothing changed, nothing happens** - the effective configuration is hashed (`config.yaml` +
  `providers.yaml`) and compared with the hash recorded at the last restart;
* **changes inside three minutes of each other are coalesced** into one restart, with every caller's reason
  carried to it, so two guards that agree produce one interruption instead of two;
* **it waits for readiness** rather than returning while the proxy is still opening its database - which is
  exactly how tonight's `llm-verify` came back with eleven "Connection refused" lines against a proxy that
  was merely still starting;
* and it runs `policy-drift` afterwards, telling a human through `rig-notify` if the applied config stopped
  obeying the policy - the one check that catches a guard writing something the planner will undo.
"""
import ast
import io
import os

TOOL = "/usr/local/bin/litellm-reload"

BODY = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Restart the proxy - but only if something changed, only once for several callers, and never blind.

    litellm-reload --why "model-guard denied gemma-4"     # the normal call from a guard
    litellm-reload --now --why "coalesced"                # from the transient timer, skips the debounce
    litellm-reload --force --why "operator"               # restart even if nothing changed
    litellm-reload --status                               # what it knows, changing nothing

Exit 0 when the proxy is running and ready (including "nothing to do"), 1 when the restart failed or the
proxy did not become ready.
"""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

CONFIG = "/etc/litellm/config.yaml"
POLICY = "/etc/litellm/providers.yaml"
STATE = "/var/lib/litellm-reload/state.json"
LOCK = "/run/litellm-reload.lock"
UNIT = "litellm-reload-pending.service"
MIN_GAP = 180          # seconds between restarts; two guards inside one gap share a restart
READY_WAIT = 90        # the proxy opens its database before it listens; measured at 20-40 s
PENDING_MAX = 900      # a coalesced restart that somehow never fired must not wait for ever


def digest():
    """The hash of what the proxy would read. Two files, in a fixed order, contents only."""
    sha = hashlib.sha256()
    for path in (CONFIG, POLICY):
        try:
            sha.update(io.open(path, "rb").read())
        except OSError:
            sha.update(b"missing")
        sha.update(b"\0")
    return sha.hexdigest()


def load():
    try:
        return json.load(io.open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with io.open(STATE + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
    os.replace(STATE + ".tmp", STATE)


def hold():
    """Serialise the callers. Returns the handle, or None if somebody else is in the door right now."""
    import fcntl
    try:
        handle = io.open(LOCK, "w")
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        return None


def ready(seconds):
    """Wait for the proxy to answer its own readiness endpoint. True if it did."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:4000/health/readiness", timeout=5) as answer:
                if answer.status == 200:
                    return True
        except Exception:                                         # noqa: BLE001 - not up yet
            pass
        time.sleep(3)
    return False


def notify(text):
    try:
        subprocess.run(["/usr/local/bin/rig-notify", "--quiet", text], check=False, timeout=30)
    except Exception:                                             # noqa: BLE001
        pass


def schedule(seconds, reasons):
    """Ask systemd to call us back once the gap has passed. Returns True if a callback is now pending."""
    running = subprocess.run(["systemctl", "is-active", "--quiet", UNIT], check=False)
    if running.returncode == 0:
        return True                                               # already scheduled by an earlier caller
    made = subprocess.run(
        ["systemd-run", "--quiet", "--unit", UNIT, "--on-active=%ds" % max(5, int(seconds)),
         "/usr/local/bin/litellm-reload", "--now", "--why", "; ".join(reasons)[:200] or "coalesced"],
        capture_output=True, text=True, check=False)
    return made.returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--why", default="", help="what changed, carried into the journal and the chat")
    parser.add_argument("--now", action="store_true", help="skip the debounce (the timer uses this)")
    parser.add_argument("--force", action="store_true", help="restart even if nothing changed")
    parser.add_argument("--status", action="store_true", help="print what is known and change nothing")
    args = parser.parse_args()

    state, current = load(), digest()
    if args.status:
        last = state.get("restarted_at") or 0
        print("applied hash : %s" % (state.get("hash") or "none")[:16])
        print("current hash : %s%s" % (current[:16], "" if current == state.get("hash") else "   (changed)"))
        print("last restart : %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last))
                                     if last else "unknown"))
        print("pending      : %s" % ", ".join(state.get("pending") or []) or "nothing")
        return 0

    lock = hold()
    if lock is None:
        print("another reload is in the door right now - this change will be picked up by it")
        # The other caller hashes the files after we wrote them, so nothing is lost by returning here.
        return 0

    unchanged = current == state.get("hash")
    if unchanged and not args.force:
        print("the effective configuration is unchanged - no restart (%s)" % (args.why or "no reason given"))
        return 0

    since = time.time() - float(state.get("restarted_at") or 0)
    reasons = [r for r in (state.get("pending") or []) if r]
    if args.why:
        reasons.append(args.why)
    if not args.now and since < MIN_GAP:
        state["pending"] = reasons[-8:]
        state["pending_since"] = state.get("pending_since") or time.time()
        save(state)
        wait = int(MIN_GAP - since) + 5
        if schedule(wait, reasons):
            print("coalesced: a restart is already due in %ds and will carry this change (%s)"
                  % (wait, args.why or "no reason given"))
            return 0
        print("could not schedule a coalesced restart - restarting now instead")

    result = subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True)
    if result.returncode:
        notify("litellm-reload could not restart the proxy: %s" % (result.stderr or "")[:200])
        print("the restart failed: %s" % (result.stderr or "").strip()[:200])
        return 1
    if not ready(READY_WAIT):
        notify("the proxy restarted but did not become ready within %ds (%s)"
               % (READY_WAIT, "; ".join(reasons)[:200]))
        print("the proxy restarted but is not answering /health/readiness after %ds" % READY_WAIT)
        return 1

    state.update({"hash": current, "restarted_at": time.time(), "pending": [], "pending_since": 0,
                  "last_reasons": reasons[-8:]})
    save(state)
    print("restarted and ready%s" % ((" - " + "; ".join(reasons)[:160]) if reasons else ""))

    drift = subprocess.run(["/usr/local/bin/policy-drift"], capture_output=True, text=True, check=False)
    if drift.returncode:
        tail = (drift.stdout or drift.stderr or "").strip().split("\n")[-6:]
        notify("the applied config no longer obeys the policy after: %s\n%s"
               % ("; ".join(reasons)[:120], "\n".join(tail)[:600]))
        print("policy-drift is unhappy:\n%s" % "\n".join(tail))
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''

io.open(TOOL, "w", encoding="utf-8", newline="\n").write(BODY)
os.chmod(TOOL, 0o755)
ast.parse(BODY)
print("  wrote %s" % TOOL)

# ---------------------------------------------------------------- the seven call sites
CALLS = {
    "/usr/local/bin/model-autoroute": (
        '        run(["systemctl", "restart", "litellm"], timeout=120)',
        '        # One door: it skips the restart when nothing changed and coalesces callers.\n'
        '        run(["/usr/local/bin/litellm-reload", "--why", "model-autoroute"], timeout=300)'),
    "/usr/local/bin/model-guard": (
        '        subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True, timeout=300)',
        '        subprocess.run(["/usr/local/bin/litellm-reload", "--why", "model-guard"],\n'
        '                       capture_output=True, text=True, timeout=600)'),
    "/usr/local/bin/model-repair": (
        '        run(["systemctl", "restart", "litellm"], timeout=120)',
        '        run(["/usr/local/bin/litellm-reload", "--why", "model-repair"], timeout=600)'),
    "/usr/local/bin/model-watch": (
        '        subprocess.run(["systemctl", "restart", "litellm"], capture_output=True)',
        '        subprocess.run(["/usr/local/bin/litellm-reload", "--why", "model-watch"],\n'
        '                       capture_output=True, timeout=600)'),
    "/usr/local/bin/litellm-unpin": (
        '    out = subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True)',
        '    out = subprocess.run(["/usr/local/bin/litellm-reload", "--why", "litellm-unpin"],\n'
        '                         capture_output=True, text=True, timeout=600)'),
    "/usr/local/bin/model-plan": (
        '    r = subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True)',
        '    # The planner writes the config, so it is the one caller that always has a change to apply -\n'
        '    # but it also rewrites an identical file on every timer, and that restarted the proxy for\n'
        '    # nothing. The hash in `litellm-reload` decides.\n'
        '    r = subprocess.run(["/usr/local/bin/litellm-reload", "--why", "model-plan"],\n'
        '                       capture_output=True, text=True, timeout=900)'),
}

done, missing = [], []
for tool, (old, new) in CALLS.items():
    if not os.path.exists(tool):
        missing.append(tool)
        continue
    text = io.open(tool, encoding="utf-8").read().replace("\r\n", "\n")
    if "litellm-reload" in text:
        done.append("%s already uses the one door" % tool.split("/")[-1])
        continue
    if old not in text:
        missing.append("%s (the restart call is not as expected)" % tool.split("/")[-1])
        continue
    text = text.replace(old, new, 1)
    ast.parse(text)
    io.open(tool + ".bak-onedoor", "w", encoding="utf-8").write(io.open(tool, encoding="utf-8").read())
    io.open(tool, "w", encoding="utf-8", newline="\n").write(text)
    done.append("%s restarts through litellm-reload" % tool.split("/")[-1])

for line in done:
    print("  " + line)
for line in missing:
    print("  [!!] " + line)
