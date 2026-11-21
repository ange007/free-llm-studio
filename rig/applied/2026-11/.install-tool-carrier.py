# -*- coding: utf-8 -*-
"""Nothing keeps the mirror's copy of the gateway tools current, so the agents review yesterday's code.

Measured: `/mnt/mega/free-llm/devtools-stacks/litellm/model-plan` is dated 2026-09-08 18:45 and contains
**zero** occurrences of `install_atomically` or `share_account_rates` - both written tonight. `stacks-backup`
copies `/opt/stacks` from LXC 109 (70 files, 3.9 MB) and never touches LXC 104, and nothing else writes that
directory: `grep -rln devtools-stacks/litellm /usr/local/bin` on 109 finds only readers
(`review-server`, `canvas-lane-follow`, `room-outcome-audit`).

The gateway container cannot write the mirror itself - it has no `/mnt/mega`. The hypervisor can reach
both, which is how every patch tonight travelled, so the carrier lives there: `pct pull` from 104,
`pct push` into 109's mirror path, once an hour.

What it carries: the tools and the two YAML files that describe the fleet, plus the JSON a reader needs to
make sense of them. What it must never carry: `/etc/litellm/.env`, which holds every provider key - the
exclusion is explicit, and the script refuses to run if the name ever appears in its own list.
"""
import io
import os
import subprocess

CARRIER = "/usr/local/bin/rig-carry-tools"

BODY = r'''#!/bin/bash
# rig-carry-tools - keep the MEGA mirror's copy of the gateway's tools current.
#
# The agents read the mirror, not the container, so a stale copy means a review of yesterday's code.
# Measured on 2026-09-09: the mirror's `model-plan` was 10 hours old and missing both fixes written that
# night. `stacks-backup` on LXC 109 does not reach LXC 104, and 104 has no `/mnt/mega` of its own; the
# hypervisor is the only place that can see both.
#
# `.env` is never carried. It holds every provider key, and the mirror is a cloud sync.
set -u

GATEWAY=104          # openwebui: the LiteLLM gateway
DEVTOOLS=109         # devtools: the container that mounts the MEGA share
DEST=/mnt/mega/free-llm/devtools-stacks/litellm
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

TOOLS="model-plan model-guard model-repair model-refusals model-daily-cap model-health model-prune
       model-widen model-watch model-autoroute model-context-bench model-probe policy-drift rig-notify
       litellm-reload litellm-unpin litellm-snapshot llm-verify llm-agent llm-stats
       provider-apply provider-discover provider-state provider-audit quality-index-build"
FILES="config.yaml providers.yaml providers-registry.json health.json usage.json guard.json bench.json
       bench-big.json quality-index.json reliability.json"

carried=0
for name in $TOOLS; do
    pct pull "$GATEWAY" "/usr/local/bin/$name" "$TMP/$name" --perms 644 2>/dev/null || continue
    pct push "$DEVTOOLS" "$TMP/$name" "$DEST/$name" --perms 644 2>/dev/null && carried=$((carried + 1))
done
for name in $FILES; do
    case "$name" in
        .env|*.env) echo "refusing to carry $name" >&2; exit 1;;
    esac
    pct pull "$GATEWAY" "/etc/litellm/$name" "$TMP/$name" --perms 644 2>/dev/null || continue
    pct push "$DEVTOOLS" "$TMP/$name" "$DEST/$name" --perms 644 2>/dev/null && carried=$((carried + 1))
done

# A key must not reach the mirror even by accident: check what we just wrote, and say so loudly.
if pct exec "$DEVTOOLS" -- grep -rlE 'sk-[a-zA-Z0-9]{20}|AIza[0-9A-Za-z_-]{33}|nvapi-[a-zA-Z0-9]{30}' \
        "$DEST" >/tmp/rig-carry-leak 2>/dev/null; then
    if [ -s /tmp/rig-carry-leak ]; then
        pct exec "$GATEWAY" -- /usr/local/bin/rig-notify \
            "a key-shaped string reached the mirror: $(tr '\n' ' ' < /tmp/rig-carry-leak)" || true
        echo "[!!] key-shaped strings in the mirror:" >&2
        cat /tmp/rig-carry-leak >&2
        exit 1
    fi
fi

echo "carried $carried file(s) from $GATEWAY to $DEST"
'''

io.open(CARRIER, "w", encoding="utf-8", newline="\n").write(BODY)
os.chmod(CARRIER, 0o755)

UNIT = """[Unit]
Description=Carry the gateway's tools into the MEGA mirror so the agents read current code

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-carry-tools
TimeoutStartSec=900
"""
TIMER = """[Unit]
Description=Hourly refresh of the mirror's copy of the gateway tools

[Timer]
OnBootSec=5min
OnUnitActiveSec=1h
AccuracySec=5min
Persistent=true

[Install]
WantedBy=timers.target
"""
io.open("/etc/systemd/system/rig-carry-tools.service", "w", encoding="utf-8", newline="\n").write(UNIT)
io.open("/etc/systemd/system/rig-carry-tools.timer", "w", encoding="utf-8", newline="\n").write(TIMER)
subprocess.run(["systemctl", "daemon-reload"], check=False)
subprocess.run(["systemctl", "enable", "--now", "rig-carry-tools.timer"], check=False)
print("  wrote %s and its hourly timer" % CARRIER)
done = subprocess.run([CARRIER], capture_output=True, text=True)
print("  " + ((done.stdout or done.stderr or "").strip().split("\n")[-1][:160]))
