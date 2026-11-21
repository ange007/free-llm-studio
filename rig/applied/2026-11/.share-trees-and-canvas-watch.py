# -*- coding: utf-8 -*-
"""Two artefacts the mirror carries and no installer restores, and one that is in no mirror at all.

**`/usr/local/share`.** `stacks-backup` deliberately collects two trees out of `/usr/local/share`
and says why in its own comments - `review-panel`, because "a mirror holding review-server and not
these is not a restore", and `oh-skills`, because "01-workspace.md is rendered from this template,
so the template is what must survive". Both arrive in the mirror. **Nothing puts either back.**
`oh-provision` restores stacks, host scripts, `/etc/openhands`, both skill trees, the sub-agents,
the canvas workspace and the systemd units, and has no step that writes `/usr/local/share` at all.
Findings 9 and 10 of `rig-repo-05-core-and-canvas.md`, open since 2026-09-10:

    -- 4b1. the workspace skill from a template ...
      [!!] the template /usr/local/share/oh-skills/01-workspace.md.tmpl is missing
    /static/panel.css -> 404 25b
    /static/panel.js  -> 404 25b

so on a fresh host `oh-workspace-skill` cannot render `01-workspace.md` - the file that tells every
room what this rig's projects are - and `/dash` answers 200 with an unstyled page that does not
work. New `oh-provision` step 3b, placed before step 4 so the skills tree is filled before anything
renders into it, and before step 5's `review-server` restart.

**`canvas-watch`.** Live on LXC 109 on a 15-minute timer since 2026-09-08, with its own verdicts in
the journal -

    canvas-watch[76979]: час роботи: 9.2 г | тиша: невідома | список: 0.00 с
    canvas-watch[76979]: нічого не роблю: працює менше 24 годин

- and in **no repository, no mirror and no installer**. `stacks-backup`'s tool list does not name
it, so the file has never reached the mirror, and neither have `canvas-watch.service` or
`canvas-watch.timer`. It is the fourth artefact of this shape `rig-repo-05` has recorded, after the
canvas LLM profiles, the MCP servers and the canvas `gitconfig`. It is not dead: `rig-overseer-18`
counts it among the sub-hourly units, `log.md` documents the rule it enforces, and it is the tool
that stops the canvas being restarted while three agents are mid-step.

**And the same thing is true of two units this task's own acceptance names.** Looking for
`canvas-watch`'s units found that `canvas-lane-follow.{service,timer}` and
`room-outcome-audit.{service,timer}` are live on 109 (since 2026-09-07) and in no mirror either.
So a fresh rig installs both executables - `oh-provision` step 2 copies every `host-scripts/*` -
and then never runs either of them. That is the missing half of `rig-repo-05`'s own finding about
`model-bootstrap`: the fourth pass measured a fresh rig whose two agent lanes both answered `402`,
watched `model-guard` + `canvas-lane-follow` recover it by hand, and wrote *"nothing in provisioning
does that, and nothing says it is owed"*. `model-guard` is the core's and `install.sh` already
enables it; `canvas-lane-follow` is the rig's, and this is what enables it.

**And one more of the same shape, found the same way: `systemd/rig-dropins/`.** Step 5's loop is
`for f in "$MIRROR"/systemd/*; do [ -f "$f" ] || continue` - files only - and `rig-dropins` is a
directory, so it has never been installed by anything. What is in it is the **rig half of the
`model-watch` split** that `rig-repo-05`'s "four real seams" asked for, working exactly as designed
on 109 today: the core unit measures and writes `/var/lib/model-watch/report.json`, and
`model-watch-notify.conf` is the `ExecStartPost` where *this* rig decides who to tell. On a fresh
host that one line never lands, so the rig measures its models every day and tells nobody - both
halves installed, nothing joining them. Step 5 now installs drop-ins too, deriving the unit from
the file name and verifying it exists at each step rather than guessing.

This script only wires the two installers. `canvas-watch` itself and all six unit files are
committed beside it, taken byte-identical off 109 and checked by sha256 after the copy.
"""
import argparse
import os
import subprocess
import sys
import tempfile

SLUG = ".bak-share-trees-and-canvas-watch"


# ---------------------------------------------------------------- oh-provision: the share trees
PROV_STEP_GUARD = 'step "3b. the two /usr/local/share trees'
PROV_STEP_OLD = '''
step "4. skills, subagents, the canvas policy"'''
PROV_STEP_NEW = '''
step "3b. the two /usr/local/share trees the mirror carries and nothing has ever restored"
# `stacks-backup` collects both of these on purpose and says why in its own comments, and no
# installer has ever put either back - findings 9 and 10 of rig-repo-05-core-and-canvas.md, open
# since 2026-09-10 and re-measured on every fresh host since:
#     [!!] the template /usr/local/share/oh-skills/01-workspace.md.tmpl is missing
#     /static/panel.css -> 404 25b
# Without the first, `oh-workspace-skill` (called by oh-apply-config step 4b1) cannot render
# /root/.openhands-canvas/skills/01-workspace.md, which is where a room learns what this rig's
# projects are. Without the second, /dash answers 200 and renders an unstyled page that does not
# work - the document arrives, the application does not.
#
# Before step 4 on purpose: that step fills the skills tree, and step 5 restarts review-server.
# `.bak-*` is skipped for the reason stacks-backup skips it - there are a dozen of those beside the
# one file that matters, and they are somebody's undo rather than the artefact.
for tree in oh-skills review-panel; do
  if [ ! -d "$MIRROR/$tree" ]; then
    echo "  skipped: $tree (not in the mirror)"
    continue
  fi
  act "directory /usr/local/share/$tree" mkdir -p "/usr/local/share/$tree"
  for f in "$MIRROR/$tree"/*; do
    [ -f "$f" ] || continue
    base=$(basename "$f")
    case "$base" in *.bak*|*~) continue ;; esac
    act "$tree/$base" install -m 0644 "$f" "/usr/local/share/$tree/$base"
  done
done

step "4. skills, subagents, the canvas policy"'''

# ---------------------------------------------------------------- oh-provision: enable the timer
PROV_DROPIN_OLD = '''act "daemon-reload" systemctl daemon-reload'''
PROV_DROPIN_NEW = '''# The loop above takes files only, and `systemd/rig-dropins/` is a directory - so nothing has ever
# installed it, and what lives in it is the **rig half of the `model-watch` split**:
#
#     # The rig's half, as a drop-in: the core unit measures and writes a report; this is where
#     # **this** rig decides who to tell. Another deployment drops a different file here, or none.
#     [Service]
#     ExecStartPost=/usr/local/bin/model-watch-notify
#
# That is `rig-repo-05`'s second seam working exactly as designed - and on a fresh host the drop-in
# never lands, so the rig measures its models every day and tells nobody, silently. Both halves
# were already installed by step 2; only the one line that joins them was missing.
#
# The unit a drop-in belongs to is derived rather than stated, and checked at every step: for
# `model-watch-notify.conf`, `model-watch-notify.service` is looked for first and `model-watch.service`
# second, and the leftover (`notify`) becomes the drop-in's own filename - which reproduces the live
# rig's `model-watch.service.d/notify.conf` exactly. A name that matches no unit is skipped and said
# aloud, never guessed at.
if [ -d "$MIRROR/systemd/rig-dropins" ]; then
  for f in "$MIRROR"/systemd/rig-dropins/*.conf; do
    [ -f "$f" ] || continue
    stem=$(basename "$f" .conf)
    unit=""; leaf="override"
    try="$stem"; rest=""
    while [ -n "$try" ]; do
      if [ -f "/etc/systemd/system/$try.service" ]; then
        unit="$try.service"; [ -n "$rest" ] && leaf="$rest"
        break
      fi
      case "$try" in
        *-*) rest="${try##*-}"; try="${try%-*}" ;;
        *)   try="" ;;
      esac
    done
    if [ -z "$unit" ]; then
      echo "  skipped: $stem.conf - no unit of that name is installed here"
      continue
    fi
    act "$stem.conf -> $unit.d/$leaf.conf" install -D -m 0644 "$f" \\
      "/etc/systemd/system/$unit.d/$leaf.conf"
  done
fi

act "daemon-reload" systemctl daemon-reload'''

PROV_TIMER_OLD = '''for t in shadow-snap shadow-mirror env-backup shared-map; do'''
PROV_TIMER_NEW = '''# Three more, all of which have just arrived in the mirror for the first time (see stacks-backup
# below) and none of which a fresh host has ever run:
#
#   canvas-watch        restarts agent-canvas, but only after 24 h of uptime *and* 30 min of silence
#                       proven from the event store on disk rather than from the API that would be
#                       timing out - so enabling it on a fresh host cannot interrupt a room.
#   canvas-lane-follow  moves the canvas's agent profiles off a lane model-guard has measured as
#                       dead. rig-repo-05's fourth pass measured a fresh rig whose agent lanes both
#                       answered 402 and recorded that "nothing in provisioning does that, and
#                       nothing says it is owed". This is what says it is owed.
#   room-outcome-audit  the third tool this task's own acceptance names.
#
# `model-guard`, the measurement the first two follow, is the core's and is already enabled by
# install.sh - so only the rig half was missing.
for t in shadow-snap shadow-mirror env-backup shared-map canvas-watch canvas-lane-follow \\
         room-outcome-audit; do'''

# ---------------------------------------------------------------- stacks-backup: carry canvas-watch
BACKUP_TOOL_OLD = '''         /usr/local/bin/model-watch-notify /usr/local/bin/canvas-lane-follow \\
         /usr/local/bin/room-outcome-audit \\'''
BACKUP_TOOL_NEW = '''         /usr/local/bin/model-watch-notify /usr/local/bin/canvas-lane-follow \\
         /usr/local/bin/room-outcome-audit \\
         /usr/local/bin/canvas-watch \\'''

BACKUP_UNIT_OLD = '''         /etc/systemd/system/stack-update.{service,timer}; do'''
BACKUP_UNIT_NEW = '''         /etc/systemd/system/stack-update.{service,timer} \\
         /etc/systemd/system/canvas-watch.{service,timer} \\
         /etc/systemd/system/canvas-lane-follow.{service,timer} \\
         /etc/systemd/system/room-outcome-audit.{service,timer}; do'''


def bash_ok(text):
    """`bash -n` over the whole file. A broken oh-provision is a host that cannot be provisioned."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8",
                                         newline="\n")
    try:
        handle.write(text)
        handle.close()
        done = subprocess.run(["bash", "-n", handle.name], capture_output=True, text=True,
                              check=False)
        if done.returncode != 0:
            raise SystemExit("  [!!] bash -n refused the result:\n%s" % done.stderr.strip())
    finally:
        os.unlink(handle.name)
    return True


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def write(path, text):
    bash_ok(text)
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-share-trees"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def apply_edits(path, guard, edits):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if guard in text:
        print("  %s: already patched ('%s' present) - skipped" % (os.path.basename(path), guard[:34]))
        return 0
    for old, new in edits:
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n%s"
                             % (path, old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    write(path, text)
    print("  %s: patched (backup at %s)" % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provision", action="append", default=[], help="a copy of oh-provision")
    parser.add_argument("--backup", action="append", default=[], help="a copy of stacks-backup")
    args = parser.parse_args()
    changed = 0
    for path in args.provision:
        changed += apply_edits(path, PROV_STEP_GUARD,
                               [(PROV_STEP_OLD, PROV_STEP_NEW),
                                (PROV_DROPIN_OLD, PROV_DROPIN_NEW),
                                (PROV_TIMER_OLD, PROV_TIMER_NEW)])
    for path in args.backup:
        changed += apply_edits(path, "/usr/local/bin/canvas-watch",
                               [(BACKUP_TOOL_OLD, BACKUP_TOOL_NEW),
                                (BACKUP_UNIT_OLD, BACKUP_UNIT_NEW)])
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
