#!/bin/sh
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
NTFY=http://localhost:8934/openhands
# A file COPY'd into an image is a snapshot: `up -d` does not rebuild, so a changed server.py sat on the host for a day while the
# container ran the old one. This rebuilds the service whose baked file differs and fails loudly if the container still differs.
BAKED=/usr/local/bin/baked-files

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

# Best-effort, always: a notification that fails must not fail the update. Through rig-notify only
# (rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel): it records the notice in the
# file the panel reads first, then tells the ONE destination the panel names (`notify_chat`, else the
# group), and posts ntfy as this always did. The direct Telegram fallback that used to follow is gone -
# rig-notify is the one channel, and with no token it now keeps the notice instead of dropping it.
tell() {
    PANEL_NTFY="$NTFY" /usr/local/bin/rig-notify --quiet --urgent --no-hold \
        --source stack-update --kind stack-update/images --category updates --ntfy --title stack-update \
        --tags package "$1"
    return 0
}

for dir in /opt/stacks/*/; do
    [ -f "$dir/compose.yaml" ] || [ -f "$dir/docker-compose.yml" ] || continue
    stack=$(basename "$dir")
    echo "$(date -Is) updating $dir" >> "$LOG"
    digests "$dir" > "$WORK/before"
    # `up -d` recreates the container when its image or config changed: for the bridge's stack that kills a running
    # goal-watch pass (status 137, 39 of 54 failed passes 2026-10), so it goes through the one quiesce helper.
    quiesce=""
    if [ "$stack" = "$(python3 /usr/local/lib/rigconf.py bridge)" ] && [ -x /usr/local/bin/goal-watch-quiesce ]; then
        quiesce="/usr/local/bin/goal-watch-quiesce run --"
    fi
    if ( cd "$dir" && docker compose pull -q && $quiesce docker compose up -d ) >> "$LOG" 2>&1; then
        if [ -x "$BAKED" ] && ! "$BAKED" sync --stacks "$(dirname "${dir%/}")" --stack "$stack" >> "$LOG" 2>&1; then
            echo "$(date -Is) BAKED FILE STILL DIFFERS $dir" >> "$LOG"
            printf '%s  a file baked into the image differs from the stack directory after a rebuild - see %s
' "$stack" "$LOG" >> "$CHANGES"
        fi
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
