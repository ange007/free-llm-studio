#!/usr/bin/env python3
"""rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours.

Measured 2026-09-29: agent-canvas was recreated at 04:26:39 UTC (docker `State.StartedAt`,
`RestartCount` 0), most likely by an `oh-provision` run during rig-core step 00. The four rooms
running at that instant were all left `paused` by OpenHands and nothing resumed them for up to 6
hours - `canvas-lane-follow`'s existing `resume_held_rooms()`/`resume_infra_error_rooms()` never fire
for this case (the first only runs after a systemic lane-pause lift, the second only looks at `error`),
and `oh-provision` step 6 recreates agent-canvas unconditionally, whether or not a room is running
under it.

Two independent, idempotent patches:

1. `canvas-lane-follow` gains `resume_canvas_restart_paused_rooms()`: resumes a `paused` room whose
   `updated_at` falls near agent-canvas's own `State.StartedAt`, that `actions.log` does not show a
   person stopping around that moment, and that is still the latest attempt of its own task - through
   the same `/api/dash/room` `run` path a person's panel click takes, at most once per canvas start per
   room. Wired into `main()` alongside the existing `resume_infra_error_rooms()`.
2. `oh-provision` step 6 refuses to recreate agent-canvas while any room is `running` unless `--force`
   is given (printing the running rooms), and a new step 7a runs `canvas-lane-follow` once right after
   the canvas answers healthy whenever this run did bring it up - so a room this exact run paused is
   resumed immediately rather than waiting for the next timer tick.

Anchored on exact text, each anchor required to occur exactly once in its target before anything is
written. `bash -n` validates the shell target before it is written; `ast.parse` is not applicable to
`canvas-lane-follow` in the sense of catching a bad edit at write time either, so its result is also
re-read and `ast.parse`d after the write, same as the shell target is `bash -n`-checked after.
`.bak-<slug>` sits beside each changed file; the write is `os.replace` after `fsync`, keeping the
original file's mode. Neither file needs a service restart - both are one-shot scripts read fresh on
each invocation (a systemd timer for the first, run by hand for the second).

    python3 rig/.a-canvas-restart-leaves-every-running-room-paused-for-hours.py \\
        [canvas-lane-follow-path] [oh-provision-path]

Defaults to this rig's own live paths, `/usr/local/bin/canvas-lane-follow` and
`/usr/local/bin/oh-provision`. Pass the repository's own two paths to apply the identical fix to the
tracked copies `oh-provision` itself installs from.
"""
import ast
import hashlib
import os
import subprocess
import sys
import tempfile

CLF_PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/canvas-lane-follow"
OHP_PATH = sys.argv[2] if len(sys.argv) > 2 else "/usr/local/bin/oh-provision"
SLUG = "a-canvas-restart-leaves-every-running-room-paused-for-hours"
CLF_MARK = "resume_canvas_restart_paused_rooms"
OHP_MARK = "canvas_running_rooms"


CLF_EDITS = [
    (
        """* **the allowance came back** - the pause file goes away by itself and one message says so.

A room already running keeps the lane it was created with: a conversation's model cannot be changed from
outside. So rooms on a lane the guard now calls unusable are only named here - deciding to discard nine hours
of work is a person's call, not a timer's.

Nothing here acts on a stale file: if the snapshot is older than ninety minutes the push is what is broken,
and following a stale recommendation would be worse than following none.
\"\"\"
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request""",
        """* **the allowance came back** - the pause file goes away by itself and one message says so.
* **the canvas itself restarted** - `agent-canvas` is one container serving every open room, and
  recreating it (a redeployed image, a rewritten `.env`, a re-run `oh-provision`) drops every open
  connection at once; OpenHands settles each room that was `running` at that instant into `paused`,
  indistinguishable from a person's own stop click in `execution_status` alone. Measured
  2026-09-29 (rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours): four
  rooms sat `paused` for up to 6 hours after exactly that happened, because nothing here had ever asked
  "did the canvas do this, or did a person?". `resume_canvas_restart_paused_rooms()` now does.

A room already running keeps the lane it was created with: a conversation's model cannot be changed from
outside. So rooms on a lane the guard now calls unusable are only named here - deciding to discard nine hours
of work is a person's call, not a timer's.

Nothing here acts on a stale file: if the snapshot is older than ninety minutes the push is what is broken,
and following a stale recommendation would be worse than following none.
\"\"\"
import calendar
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request""",
    ),
    (
        """PANEL_TOKEN_FILE = "/var/lib/review-server/panel-token\"""",
        """PANEL_TOKEN_FILE = "/var/lib/review-server/panel-token"

# `review-server`'s own `note_action()` writes every panel action here, one line each - the one place a
# person's own "stop" click through the panel is already on record. Read, never written, from this file.
ACTIONS_LOG = "/var/lib/review-server/actions.log\"""",
    ),
    (
        """        else:
            say("  %s stayed: %s" % (cid[:8], str(answer.get("error"))[:80]))
    return started


def main():""",
        """        else:
            say("  %s stayed: %s" % (cid[:8], str(answer.get("error"))[:80]))
    return started


# ------------------------------------------------------- a canvas (re)start pauses every running room
#
# rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours. Measured 2026-09-29:
# agent-canvas recreated at 04:26:39 UTC (docker `State.StartedAt`, `RestartCount` 0) and the four rooms
# running at that instant - aa43442d (kontrl-tariff-34), 819c0fc8 (pie-js-04), 53e766fa
# (foundation-test-13), 479478ed (vicus-prod-47) - were all left `paused` by OpenHands. Nothing here ever
# resumed them: `resume_held_rooms()` above only fires from the "a systemic lane pause just lifted"
# branch, which never happened that night, and `resume_infra_error_rooms()` only ever looks at `error`,
# never `paused`. The operator resumed three by hand at ~13:45 UTC; the fourth, 479478ed, was by then
# superseded - 8d7a5ef7 already continues vicus-prod-47's own branch.
CANVAS_CONTAINER = os.environ.get("CANVAS_CONTAINER", "agent-canvas")

# Either side of agent-canvas's own `State.StartedAt` a `paused` room's `updated_at` still counts as
# "this restart did it" - wide enough to cover the bridge's own retry backoff around the drop
# (rig-host-2026-09-28 measured its "Max retries exceeded" lines spanning fifteen seconds across four
# rooms), narrow enough that a room paused an hour earlier for an unrelated reason is left alone.
CANVAS_RESTART_WINDOW = 15 * 60


def canvas_started_at(container=CANVAS_CONTAINER):
    \"\"\"Epoch seconds `container` last started (`docker inspect ... State.StartedAt`), or `None` when
    docker cannot say - no docker on this host, the container gone, an unparseable stamp. Every caller
    must treat `None` as "cannot tell", never as "just started" or "long up".\"\"\"
    try:
        out = subprocess.run(["docker", "inspect", container, "--format", "{{.State.StartedAt}}"],
                             capture_output=True, text=True, timeout=30)
    except Exception:                                              # noqa: BLE001
        return None
    return _epoch((out.stdout or "").strip())


def _epoch(stamp):
    \"\"\"A canvas `...Z` timestamp (`created_at`, `updated_at`, `docker inspect`'s own `State.StartedAt`)
    as epoch seconds, read as the UTC it says it is - `None` for anything unparseable or empty. Not
    `review-server`'s own `time.mktime` shortcut for the same field (which treats the stamp as the
    host's local clock and is only numerically right when the host happens to run UTC): this and
    `canvas_started_at()` above are compared directly against each other, so both go through the same,
    correctly-UTC, conversion.\"\"\"
    cleaned = str(stamp or "").replace("Z", "").split(".")[0]
    if not cleaned:
        return None
    try:
        return calendar.timegm(time.strptime(cleaned, "%Y-%m-%dT%H:%M:%S"))
    except Exception:                                              # noqa: BLE001
        return None


def _person_stopped_around(cid, when, window=CANVAS_RESTART_WINDOW):
    \"\"\"True when `ACTIONS_LOG` records a `room stop` for `cid` within `window` seconds of `when` - a
    person's own panel click (`review-server`'s `note_action`, written on every accepted stop, not only
    a refused one), which must stay paused whatever else lines up. Its lines carry the host's own local
    clock (`note_action`'s bare `time.strftime`, no timezone) rather than `_epoch()`'s UTC, so this
    inverts them with `time.mktime` instead - the correct inverse of an unqualified `strftime("now")`.
    Reads the tail only: the file only grows, and a stop from months ago cannot be about a pause that
    just happened. An unreadable log answers True, never False - when this cannot tell, the safe
    direction is to leave the room exactly as found rather than to resume one a person may have stopped
    on purpose.\"\"\"
    try:
        with io.open(ACTIONS_LOG, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-4000:]
    except OSError:
        return True
    marker = "room stop " + cid
    for line in lines:
        if marker not in line:
            continue
        try:
            at = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
        except Exception:                                          # noqa: BLE001
            continue
        if abs(at - when) <= window:
            return True
    return False


def resume_canvas_restart_paused_rooms(guard, known):
    \"\"\"Resume a room OpenHands paused because agent-canvas (re)started under it, not because a person
    stopped it - through the same `/api/dash/room` `run` path a person's own panel click takes.

    Gated exactly like `resume_infra_error_rooms()` above: a usable lane must actually answer, or a
    resumed room burns its first step on one that cannot serve it. A `paused` room only counts when its
    own `updated_at` falls within `CANVAS_RESTART_WINDOW` of agent-canvas's own `State.StartedAt`
    (`canvas_started_at()`) - a room paused for some other reason, long before or after, is left alone -
    and only when it is still the *latest* attempt of its own task: a room superseded by a newer one
    tagged with the same task (an heir already continuing the branch) is left exactly where it is,
    never resumed alongside its own successor. At most once per canvas start per room, tracked in
    `known["canvas_restart_resumes"]` keyed by the `State.StartedAt` this pass acted on - a second pass
    against the same start is a no-op, and a later, different canvas start may resume the same room
    again if it happens to be paused by that one too.
    \"\"\"
    if not (guard.get("usable_lanes") or []):
        return []
    if guard.get("recommended_unfit") or int(guard.get("paused_until") or 0) > time.time():
        return []
    started_at = canvas_started_at()
    if started_at is None:
        return []                                                  # cannot tell when the canvas last came up
    started_key = "%d" % int(started_at)
    try:
        rooms = req("/conversations/search?limit=20").get("items") or []
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] could not list rooms for the canvas-restart resume: %s" % str(error)[:60])
        return []

    # The task's own latest attempt, by `created_at` - a room with no `task` tag names no task and is
    # never anybody's "latest" (nor ours to restart at all, below).
    latest_by_task = {}
    for room in rooms:
        task = (room.get("tags") or {}).get("task")
        if not task:
            continue
        created = _epoch(room.get("created_at")) or 0
        if task not in latest_by_task or created >= latest_by_task[task][1]:
            latest_by_task[task] = (room["id"], created)

    resumes = known.setdefault("canvas_restart_resumes", {})
    resumed = []
    for room in rooms:
        if room.get("execution_status") != "paused":
            continue
        cid = room["id"]
        task = (room.get("tags") or {}).get("task")
        if not task:
            continue                                              # not ours to restart
        latest_cid, _created = latest_by_task.get(task, (None, -1))
        if latest_cid != cid:
            say("  %s (%s) is superseded by %s - left paused" % (cid[:8], task, str(latest_cid)[:8]))
            continue
        updated = _epoch(room.get("updated_at") or room.get("created_at"))
        if updated is None or abs(updated - started_at) > CANVAS_RESTART_WINDOW:
            continue                                              # paused for some other reason
        if resumes.get(cid) == started_key:
            continue                                              # already handled this canvas start
        if _person_stopped_around(cid, started_at):
            say("  %s (%s) was stopped by a person around the same time - left paused" % (cid[:8], task))
            continue
        try:
            answer = _run_room(cid)
        except Exception as error:                                # noqa: BLE001
            say("  [!!] %s not resumed after the canvas restart: %s" % (cid[:8], str(error)[:70]))
            continue
        if answer.get("ok"):
            resumes[cid] = started_key
            save(known)
            resumed.append((cid[:8], task))
            say("  resumed %s (%s) - paused when agent-canvas (re)started" % (cid[:8], task))
        else:
            say("  %s stayed: %s" % (cid[:8], str(answer.get("error"))[:80]))

    if resumed:
        tell("*Rooms resumed after the canvas restarted.* agent-canvas came back up and left these rooms "
             "paused with nobody having stopped them - resumed the same way the panel's own button "
             "does:\\n" + "\\n".join("- `%s` - %s" % row for row in resumed))
    return resumed


def main():""",
    ),
    (
        """    # Past this point the guard has already said a lane answers (the pause/unfit branches above both
    # returned before here), so it is safe to resume a room that only fell over because the gateway was
    # briefly unreachable - rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving.
    # `resume_infra_error_rooms()` says its own outcome, per room, as it happens.
    resume_infra_error_rooms(guard, known)""",
        """    # Past this point the guard has already said a lane answers (the pause/unfit branches above both
    # returned before here), so it is safe to resume a room that only fell over because the gateway was
    # briefly unreachable - rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving.
    # `resume_infra_error_rooms()` says its own outcome, per room, as it happens.
    resume_infra_error_rooms(guard, known)
    # Same reasoning, a different cause: a room the canvas itself paused mid-step by restarting under
    # it - rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours.
    resume_canvas_restart_paused_rooms(guard, known)""",
    ),
]


OHP_EDITS = [
    (
        """# Default is a dry run: it prints what it would do and changes nothing. Pass --apply to act, and --force to
# overwrite a stack that already exists (without it, existing stacks are left alone — a live rig is not
# something to restore over by accident).
#
# What it cannot do, and says so at the end: mount MEGA, obtain a Telegram bot token or an LLM key that the
# mirror does not carry, create DNS or traefik routes, or clone the projects that live under /workspace.""",
        """# Default is a dry run: it prints what it would do and changes nothing. Pass --apply to act, and --force to
# overwrite a stack that already exists (without it, existing stacks are left alone — a live rig is not
# something to restore over by accident) — and, since rig-canvas-2026-09-29, also to recreate agent-canvas
# while a room is running there (step 6 refuses that and prints the running rooms without it; either way,
# once the canvas answers healthy again this runs canvas-lane-follow once to resume anything this exact run
# left paused, rather than waiting for the next timer tick).
#
# What it cannot do, and says so at the end: mount MEGA, obtain a Telegram bot token or an LLM key that the
# mirror does not carry, create DNS or traefik routes, or clone the projects that live under /workspace.""",
    ),
    (
        """step "6. bring the stacks up"
for name in $ORDER; do
  [ -d "$STACKS_DIR/$name" ] || continue
  compose=$(ls "$STACKS_DIR/$name"/{docker-compose.yml,compose.yaml,compose.yml} 2>/dev/null | head -1)
  [ -n "$compose" ] || { echo "  skipped: $name (no compose file)"; continue; }
  act "$name up -d --build" docker compose -f "$compose" up -d --build
done""",
        """# Rooms `running` right now, one `<cid8> <task>` per line, straight from the canvas API rather than the
# panel - so this still works on a host where review-server is down. Empty output, never a failure: a
# canvas that will not answer is not "safe to recreate", it is "nothing this could see running", and the
# guard below only ever acts on what it could see.
canvas_running_rooms() {
  curl -sf 'http://127.0.0.1:8000/api/conversations/search?limit=50' 2>/dev/null | python3 -c '
import json, sys
try:
    items = (json.load(sys.stdin) or {}).get("items") or []
except Exception:
    items = []
for room in items:
    if room.get("execution_status") == "running":
        print("%s %s" % (str(room.get("id") or "")[:8], (room.get("tags") or {}).get("task") or "?"))
' 2>/dev/null
}

step "6. bring the stacks up"
# rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours: `docker compose up
# -d --build` below recreates agent-canvas whenever its compose config has moved since the last run - a
# rewritten .env (step 5c), a reinstalled hook, a mirror that moved - whether or not this run meant to
# touch the canvas at all, and every open connection drops with it. Measured 2026-09-29: agent-canvas
# recreated at 04:26:39 UTC mid-provision, leaving four running rooms `paused` for up to 6 hours with
# nothing here ever having asked whether a room was running first. `--force` already means "overwrite a
# stack that exists" (step 1); here it also means "recreate agent-canvas even though a room is running".
CANVAS_WAS_UP=0
command -v docker >/dev/null 2>&1 && docker inspect agent-canvas >/dev/null 2>&1 && CANVAS_WAS_UP=1
CANVAS_RUNNING_ROOMS=""
CANVAS_SKIPPED=0
[ "$CANVAS_WAS_UP" = 1 ] && CANVAS_RUNNING_ROOMS=$(canvas_running_rooms)
if [ -n "$CANVAS_RUNNING_ROOMS" ] && [ "$FORCE" != 1 ]; then
  echo "  [!!] agent-canvas has rooms running - refusing to recreate it (--force to do it anyway):"
  echo "$CANVAS_RUNNING_ROOMS" | sed 's/^/        /'
  NEW_ORDER=""
  for s in $ORDER; do
    [ "$s" = agent-canvas ] && continue
    NEW_ORDER="$NEW_ORDER $s"
  done
  ORDER=$NEW_ORDER
  CANVAS_SKIPPED=1
elif [ -n "$CANVAS_RUNNING_ROOMS" ]; then
  echo "  [!!] --force given: recreating agent-canvas with rooms running:"
  echo "$CANVAS_RUNNING_ROOMS" | sed 's/^/        /'
fi
for name in $ORDER; do
  [ -d "$STACKS_DIR/$name" ] || continue
  compose=$(ls "$STACKS_DIR/$name"/{docker-compose.yml,compose.yaml,compose.yml} 2>/dev/null | head -1)
  [ -n "$compose" ] || { echo "  skipped: $name (no compose file)"; continue; }
  act "$name up -d --build" docker compose -f "$compose" up -d --build
done""",
    ),
    (
        """act "oh-apply-config" bash -c "/usr/local/bin/oh-apply-config"

step "7b. models: the service-selection wizard\"""",
        """act "oh-apply-config" bash -c "/usr/local/bin/oh-apply-config"

step "7a. resume rooms this run left paused"
# canvas-lane-follow's own resume_canvas_restart_paused_rooms() (rig-canvas-2026-09-29) compares
# agent-canvas's own `State.StartedAt` against each room's `updated_at` and `actions.log`, so it already
# knows not to touch a room a person stopped on purpose - nothing here decides that twice, this only
# triggers the same pass a person would otherwise wait up to a timer tick for. Skipped when agent-canvas
# was not brought up at all this run: a truly fresh host has nothing paused to find, and the guard above
# having refused it means there is nothing this run did to a room in the first place.
if [ "$CANVAS_WAS_UP" = 1 ] && [ "$CANVAS_SKIPPED" != 1 ]; then
  act "canvas-lane-follow (resumes a room this restart left paused)" /usr/local/bin/canvas-lane-follow
else
  echo "  skipped: agent-canvas was not (re)started this run"
fi

step "7b. models: the service-selection wizard\"""",
    ),
]


def apply_edits(path, edits, mark, validate):
    text = open(path, encoding="utf-8").read()
    if mark in text:
        print("%s: already installed, nothing to do (md5 %s)"
              % (path, hashlib.md5(text.encode()).hexdigest()[:8]))
        return
    for old, new in edits:
        n = text.count(old)
        if n != 1:
            sys.exit("%s: anchor miss (%d matches): %r" % (path, n, old[:70]))
        text = text.replace(old, new, 1)
    validate(text)
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(path, encoding="utf-8") as src, open(bak, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(path).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    check = open(path, encoding="utf-8").read()
    if check.count(mark) < 1:
        sys.exit("%s: post-install assertion failed - marker %r not found after write" % (path, mark))
    print("%s: installed, md5 %s" % (path, hashlib.md5(check.encode()).hexdigest()[:8]))


def _validate_python(text):
    ast.parse(text)


def _validate_shell(text):
    proc = subprocess.run(["bash", "-n"], input=text.encode(), capture_output=True, timeout=30)
    if proc.returncode != 0:
        sys.exit("bash -n failed: %s" % proc.stderr.decode("utf-8", "replace")[:400])


def main():
    apply_edits(CLF_PATH, CLF_EDITS, CLF_MARK, _validate_python)
    apply_edits(OHP_PATH, OHP_EDITS, OHP_MARK, _validate_shell)


if __name__ == "__main__":
    main()
