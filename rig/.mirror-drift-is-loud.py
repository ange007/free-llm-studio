#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install `rig-mirror-drift` on LXC 109: say out loud when the repo stops matching the rig.

The drift this answers was not what it looked like. The repo's `devtools-stacks/litellm/model-plan` was
322 lines behind the live script, and the obvious reading is "the mirror is stale". It was not.
`rig-carry-tools` on the hypervisor (`pct pull` from 104, `pct push` into 109, hourly since 2026-09-09)
had carried every one of those files at 2026-09-13 01:15:59, one second apart, in its own `TOOLS` order.
The mirror was current to the minute. **Git was 267 lines behind, for four days, and nothing said so.**

So a check that compares live against the mirror would have reported "no drift" throughout the entire
period this task exists to explain. The silent divergence is one step further along:

    live host  --(rig-carry-tools, hourly, works)-->  /mnt/mega mirror  --(nothing)-->  git

Two failure modes, and this reports both because they are cheap and they are different:

1. **Uncommitted** - `git status --porcelain devtools-stacks/`. This is the one that was true for four
   days. Tools and configuration are reported as drift; the rolling telemetry (`usage.json`,
   `guard.json`, `quality-index.json`, `reliability.json`, `providers-state.json`) is counted separately
   and never raises the alarm on its own: `usage.json` is rewritten every fifteen minutes by
   `litellm-usage-push`, so a diff on it is a clock, not a bug. A stale `model-plan` is a bug.

2. **The carrier stopped** - the newest mtime under `devtools-stacks/litellm`. `rig-carry-tools` runs
   hourly, so anything past three hours means it died, and *that* is when the mirror really does fall
   behind live. Checking the age of what it wrote needs no route to 104 and no new credential, which is
   the point: 109 cannot ssh to the gateway (`Permission denied (publickey,password)`, measured in
   `rig/.rig-overseer-18-log.md`) and 104 has no `/mnt/mega` (rig-model-28).

On the channel, the approach is `rig-canvas-27`'s and for its reason: `rig-notify` is this rig's
notifier but it lives on 104 and reads `/etc/litellm/.env`, which does not exist on 109. So this calls
`rig-notify` when it is there, with `LITELLM_ENV` pointed at the bridge's own `.env` (same
`TG_BOT_TOKEN`) and the destination resolved from `state.json` and handed over as `--to`; otherwise it
falls back to the bridge's bot token directly, and to ntfy. Depending on `rig-notify` being installed
here would make the check go quiet on a rebuilt host, which is the failure this task is about.

Quiet when there is nothing to say: it prints a one-line summary to the journal every run and only
notifies when tools or configuration are uncommitted, or the carrier has stalled.

Idempotent: installs a fixed body, so running it twice leaves the same file. The previous script, if
any, is kept beside it as `.bak-mirror-drift-is-loud`, and the new one is refused unless `bash -n`
accepts it. Written with `os.replace` after `fsync`.
"""
import io
import os
import subprocess
import sys

TOOL = "/usr/local/bin/rig-mirror-drift"
BACKUP = TOOL + ".bak-mirror-drift-is-loud"

BODY = r'''#!/bin/bash
# rig-mirror-drift - say out loud when the repo stops matching the rig.
#
# `rig-carry-tools` keeps /mnt/mega/free-llm/devtools-stacks/litellm current with LXC 104, hourly.
# Nothing commits it. On 2026-09-13 that gap was four days and 267 lines in `model-plan` alone, and
# no mechanism on this rig would have mentioned it. This is that mechanism.
set -u

REPO="${PROJECTS_ROOT:-/mnt/mega}/free-llm"
MIRROR="$REPO/devtools-stacks"
BRIDGE_ENV=/opt/stacks/oh-telegram/.env
BRIDGE_STATE=/opt/stacks/oh-telegram/data/state.json
NTFY=http://localhost:8934/openhands
STALE_HOURS=3

# Output, not mechanism: rewritten on a timer, so a diff here is a clock and not a bug.
ROLLING="usage.json guard.json quality-index.json reliability.json providers-state.json health.json bench.json bench-big.json"

chat() {
    [ -f "$BRIDGE_STATE" ] || return 0
    python3 - "$BRIDGE_STATE" <<'PY' 2>/dev/null
import json, sys
try:
    paired = (json.load(open(sys.argv[1], encoding="utf-8")) or {}).get("paired") or []
except Exception:
    paired = []
groups = [c for c in paired if str(c).startswith("-")]
print((groups or paired or [""])[0])
PY
}

# Best-effort, always: a notification that fails must not fail the check.
tell() {
    text="$1"
    where=$(chat)
    if [ -x /usr/local/bin/rig-notify ] && [ -n "$where" ]; then
        LITELLM_ENV="$BRIDGE_ENV" /usr/local/bin/rig-notify --quiet --to "$where" "$text" && return 0
    fi
    token=$(sed -n 's/^TG_BOT_TOKEN=//p' "$BRIDGE_ENV" 2>/dev/null | head -1)
    if [ -n "$token" ] && [ -n "$where" ]; then
        curl -s -m 10 "https://api.telegram.org/bot$token/sendMessage" \
             -d "chat_id=$where" --data-urlencode "text=$text" > /dev/null 2>&1
    fi
    curl -s -m 10 -H 'Title: rig-mirror-drift' -H 'Tags: warning' \
         -d "$(printf '%s' "$text" | cut -c1-900)" "$NTFY" > /dev/null 2>&1
    return 0
}

if [ ! -d "$REPO/.git" ]; then
    echo "no git tree at $REPO - nothing to compare"
    exit 0
fi

# 1. What the mirror holds that git does not.
changed=$(git -C "$REPO" status --porcelain -- devtools-stacks 2>/dev/null | awk '{print $NF}')
tools=""
rolling=""
for path in $changed; do
    name=$(basename "$path")
    case " $ROLLING " in
        *" $name "*) rolling="$rolling $name"; continue ;;
    esac
    tools="$tools $path"
done
n_tools=$(printf '%s' "$tools" | wc -w)
n_rolling=$(printf '%s' "$rolling" | wc -w)

# 2. Whether the carrier that fills the mirror is still running.
newest=$(find "$MIRROR/litellm" -type f -not -name '*.bak-*' -printf '%T@\n' 2>/dev/null | sort -n | tail -1)
age_h=-1
if [ -n "$newest" ]; then
    age_h=$(( ( $(date +%s) - ${newest%.*} ) / 3600 ))
fi

echo "uncommitted: $n_tools tool/config, $n_rolling rolling; carrier last wrote ${age_h}h ago"

alarm=""
if [ "$n_tools" -gt 0 ]; then
    alarm="$(printf '%s' "$tools" | tr ' ' '\n' | grep -v '^$' | sed 's|devtools-stacks/||' | head -12 | tr '\n' ' ')"
    alarm="the repo is behind the rig: $n_tools mirrored tool/config file(s) uncommitted - $alarm"
fi
if [ "$age_h" -gt "$STALE_HOURS" ] || [ "$age_h" -lt 0 ]; then
    stale="rig-carry-tools has not written the mirror for ${age_h}h (hourly timer on the hypervisor)"
    alarm="${alarm:+$alarm; }$stale"
fi

if [ -n "$alarm" ]; then
    echo "[!!] $alarm" >&2
    tell "$alarm"
    exit 1
fi

echo "mirror and repo agree"
'''

UNIT = """[Unit]
Description=Report when the repo stops matching the live rig

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-mirror-drift
TimeoutStartSec=300
"""

TIMER = """[Unit]
Description=Daily check that the mirror is committed and the carrier is alive

[Timer]
OnCalendar=*-*-* 09:20:00
AccuracySec=5min
Persistent=true

[Install]
WantedBy=timers.target
"""


def main():
    if os.path.exists(TOOL):
        current = io.open(TOOL, encoding="utf-8").read()
        if current == BODY:
            print("already installed: %s is the body this patch writes - nothing to do" % TOOL)
        else:
            io.open(BACKUP, "w", encoding="utf-8", newline="\n").write(current)
            print("  kept the previous script as %s" % BACKUP)

    tmp = TOOL + ".tmp-mirror-drift"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(BODY)
        fh.flush()
        os.fsync(fh.fileno())
    check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("refusing to install: bash -n rejected the new script\n" + check.stderr)
    os.chmod(tmp, 0o755)
    os.replace(tmp, TOOL)
    print("  wrote %s" % TOOL)

    for path, text in (("/etc/systemd/system/rig-mirror-drift.service", UNIT),
                       ("/etc/systemd/system/rig-mirror-drift.timer", TIMER)):
        io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    subprocess.run(["systemctl", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "enable", "--now", "rig-mirror-drift.timer"], check=False)
    print("  enabled rig-mirror-drift.timer (daily, 09:20)")

    done = subprocess.run([TOOL], capture_output=True, text=True)
    print("  first run: " + ((done.stdout or done.stderr or "").strip().split("\n")[-1][:200]))


if __name__ == "__main__":
    main()
