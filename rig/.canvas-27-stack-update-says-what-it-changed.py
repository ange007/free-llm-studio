# -*- coding: utf-8 -*-
"""`stack-update` replaced the agent runtime three times and told nobody. Make it say what it moved.

Measured (`rig-canvas-27`): the canvas went 1.15.0 -> 1.16.0 -> 1.17.0 -> 1.18.0 between 2026-08-21 and
2026-09-12, each time at ~04:10 by `stack-update.timer`, and the only trace was a line in
`/var/log/stack-update.log` saying `Pulled`. Which *digest* was pulled, and which one it replaced, was
never written down anywhere - and the script's closing `docker image prune -f` then deleted the
predecessor, so the rollback disappeared with it. The three jumps were reconstructed afterwards only by
correlating prune output with ghcr.

Two things change here, and nothing else about what the script does:

1. **A durable record.** `/var/lib/stack-update/history.tsv` gets one line per image that actually moved:
   when, which stack, which image, the digest before, the digest after. That file survives the prune, so
   "put back what ran yesterday" stops being an archaeology exercise. It is the missing half of the
   rollback for every stack that is *not* pinned - and the pinned ones are pinned exactly because they
   should never produce a line here at all.

2. **A human hears about it the same morning.** The owner should learn that the thing running every room
   changed from a message, not from reading image labels during an incident.

On the channel: `rig-notify` is this rig's notifier, but it lives on LXC 104 and reads
`/etc/litellm/.env`, which does not exist on 109. So this calls `rig-notify` when it is there - with
`LITELLM_ENV` pointed at the bridge's own `.env`, which carries the same `TG_BOT_TOKEN` - and otherwise
falls back to the pair of channels 109 already has and `site-watch` already uses: the bridge's bot token
with the paired group from its `state.json`, and ntfy. Depending on `rig-notify` being installed here
would make the script go quiet on a rebuilt host, which is the failure this task is about.

`TG_ALLOWED_CHATS` in the bridge `.env` is empty on this rig, which is why the destination is resolved
from `state.json` and handed over as `--to` rather than left to `rig-notify` to find.

Idempotent: installs a fixed body, so running it twice leaves the same file. The previous script is kept
beside it as `.bak-canvas-27-stack-update-says-what-it-changed`, and the new one is refused unless
`sh -n` accepts it.
"""
import io
import os
import subprocess
import sys

SLUG = "canvas-27-stack-update-says-what-it-changed"
TARGET = "/usr/local/bin/stack-update.sh"

BODY = r'''#!/bin/sh
# Pull newer images for every compose stack here and recreate what changed, and say which digests moved.
#
# Replaces watchtower: containrrr/watchtower is unmaintained and its Docker
# API client (1.25) is rejected by Docker 29.x, which needs >= 1.40.
#
# What was wrong with the quiet version (rig-canvas-27): between 2026-08-21 and 2026-09-12 this script
# replaced the agent runtime three times - 1.15.0 -> 1.16.0 -> 1.17.0 -> 1.18.0 - and the log said only
# `Pulled`. The digest that was installed, and the one it replaced, were written nowhere, and the
# `docker image prune -f` at the end then deleted the predecessor. So now: every image that actually
# moves is recorded in HISTORY with both digests, and a person is told. A stack whose compose file names
# a digest cannot move at all, which is the point of the pins in agent-canvas, playwright-mcp and searxng.
set -u
LOG=/var/log/stack-update.log
HISTORY=/var/lib/stack-update/history.tsv
BRIDGE_ENV=/opt/stacks/oh-telegram/.env
BRIDGE_STATE=/opt/stacks/oh-telegram/data/state.json
NTFY=http://localhost:8934/openhands

[ -f "$LOG" ] && [ "$(stat -c%s "$LOG")" -gt 2097152 ] && mv "$LOG" "$LOG.1"
mkdir -p "$(dirname "$HISTORY")"
[ -f "$HISTORY" ] || printf 'when\tstack\timage\tfrom\tto\n' > "$HISTORY"

WORK=$(mktemp -d /tmp/stack-update.XXXXXX)
trap 'rm -rf "$WORK"' EXIT INT TERM
CHANGES="$WORK/changes"
: > "$CHANGES"

# Every image a stack declares, with the registry digest it currently resolves to here.
# `RepoDigests` and not `.Id`: only the first is a name a registry will answer to. A stack built on this
# host has no RepoDigest at all, prints `-` on both sides, and therefore never looks like a change - which
# is correct, `docker compose pull` cannot move it.
digests() {
    ( cd "$1" && docker compose config --images 2>/dev/null ) | while read -r image; do
        [ -n "$image" ] || continue
        found=$(docker image inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}' \
                "$image" 2>/dev/null)
        printf '%s\t%s\n' "$image" "${found:--}"
    done
}

# Where to write. TG_ALLOWED_CHATS is empty on this host, so the destination is the group the bridge is
# already paired with - the same answer `site-watch` reaches, by the same route.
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

# Best-effort, always: a notification that fails must not fail the update.
tell() {
    text="$1"
    where=$(chat)
    if [ -x /usr/local/bin/rig-notify ] && [ -n "$where" ]; then
        LITELLM_ENV="$BRIDGE_ENV" /usr/local/bin/rig-notify --quiet --urgent --to "$where" "$text" \
            && return 0
    fi
    token=$(sed -n 's/^TG_BOT_TOKEN=//p' "$BRIDGE_ENV" 2>/dev/null | head -1)
    if [ -n "$token" ] && [ -n "$where" ]; then
        curl -s -m 10 "https://api.telegram.org/bot$token/sendMessage" \
             -d "chat_id=$where" --data-urlencode "text=$text" > /dev/null 2>&1
    fi
    curl -s -m 10 -H 'Title: stack-update' -H 'Tags: package' \
         -d "$(printf '%s' "$text" | cut -c1-900)" "$NTFY" > /dev/null 2>&1
    return 0
}

for dir in /opt/stacks/*/; do
    [ -f "$dir/compose.yaml" ] || [ -f "$dir/docker-compose.yml" ] || continue
    stack=$(basename "$dir")
    echo "$(date -Is) updating $dir" >> "$LOG"
    digests "$dir" > "$WORK/before"
    if ( cd "$dir" && docker compose pull -q && docker compose up -d ) >> "$LOG" 2>&1; then
        digests "$dir" > "$WORK/after"
        awk -v stack="$stack" -v when="$(date -Is)" -v history="$HISTORY" '
            NR == FNR { was[$1] = $2; next }
            {
                from = ($1 in was) ? was[$1] : "-"
                if (from == $2) next
                printf "%s  %s\n    %s\n -> %s\n", stack, $1, from, $2
                printf "%s\t%s\t%s\t%s\t%s\n", when, stack, $1, from, $2 >> history
            }
        ' "$WORK/before" "$WORK/after" >> "$CHANGES"
    else
        echo "$(date -Is) FAILED $dir" >> "$LOG"
        printf '%s  the stack did not come up - see %s\n' "$stack" "$LOG" >> "$CHANGES"
    fi
done
docker image prune -f >> "$LOG" 2>&1
echo "$(date -Is) done" >> "$LOG"

# Nothing moved is the expected outcome on a rig whose load-bearing images are pinned, and it is not
# worth a message. Anything else is: an image the rig runs was replaced while nobody was watching, and
# that is precisely what went unnoticed three times.
if [ -s "$CHANGES" ]; then
    {
        echo "$(date -Is) CHANGED:"
        cat "$CHANGES"
    } >> "$LOG"
    tell "stack-update on $(hostname) replaced images this run:

$(cat "$CHANGES")
Recorded in $HISTORY - both digests, so it can be put back."
fi
'''


def install(path, text):
    tmp = path + ".tmp-%s" % SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, 0o755)
    os.replace(tmp, path)


before = io.open(TARGET, encoding="utf-8").read() if os.path.exists(TARGET) else ""
if before == BODY:
    print("  %s already carries this body - nothing to do" % TARGET)
    sys.exit(0)

check = TARGET + ".check-%s" % SLUG
io.open(check, "w", encoding="utf-8", newline="\n").write(BODY)
verdict = subprocess.run(["sh", "-n", check], capture_output=True, text=True)
os.unlink(check)
if verdict.returncode != 0:
    print("  [!!] refused, `sh -n` rejects it: %s" % verdict.stderr.strip()[:300])
    sys.exit(1)
print("  `sh -n` accepts it")

backup = TARGET + ".bak-%s" % SLUG
if before and not os.path.exists(backup):
    io.open(backup, "w", encoding="utf-8", newline="\n").write(before)
    print("  previous script kept at %s" % backup)
install(TARGET, BODY)
print("  installed %s (%d bytes)" % (TARGET, len(BODY)))
print("  the unit is unchanged: ExecStart still points at this path")
