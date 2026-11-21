#!/usr/bin/env python3
"""The owner's rule for the model-health machinery had three parts: no work running -> no sweep; before a
sweep, weigh its cost against what is left of the day's allowance and skip when it does not fit; prefer
proving a model by the live call that needed it over a synthetic probe. Parts 1 and 3 already existed on
this host (`model-guard`'s `live_traffic()` and `rig_is_idle()`/`IDLE_EVERY_MIN`, installed by
`.the-guard-does-not-watch-an-idle-rig-every-twenty-minutes.py`). Part 2 did not exist anywhere: nothing on
the rig ever compared a *planned* sweep's own cost, in calls, against what a provider's daily allowance had
left before running it.

Measured on the gateway 2026-09-21, over five idle days in which the rig produced no commits at all: 2,230
calls and 9,611,934 tokens carrying no room's key alias - background tooling, not rooms. Of those, 252
carried 20,259-37,578 prompt tokens each, answered with 30-80 completion tokens - probes at "the size we
actually work at", in `model-context-bench`'s own words. On an idle day the probes alone were taking
roughly 29% of Gemini's daily allowance (the same measurement `.the-guard-does-not-watch-an-idle-rig-
every-twenty-minutes.py` used for part 1).

This installs part 2, in one shared place rather than per tool: `budget_gate.py`, a new module beside
`tool_probe.py` and `prune_guard.py` in `/usr/local/lib/free-llm` (the convention those two already set -
`sys.path.insert(0, "/usr/local/lib/free-llm")` then `import <name>`, one copy of a shared concern instead
of a drifting one per tool). It shells out to a new, read-only, lock-free `model-daily-cap --remaining-json`
for "how much has this provider spent today" (that tool already owns the SpendLogs query and the
direct-probe ledger merge - rig-model-90 - so this does not re-derive the number a second way) and reads
the day's caps from `providers.yaml` itself (`capacity:`, `provider_token_cap:` - the same fields
`model-usage-json`'s dashboard already reads, so the two can never disagree about what a cap is).

Fails closed, on purpose, and says so loudly: if `model-daily-cap --remaining-json` cannot be read, every
provider that is not the local floor is refused rather than allowed - see `budget_gate.py`'s own docstring
for the full reasoning and why this is the opposite direction from `rig_is_idle()`'s own "unknown counts as
busy".

Six files, three of them wired to actually call the gate:

  1. `budget_gate.py` (new) - the shared module.
  2. `model-daily-cap` - the new `--remaining-json` flag, plus `requests_today_by_provider()` and
     `capacity_caps()`, both read-only additions beside the counting functions already there.
  3. `model-guard` - gates the single-lane rotation probe and the full four-lane sweep (the sweep is
     all-or-nothing: `measure()` reasons about all four lanes in one verdict, so a partially-asked sweep
     risks a wrong deny/repair decision, worse than skipping the pass).
  4. `model-context-bench` - gates the batch of routes a run intends to measure, per route (independent
     models, often different providers - unlike the guard's one atomic sweep).
  5. `model-refusals` - gates its own padded lift-probe (`PROBE_TOKENS = 25000`, the closest match on this
     host to the 252-large-probe evidence above) before asking a denied route to prove itself again.
  6. `tool_probe.py` - closes a second, adjacent gap found while tracing the first: `direct_attempt()` /
     `_google_direct()` (both called by `model-context-bench`) spend real, account-level provider quota
     with nothing in between and were writing to no ledger at all - a third instance of the exact blind
     spot rig-model-90 closed for `model-probe` and `provider-state`. `record_probe_spend()` is copied
     here (same ledger, same shape, not importable from `model-probe`, which has no entry point of its
     own) so the gate's own "how much is already spent" reading is honest about this tool's own history,
     not just the gateway half of it.

Tools found calling `/chat/completions` on a timer and deliberately left ungated, and why: `model-repair`
(200 `max_tokens`, a ~30-token prompt), `model-watch` ("Say: ready", 16 `max_tokens`), `model-prune`
("ping", 8 `max_tokens`), `model-autoroute --check` ("Say one word: ready", 16 `max_tokens`) and
`openrouter-watch` ("ok", 4 `max_tokens`) - all single-digit-to-low-hundred-token asks, the class this
measurement found taking 1,949 of 2,230 calls and a small fraction of the tokens; gating them would add a
subprocess call to every pass of five more timers for a risk the evidence does not show they carry. If a
future measurement finds otherwise, the fix is the same three lines this script adds everywhere else.

Idempotent: a no-op, file by file, once each one's own marker is already live.
"""
import ast
import hashlib
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
REPO = "/home/ange007/Domains/free-llm/devtools-stacks/litellm"

# (local filename, remote path, remote mode, marker that means "already installed",
#  expected md5 of the *live* file before this patch - None for a file that should not exist yet)
FILES = [
    ("budget_gate.py", "/usr/local/lib/free-llm/budget_gate.py", "644",
     "DEFAULT_RESERVE", None),
    ("model-daily-cap", "/usr/local/bin/model-daily-cap", "755",
     "--remaining-json", "cc8f25e1a44eb6bc37ebfb2aa0ee8c32"),
    ("model-guard", "/usr/local/bin/model-guard", "755",
     "import budget_gate", "19f11bbc261b0e5df23896fb45042c9e"),
    ("model-context-bench", "/usr/local/bin/model-context-bench", "755",
     "import budget_gate", "f1137a4652b27a044f589c56232c3d84"),
    ("model-refusals", "/usr/local/bin/model-refusals", "755",
     "import budget_gate", "2f70d1db57f5f6bc6f25b651f03ac996"),
    ("tool_probe.py", "/usr/local/lib/free-llm/tool_probe.py", "644",
     "def record_probe_spend(", "3c8e2cd53f5343e0f85d322e017cab3a"),
]


def ssh(cmd, timeout=120):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                           "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=timeout)


def scp(local, remote_tmp, timeout=120):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                           local, "%s:%s" % (HOST, remote_tmp)], capture_output=True, text=True,
                          timeout=timeout)


def md5_of(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def install_one(name, remote, mode, marker, expect_pre_md5):
    local = os.path.join(REPO, name)
    src = open(local, encoding="utf-8").read()
    ast.parse(src)                                                   # the repo copy must be valid Python
    if marker not in src:
        print("REFUSING %s: the local repo copy does not carry the marker %r - nothing to install"
              % (name, marker), file=sys.stderr)
        return False, True

    exists = ssh("test -e %s && echo yes || echo no" % remote)
    live_exists = exists.stdout.strip() == "yes"

    if expect_pre_md5 is None:
        if live_exists:
            live_marker = ssh("grep -c -- %s %s || true" % (repr(marker), remote))
            if live_marker.stdout.strip().isdigit() and int(live_marker.stdout.strip()) > 0:
                print("  %s: already installed live" % name)
                return False, True
            print("REFUSING %s: expected not to exist live, but a different file is already there"
                  % name, file=sys.stderr)
            return False, False
    else:
        if not live_exists:
            print("REFUSING %s: expected to exist live at %s, but it does not" % (name, remote),
                  file=sys.stderr)
            return False, False
        already = ssh("grep -c -- %s %s || true" % (repr(marker), remote))
        if already.stdout.strip().isdigit() and int(already.stdout.strip()) > 0:
            print("  %s: already installed live" % name)
            return False, True
        live_md5 = ssh("md5sum %s | cut -d' ' -f1" % remote).stdout.strip()
        if live_md5 != expect_pre_md5:
            print("REFUSING %s: live md5 %s does not match the pre-patch md5 %s this script was written "
                  "against - the live file moved since; re-derive the patch against it"
                  % (name, live_md5, expect_pre_md5), file=sys.stderr)
            return False, False

    bak = remote + ".bak-a-sweep-weighs-its-cost"
    if live_exists:
        backup = ssh("test -e %s || cp -p %s %s" % (bak, remote, bak))
        if backup.returncode != 0:
            print("REFUSING %s: backup failed: %s" % (name, backup.stderr), file=sys.stderr)
            return False, False

    tmp = "/tmp/%s.budget-gate-install" % name.replace("/", "_")
    up = scp(local, tmp)
    if up.returncode != 0:
        print("REFUSING %s: scp failed: %s" % (name, up.stderr), file=sys.stderr)
        return False, False

    check = "python3 -c " + repr("import ast; ast.parse(open(%r, encoding='utf-8').read())" % tmp)
    install = ssh("%s && chmod %s %s && mkdir -p %s && mv %s %s"
                 % (check, mode, tmp, os.path.dirname(remote), tmp, remote))
    if install.returncode != 0:
        print("REFUSING %s: install failed: %s" % (name, install.stderr), file=sys.stderr)
        return False, False

    after = ssh("grep -c -- %s %s || true" % (repr(marker), remote))
    if not after.stdout.strip().isdigit() or int(after.stdout.strip()) < 1:
        print("%s: post-install verify failed - the live file does not carry the marker" % name,
              file=sys.stderr)
        return False, False
    if live_exists:
        after_md5 = ssh("md5sum %s | cut -d' ' -f1" % remote).stdout.strip()
        bak_md5 = ssh("md5sum %s | cut -d' ' -f1" % bak).stdout.strip()
        if after_md5 == bak_md5:
            print("%s: live file is unchanged after install - refusing to call this a success" % name,
                  file=sys.stderr)
            return False, False

    print("  %s: installed and verified" % name)
    return True, True


def main():
    ping = ssh("echo ok")
    if ping.returncode != 0 or "ok" not in ping.stdout:
        print("could not reach %s: %s" % (HOST, ping.stderr), file=sys.stderr)
        return 1

    any_change = False
    for name, remote, mode, marker, expect_pre_md5 in FILES:
        changed, ok = install_one(name, remote, mode, marker, expect_pre_md5)
        if not ok:
            return 1
        any_change = any_change or changed

    if any_change:
        print("done - timer-driven oneshots, nothing to restart; litellm.service was not touched")
    else:
        print("nothing to do - already installed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
