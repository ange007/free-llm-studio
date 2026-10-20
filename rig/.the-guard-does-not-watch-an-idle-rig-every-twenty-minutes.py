#!/usr/bin/env python3
"""`model-guard` stops paying full cadence for a rig that is not working.

The tool already refuses to ask a lane that is carrying real work - `rotate()` calls `live_traffic(lane)`
first and says "no probe needed" when the lane answered real calls inside `LIVE_MINUTES`. That rule is
right and stays exactly as it is.

Its blind spot is the opposite case. The skip needs *evidence of traffic*, and an idle rig produces none,
so every pass probes: one lane at `AGENT_REQUEST_TOKENS` (~25k) every twenty minutes, forever, whether or
not anybody is going to use the answer. The mechanism that exists to save the quota is inert in precisely
the situation where the quota is being spent on nothing.

Measured on the gateway 2026-09-21, over the five days the rig dispatched nothing at all (09-17..09-21):
**463 keyless calls carrying 15k+ prompt tokens since 09-14, 28-82 of them a day, every day, all from
127.0.0.1**, against ~9.6M keyless tokens in a week whose rooms produced nothing. Gemini's daily allowance
is ~500 requests and the probes were taking about 29% of it on an idle day.

So: when no room has run for `IDLE_AFTER_MIN`, a scheduled rotation runs at most once every
`IDLE_EVERY_MIN` instead of every pass. At the default that is one probe every six hours rather than one
every twenty minutes - eighteen times cheaper while the rig sleeps.

What this deliberately does not weaken:
  * a lane that is carrying work is still never probed (unchanged);
  * `--force` and the full sweep are untouched, so a check by hand behaves as before;
  * the moment work resumes, the first real call is itself the evidence - and if the lane is dead, the
    dispatch path's own fallback chain and retries are what notice, in seconds, for free.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/litellm/model-guard"
REMOTE = "/usr/local/bin/model-guard"
BAK = REMOTE + ".bak-idle-cadence"
MARKER = "def rig_is_idle("

HELPER = '''
# How long without a single real call before the rig counts as idle. Longer than `LIVE_MINUTES`, because
# that one asks "is this lane in use right now" and this one asks "is anybody working at all"; a gap
# between two rooms is not idleness.
IDLE_AFTER_MIN = int(os.environ.get("GUARD_IDLE_AFTER_MIN", "120"))
# How often a scheduled rotation still probes while the rig is idle. Measured 2026-09-21: at full cadence
# an idle rig paid 28-82 calls a day of 15k-37k tokens each - about 29% of Gemini's daily allowance spent
# proving lanes ready for work that never came. At six hours that is one probe per lane every day or so,
# which is enough to keep a verdict from going stale without anybody waiting on it.
IDLE_EVERY_MIN = int(os.environ.get("GUARD_IDLE_EVERY_MIN", "360"))


def rig_is_idle():
    """True when no key has made a real call for `IDLE_AFTER_MIN`. Unknown counts as busy.

    Deliberately asked of the spend log rather than of the panel: this host already reads that table for
    `live_traffic`, it costs nothing, and it needs no other service to be up. A rig whose gateway cannot
    answer this question is not a rig that should then be spending probes on itself, but "cannot tell" is
    still answered as busy - refusing to probe on missing data is how a dead lane stays undiscovered.
    """
    sql = ('SELECT count(*) FROM "LiteLLM_SpendLogs" '
           'WHERE "startTime" > (now() AT TIME ZONE \\'UTC\\') - interval \\'%d minutes\\' '
           "AND coalesce(nullif(metadata->>'user_api_key_alias',''),'') <> ''" % IDLE_AFTER_MIN)
    try:
        result = subprocess.run(
            ["su", "-", "postgres", "-c",
             "psql -d litellm -P pager=off -A -F'|' -t -c \\"%s\\"" % sql.replace('"', '\\\\"')],
            capture_output=True, text=True, timeout=120)
        # Same banner problem `live_traffic` documents: the profile prints into stdout, so the answer is
        # the last line that actually looks like one.
        for line in reversed((result.stdout or "").splitlines()):
            said = line.strip()
            if said.isdigit():
                return int(said) == 0
    except Exception:                                             # noqa: BLE001
        return False
    return False


'''

OLD = '''    index = int(state.get("rotate") or 0) % len(LANES)
    lane = LANES[index]
    state["rotate"] = (index + 1) % len(LANES)
'''

NEW = '''    # Nobody is working: the answer to this probe has no reader, and an idle rig is exactly where the
    # `live_traffic` skip below can never fire. Ask far less often instead of every pass - see
    # `IDLE_EVERY_MIN` for the measurement behind the number.
    last = float(state.get("idle_probe_at") or 0)
    if rig_is_idle():
        since = (time.time() - last) / 60.0
        if last and since < IDLE_EVERY_MIN:
            say("== nothing has run for %d min and the last idle probe was %d min ago - skipping "
                "(idle cadence: one every %d min)" % (IDLE_AFTER_MIN, since, IDLE_EVERY_MIN))
            return dict(state.get("lanes") or {}), ""
        state["idle_probe_at"] = time.time()

    index = int(state.get("rotate") or 0) % len(LANES)
    lane = LANES[index]
    state["rotate"] = (index + 1) % len(LANES)
'''

OLD_MAIN = '''    if args.rotate:
        rows, lane = rotate(state, token)
        if rows is not None:'''

NEW_MAIN = '''    if args.rotate:
        rows, lane = rotate(state, token)
        if rows is not None and not lane:
            # The idle cadence declined to probe this pass. Keep the state as it is, including the
            # rotation position, so the next pass asks the lane this one skipped.
            write_state(state, rows, [], 0, "", state.get("recommended_lane") or "")
            return 0
        if rows is not None:'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        for name, chunk in (("rotate head", OLD), ("main", OLD_MAIN)):
            if src.count(chunk) != 1:
                print("the %s block is not where it was expected (%d matches) - aborting"
                      % (name, src.count(chunk)), file=sys.stderr)
                return 1
        anchor = "\ndef rotate(state, token):"
        if anchor not in src:
            print("rotate anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(anchor, "\n" + HELPER + "def rotate(state, token):", 1)
        src = src.replace(OLD, NEW, 1)
        src = src.replace(OLD_MAIN, NEW_MAIN, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/model-guard.idle-cadence"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    print("installed and verified (timer-driven oneshot - nothing to restart)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
