"""`rigcore.panel.states` - the panel's one state vocabulary (docs/research/panel-redesign-2026-10-04/design.md,
section 1.2): nine states plus one transient one (`deciding`), and the rule that maps a rig record to one of them.

Pure rules, no I/O. Every page that shows a task or a room reads the answer from the API and draws it; no page
recomputes it. The answer carries a `state` key (the chip's class in `panel.css`), who acts next, and a reason
as a code plus the numbers to put in it - never a sentence, because the page owns the wording in both languages
(the same contract `provider_state` keeps).

`task_state(task, room)` follows the design's table, first match wins:

    merged > deciding > needs me > given up > paused > working > reviewing > mergeable > waiting > queued

Needs-me comes before given-up (a failing room that asks a question is unblocked by the answer) and paused comes
before working (a running room whose lane is out of quota is not making progress).

`room_state(room, now, thresholds)` is the same vocabulary for a live room, plus how long it has been quiet: the
owner's rule is "quiet" after 2 minutes and "stuck" after 15, overridable per lane (lead is slow by design).
"""
import re
import time

import rigcore.common.holds as _holds
import rigcore.common.hoststop as _hoststop
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.roomburn as _roomburn
import rigcore.common.scrub as _scrub
import rigcore.common.stale as _stale
import rigcore.common.taskfile as _taskfile
import rigcore.panel.stages as _stages

# `deciding` is not a stage of the work: it is the owner's own decision (merge, send back, overrule) being carried out by the
# rig, which can take minutes (`rigcore.panel.decisions`). It lasts until the outcome is written, then the task is `merged` or
# back where it was.
STATES = ("queued", "waiting", "working", "reviewing", "mergeable", "merged", "needs", "gaveup", "paused", "deciding")

# next actor, by state. `mergeable` is the owner's unless auto-merge is on for the project.
NEXT_ACTOR = {"needs": "owner", "gaveup": "owner", "mergeable": "owner", "merged": "nobody",
              "paused": "rig", "working": "rig", "reviewing": "rig", "waiting": "rig", "queued": "rig", "deciding": "rig"}

QUIET_MIN = 2              # no event for this long: "quiet"
STUCK_MIN = 15             # no event for this long: "stuck"
LIVE_STATUSES = _places.LIVE_ON_PANEL      # shown as live: the live flag of a room state
RUNS_STATUSES = _places.SAYS_RUNNING       # says it runs: the stall guard, the dead reading and the task judge (a paused room is live, but not one of these)
ACTIVE_STATUSES = _places.AWAKE_STATES   # a room that speaks for its task over any older attempt
FAILED_STATUSES = _places.FAILED_STATES                        # ... and so does a newer one that failed
BUSY_STATUSES = _places.BUSY_NOW
HANDS_ON_STATUSES = _places.HANDS_ON      # a room that may still write its branch: `continue` is refused while it is      # a room that is working now: what "busy" means, everywhere
ERROR_WINDOW_H = _stale.ERROR_HOLD_H     # an errored room nobody retries stays on the Now page this long - and holds its project

# `blocked_on:` words that name the owner as the one who has to act (a decision the rig cannot take).
OWNER_BLOCK = re.compile(r"(?i)^(owner|decision)\b|only the owner")

# What `parked.owner_hold_detail` can answer that is NOT the owner's park: a stage-0 branch carried to the last stage, and a green approved branch
# that waits for a merge - both have their own state below - and a task taken by hand (`held`: a person or an agent works it, the owner has nothing to decide;
# the card says "taken by ... until ..." from `owner_hold` itself). Every other kind (a park of any kind, the caps, the ladder, rejected rooms) is the owner's turn.
NOT_A_PARK = ("carried", "ready_unmerged", "held")

DEFAULT_THRESHOLDS = {"quiet_min": QUIET_MIN, "stuck_min": STUCK_MIN, "lanes": {}}

# A task the rig does not act on, because it opens no room in its project by itself: the rig's own repository (`own_repo`: a person starts a room
# there), a project the owner stopped (`project_paused` until they resume it, `project_held` until a time) or a task a person or an agent took by hand
# (`taken`). Its answer is `paused`, nobody's next move: it is not queued, and the rig has no work on it. `dash_tables` puts `stop` on every open row
# (`rooms.project_stop`); a task's own hold arrives as `owner_hold.kind == "held"`.
STOP_CODES = ("own_repo", "project_paused", "project_held", "project_off", "taken")
# `project_off` (nobody listed the project, or its level is off) and `own_repo` are the DISPATCHER's refusals: the bridge still runs a fix round there. A pause or
# a hold also refuses one (`admission.task_hold_refusal`).
DISPATCHER_ONLY = ("own_repo", "project_off")
# What such a task waits for when the rig would be the one to move it: a room to be started on it. A hold also refuses a fix round (`admission.task_hold_refusal`),
# the dispatcher's own refusal (`own_repo`) does not: the bridge still runs a fix round there. Everything else (a review, a look, a merge) is the bridge's and goes on.
WAITS_FOR_A_ROOM = ("queued", "depends_on", "blocked_on", "retry_rung", "released")
WAITS_FOR_A_ROOM_HELD = WAITS_FOR_A_ROOM + ("gate_failing", "fix_round_pending")


def _answer(state, code, actor=None, **vars_):
    return {"state": state, "next_actor": actor or NEXT_ACTOR[state], "reason": {"code": code, "vars": vars_}}


def stop_of(task):
    """`{code, who, why}` when the rig opens no room on this task by itself (see `STOP_CODES`), else `{}`."""
    stop = (task or {}).get("stop") or {}
    if stop.get("code") in STOP_CODES:
        return stop
    hold = (task or {}).get("owner_hold") or {}
    if hold.get("kind") == _holds.HELD:
        return {"code": "taken", "who": "", "why": str(hold.get("reason") or "")[:200]}
    return {}


def is_stopped(answer):
    """True for the answer of a task the rig does not act on (`STOP_CODES`)."""
    return ((answer or {}).get("reason") or {}).get("code") in STOP_CODES


def _as_stopped(answer, task):
    """The answer of a task whose project opens no room by itself: a task that waits for the rig to start a room is not the rig's work."""
    stop = stop_of(task)
    if not stop or answer["next_actor"] != "rig" or answer["state"] not in ("queued", "waiting"):
        return answer
    if answer["reason"]["code"] not in (WAITS_FOR_A_ROOM if stop["code"] in DISPATCHER_ONLY else WAITS_FOR_A_ROOM_HELD):
        return answer
    return _answer("paused", stop["code"], "nobody", who=str(stop.get("who") or "")[:60], why=str(stop.get("why") or "")[:200])


def reviving(row):
    """`{tries, of}` while the bridge's stall guard is working a room that says it runs (its tries are on the row as `stall_tries`, `stall_of`, and it has
    not given up: `stall_gave_up`; `panel.stores.stall_of` is the one reader), else None. Silence is not the end while the guard still has a try left:
    the rig acts, nothing is asked of the owner (2026-10-24, room 6b7cf896: given up on the card for 28 minutes of the guard's two revives)."""
    if str(row.get("status") or "").lower() not in RUNS_STATUSES or row.get("stall_gave_up"):
        return None
    tries = int(row.get("stall_tries") or 0)
    return {"tries": tries, "of": max(int(row.get("stall_of") or 0), tries)} if tries > 0 else None


def room_dead(row, now, limits=None):
    """True when a room that still says it runs (`running`, `idle`) has said nothing for the stuck limit (the lane's, else the rig's): the canvas keeps
    the word, and nothing is working. Such a room does not speak for its task - a park or a cap holds it, and a task with none is given up on,
    the same as `room_state` says of the room itself. Not while the stall guard is reviving it (`reviving`): that room is the rig's work."""
    if str(row.get("status") or "").lower() not in RUNS_STATUSES or reviving(row):
        return False
    limits = limits or DEFAULT_THRESHOLDS
    lane = (limits.get("lanes") or {}).get(str(row.get("queue") or "")) or {}
    silent = silent_minutes(row, now)
    return silent is not None and silent >= lane.get("stuck_min", limits.get("stuck_min", STUCK_MIN))


def task_state(task, room=None, open_ids=(), automerge=False):
    """The one state of an open task: `{state, next_actor, reason: {code, vars}}`.

    `task` is a `/api/dash/tasks` open row, `room` its latest room (`task["room"]`; `ask_open` is true when the
    bridge holds a question this room asked and nobody has answered; `deciding` is the owner's decision the rig is
    carrying out, `decisions.pending`; `dead` that it says it runs and has been silent past the stuck limit, `room_dead`), `open_ids` the ids of the open tasks of the
    same project (a `depends_on` naming one of them is a live dependency), `automerge` whether this project
    merges green work by itself.
    """
    task = task or {}
    return _as_stopped(_judge(task, room, open_ids, automerge), task)


def _judge(task, room, open_ids, automerge):
    room = room or task.get("room") or {}
    status = str(room.get("status") or "").lower()
    if room.get("dead") and status in RUNS_STATUSES:        # it says it runs and is silent: not a newer attempt, but a room that stopped (`stuck`)
        status = "stuck"
    blocked = str(task.get("blocked_on") or "").strip()
    rounds = int(room.get("auto_fix_rounds") or 0)
    if _mergetruth.is_merged(room):
        return _answer("merged", "merged")
    if room.get("deciding"):                                  # the owner has decided: nothing is theirs until the rig is done
        return _answer("deciding", "deciding", action=str(room["deciding"].get("action") or ""),
                       age_s=int(room["deciding"].get("age_s") or 0), slow=bool(room["deciding"].get("slow")),
                       taken=bool(room["deciding"].get("taken")))
    # needs me: a question or a decision is the owner's, whatever else is true
    if status == "waiting_for_confirmation":
        return _answer("needs", "confirm", what=str(room.get("pending_action") or "")[:120])
    if room.get("ask_open"):
        return _answer("needs", "ask")
    if room.get("paid_consent_open"):                         # a first-level stage's one paid attempt waits for the owner's yes on its card (`lanes.paid_consent_gate`)
        return _answer("needs", "paid_consent")
    if blocked.startswith("wants a split by a person"):
        return _answer("needs", "split")
    if blocked.startswith("needs a person"):
        return _answer("needs", "contradiction", what=blocked[len("needs a person"):].lstrip(": ")[:160])
    if task.get("boxes") and not task.get("todo"):
        return _answer("needs", "verdict", boxes=int(task.get("boxes") or 0))
    if str(task.get("kind") or "").lower() == "decision" or OWNER_BLOCK.search(blocked):
        return _answer("needs", "decision", what=blocked[:160])
    # an umbrella is never run, reviewed or merged itself: its stages are judged, and it waits for them
    if _stages.is_umbrella(blocked) and status not in RUNS_STATUSES:
        return _answer("waiting", "umbrella")
    # a branch the merge gate passed is the owner's merge, whatever its room does next unless it works right now: stopped, idle, stuck, out of
    # steps, its task parked (`task_room` names the current attempt for it, `mergeable_attempt`). 2026-10-31: ebb293cb, merge_ok, carded `room_stuck`
    said = task.get("cause") or {}                          # ... unless the merge itself said more: a conflict, a refusal the owner decides (below)
    if (_parked.waits_for_merge(room) and not room.get("carried_ok") and status not in BUSY_STATUSES and not said.get("conflict")
            and said.get("gate") != "merge_refused_other"):
        return _answer("mergeable", "merge_ok", "rig" if automerge else "owner")
    # given up: a person has to look
    # rooms the rig opened on this task today and threw away empty (`common.roomburn`): a rig problem, whatever a room that
    # still runs on the task says - it is the one that keeps failing to hand the task over
    if int(task.get("empty_rooms") or 0) > _roomburn.EMPTY_MAX:
        return _answer("gaveup", "empty_rooms", rooms=int(task["empty_rooms"]), opened=int(task.get("rooms_opened") or 0))
    # any park is the owner's turn, whatever its kind (`owner_hold` is `parked.owner_hold_detail` of the task, put on the dashboard row); a room running
    # now is a newer attempt, and it wins. The way out is in the reason: edit the file, or clear it for the per-day cap.
    hold = task.get("owner_hold") or {}
    if hold.get("kind") and hold.get("wait") and status not in RUNS_STATUSES:
        # a cap on rooms is a counter of the rig's (`parked.wait_fields`): the rig's wait, lifting when its window passes - never a "gave up" card;
        # older than `parked.WAIT_DIGEST_DAYS` it is listed for the operator's digest (`inbox`), still the rig's
        return _answer("waiting", "wait_old" if hold.get("old") else "cap_wait", kind=str(hold["kind"]), reason=str(hold.get("reason") or "")[:300])
    if hold.get("kind") and hold["kind"] not in NOT_A_PARK and status not in RUNS_STATUSES:
        return _answer("gaveup", "owner_park", kind=str(hold["kind"]), reason=str(hold.get("reason") or "")[:300])
    cause = task.get("cause") or {}
    if cause.get("superseded") or cause.get("stale_brief"):   # the owner threw that work away, or edited the brief after the room started: the room's gate is not the task's
        cause = {}
    if cause and status not in RUNS_STATUSES:
        if cause.get("gate") == "red":                        # a red run, a failed validate or a check that does not run: the room's to fix (a fix round, then the next rung)
            return _answer("queued", "gate_failing", why=str(cause.get("why") or "")[:200])
        if cause.get("gate") == "review_changes" and cause.get("fix_pending"):   # the review returned changes and the rig runs the fix round or the next rung itself
            return _answer("queued", "fix_round_pending", rounds=rounds)
        if cause.get("gate") == "review_stale":               # the review approved another head than the branch has: the rig reviews the new head
            return _answer("queued", "review_again", why=str(cause.get("why") or "")[:200])
        if cause.get("conflict"):                             # the merge found the branch conflicts with the base: a plain merge cannot land it
            files = ", ".join(cause["conflict"])[:200]
            if cause.get("reconcile_due"):                    # the room's reconcile round (`redgate.round_due`) goes out as soon as it has a place
                return _answer("queued", "reconcile_pending", files=files)
            return _answer("needs", "merge_conflict", files=files, why=str(cause.get("why") or "")[:200])     # the owner's merge starts the resolver
        # work is green but the merge was refused for a reason the owner decides: it stays in "needs you". Not a stage 0 carried to a later stage:
        # its refusal IS the carrying (`merge.carried`) and there is nothing to decide - it waits below, with the stage that lands it
        if cause.get("gate") == "merge_refused_other" and not room.get("carried_ok"):
            return _answer("needs", "merge_refused", why=str(cause.get("why") or "")[:200])
        if cause.get("gate") == "second_review":              # a weak approval: a second review runs or is about to be asked, nothing is asked of anybody
            return _answer("waiting", "second_review", why=str(cause.get("why") or "")[:200])
        if cause.get("gate") == "rig_unmeasured":            # the rig could not run the check: it is measured again, nothing is asked of anybody
            return _answer("waiting", "check_unmeasured", why=str(cause.get("why") or "")[:200])
        if cause.get("kind") == "empty" and cause.get("next") == "retry_rung":
            return _answer("queued", "retry_rung", claim=str(cause.get("claim") or "")[:200])
        if cause.get("kind") == "unknown":
            return _answer("waiting", "unread")
    if _scrub.hit_step_limit(room.get("fail_code")) or room.get("held_gave_up"):
        return _answer("gaveup", "out_of_steps" if room.get("fail_code") else "gave_up")
    if str(room.get("review_verdict") or "") == "changes" and status not in RUNS_STATUSES and rounds >= 2:
        return _answer("gaveup", "review_exhausted", rounds=rounds)
    if status in ("error", "stuck") and _stale.resumes_itself(room):     # a transient end (a timeout, an outage, the host stopped under it): the rig resumes it
        return _answer("waiting", "resuming", fail=str(room.get("fail_code") or ""))
    if status in ("error", "stuck") and not room.get("held"):
        return _answer("gaveup", "room_" + status, fail=str(room.get("fail_code") or ""))
    if status == "paused":
        if room.get("stall_gave_up"):                       # the guard's ladder is spent and it stopped the room: a person has to look
            return _answer("gaveup", "stall_gave_up", tries=int(room.get("stall_tries") or room.get("stall_of") or 0))
        if room.get("released"):                            # silent past the hold (`places.released`): it holds no place, the next room continues its branch
            return _answer("queued", "released")
        return _answer("paused", "paused")
    revive = reviving(room)
    if revive:                                              # silent, and the stall guard is still reviving it: the rig's turn, try n of N
        return _answer("waiting", "reviving", **revive)
    if status in RUNS_STATUSES or room.get("held"):
        return _answer("working", "fix_round" if rounds else "room", rounds=rounds)
    if room.get("review_cid") and not room.get("review_verdict"):
        return _answer("reviewing", "review_running")
    if room.get("carried_ok"):                 # a stage-0 room: approved, never merged alone - the last stage carries it into the base
        stages = [str(s) for s in task.get("carried_by") or ()]     # the later stages whose `carried_from:` names this one
        return _answer("waiting", "carried_by", stage=", ".join(stages[:3])) if stages else _answer("waiting", "carried")
    if _parked.waits_for_merge(room):
        return _answer("mergeable", "merge_ok", "rig" if automerge else "owner")
    rejected = [str(dep) for dep in task.get("rejected_deps") or ()]      # a dependency the owner rejected is never released: the dependent says so, it does not wait
    if rejected:
        return _answer("needs", "dep_rejected", on=", ".join(rejected[:3]))
    deps = _taskfile.depends_ids(task.get("depends_on"))
    carried = set(task.get("carried_deps") or ())      # stages whose stage-0 room is approved and carried: not waited for (they are never merged alone)
    waiting_on = [dep for dep in deps if dep in set(open_ids) and dep not in carried]
    if waiting_on:
        return _answer("waiting", "depends_on", on=", ".join(waiting_on[:3]))
    if blocked:
        return _answer("waiting", "blocked_on", why=blocked[:120])
    if str(room.get("review_verdict") or "") == "changes":
        return _answer("needs", "changes_returned", rounds=rounds)
    if cause.get("pending"):                   # a finished room whose tree the bridge has not looked at yet: nothing is decided about the task until it has
        return _answer("waiting", "look_pending")
    return _answer("queued", "queued")


def speaking_rooms_by_task(rooms):
    """`{(project, task): room row}` for the rooms that must speak for their task, whatever the file's recommended attempt says:
    one running now or waiting for the owner's yes/no (a room that waits for a confirmation holds its project and is a card - it
    was invisible while only running rooms counted), else the newest room when it ended in an error or stuck (its project was
    shut by it and the card was never raised). The newest of its kind when a task has several."""
    out = {}
    for row in rooms or []:
        status = str(row.get("status") or "").lower()
        if row.get("task") and not row.get("review_of") and status in ACTIVE_STATUSES + FAILED_STATUSES:
            key = (row.get("project") or "", row.get("task"))
            if key not in out or _speaks(row) > _speaks(out[key]):
                out[key] = row
    return out


def _speaks(row):
    """Which of a task's rooms speaks: an active one beats one that failed, then the later `updated` wins."""
    status = str(row.get("status") or "").lower()
    return (1 if status in ACTIVE_STATUSES else 0, str(row.get("updated") or ""))


def latest_rooms_by_task(rooms):
    """`{(project, task): room row}` for the newest room of each task, by its last event (a reviewer's room is not
    the task's own). The one a page names when it says how the task's last attempt ended."""
    out = {}
    for row in rooms or []:
        if row.get("task") and not row.get("review_of"):
            key = (row.get("project") or "", row.get("task"))
            if key not in out or str(row.get("updated") or "") > str(out[key].get("updated") or ""):
                out[key] = row
    return out


def ready_room(task, rooms):
    """The room row (of `rooms`, `/api/dash/rooms` rows) whose green, approved, unmerged branch the task waits on (`owner_hold` kind `ready_unmerged`,
    its `cid`), else None. That attempt is the task's decision, whatever a newer attempt that failed says."""
    hold = (task or {}).get("owner_hold") or {}
    cid = str(hold.get("cid") or "").replace("-", "")[:8]
    if hold.get("kind") != _parked.READY or not cid:
        return None
    for row in rooms or ():
        if not row.get("review_of") and str(row.get("cid") or "").replace("-", "")[:8] == cid:
            return dict(row, room_id=str(row.get("room_id") or row.get("cid") or ""))
    return None


def mergeable_attempt(task):
    """The task's CURRENT attempt (`task["room"]`: `taskrows.current_attempts`, the `attemptrank` pick) when its branch waits for the owner's merge
    (`parked.waits_for_merge`: the merge gate said `merge_ok`), else None. Not a merged one and not a stage 0 that a later stage carries."""
    room = (task or {}).get("room") or {}
    if room and not _mergetruth.is_merged(room) and not room.get("carried_ok") and _parked.waits_for_merge(room):
        return room
    return None


def task_room(task, project, speaking, rooms=None):
    """The room a task is judged by (`speaking` is `speaking_rooms_by_task`): a room working now (running, or asking for a yes) - else the
    current attempt when its branch is merge_ok (`mergeable_attempt`), whatever an heir that stopped, idled or failed says (2026-10-31, ebb293cb:
    merge_ok, approved three times, carded `room_stuck` with no merge) - else an active room (a newer attempt than the file's recommended one),
    else the attempt whose green, approved branch waits for its merge (`ready_room`: a newer attempt that ran out of steps or
    lost its tree does not hide the one decision that works - 2026-10-25, efi-api-server-errors-channel, pie-js-30-s4), else a failed room that is
    the recommended one or newer (the rooms list knows it is held for a retry, the task copy does not), else the recommended one. Every page
    that states a task's state asks this, so none can disagree. A row whose room the one state model named (`room_by` "state",
    `common.stateholders`: it already weighed the working, deciding and merge-ready rooms) is that room, or none."""
    row = speaking.get((project, (task or {}).get("id")))
    chosen = (task or {}).get("room") or {}
    if (task or {}).get("room_by") == "state":
        return dict(chosen, room_id=str(chosen.get("room_id") or chosen.get("cid") or "")) if chosen else {}
    status = str((row or {}).get("status") or "").lower()
    if row and status in BUSY_STATUSES:
        return dict(row, room_id=str(row.get("cid") or ""))
    merge = mergeable_attempt(task)
    if merge:
        return dict(merge, room_id=str(merge.get("room_id") or merge.get("cid") or ""))
    if row and status in ACTIVE_STATUSES:
        return dict(row, room_id=str(row.get("cid") or ""))
    ready = ready_room(task, rooms)
    if ready:
        return ready
    if row and str(row.get("updated") or "") >= str(chosen.get("updated") or ""):
        return dict(row, room_id=str(row.get("cid") or ""))
    return chosen


def room_limits(policy):
    """`{quiet_min, stuck_min, lanes: {lane: {quiet_min, stuck_min}}}` from the policy's optional `panel:` block.
    A value that is not a sensible number is ignored: a policy typo must not hide a stuck room."""
    block = (policy or {}).get("panel") if isinstance(policy, dict) else None
    block = block if isinstance(block, dict) else {}

    def minutes(value, fallback):
        try:
            number = float(value)
            return number if number > 0 else fallback
        except (TypeError, ValueError):
            return fallback

    quiet = minutes(block.get("room_quiet_min"), QUIET_MIN)
    stuck = max(minutes(block.get("room_stuck_min"), STUCK_MIN), quiet)
    lanes = {}
    per_lane = block.get("room_lanes") if isinstance(block.get("room_lanes"), dict) else {}
    for lane, row in per_lane.items():
        if isinstance(row, dict):
            q = minutes(row.get("quiet_min"), quiet)
            lanes[str(lane)] = {"quiet_min": q, "stuck_min": max(minutes(row.get("stuck_min"), stuck), q)}
    return {"quiet_min": quiet, "stuck_min": stuck, "lanes": lanes}


def silent_minutes(row, now):
    """Minutes since the room's last event, from the canvas's `updated` stamp, the host's down time taken out (`hoststop.quiet_age`); None when it
    cannot be read."""
    age = _hoststop.quiet_age(_places.epoch(row.get("updated")), now)
    return None if age is None else age / 60.0


def room_state(row, now=None, limits=None, task=None, ask_open=False, open_ids=(), answer=None):
    """The state of one room a `/api/dash/rooms` row describes, or None when it is not live and not worth a card.

    `{state, next_actor, reason, silent_min, stuck_in_min, live}`. The reason codes are the liveness words: `alive`,
    `quiet` (with the minutes left before it counts as stuck), `stuck`, `reviving` (silent, and the stall guard has a try left: `reviving`),
    `stall_gave_up` (the guard spent its tries and stopped it), `asks`, `retry`, `paused`, `error`,
    `gave_up`. `live` is true for a room that is running or waiting for a confirmation, and only for those.

    Given the room's `task` (an open task row), the task's own answer decides whenever it is anything but plain
    `working`: that is what the inbox says about the same task, so the two pages cannot disagree. `answer` is the
    inbox's own answer for that task when the caller has it (`inbox.inbox_answer`, which judges the task by its
    record room, its carried stages and the project's auto-merge): it is used as it is, never judged a second time
    from this row. What this adds is only the liveness of a working room (quiet, stuck).
    """
    now = time.time() if now is None else now
    limits = limits or DEFAULT_THRESHOLDS
    status = str(row.get("status") or "").lower()
    lane = str(row.get("queue") or "")
    lane_limits = (limits.get("lanes") or {}).get(lane) or {}
    quiet = lane_limits.get("quiet_min", limits.get("quiet_min", QUIET_MIN))
    stuck = lane_limits.get("stuck_min", limits.get("stuck_min", STUCK_MIN))
    silent = silent_minutes(row, now)
    extra = {"silent_min": None if silent is None else round(silent, 1), "stuck_in_min": None,
             "live": status in LIVE_STATUSES, "dead": room_dead(row, now, limits)}

    def done(state, code, **vars_):
        out = _answer(state, code, **vars_)
        out.update(extra)
        return out

    if task is not None:
        own = answer or task_state(task, dict(row, room_id=str(row.get("cid") or ""), ask_open=ask_open), open_ids)
        if own["state"] != "working":
            out = done(own["state"], own["reason"]["code"], **own["reason"]["vars"])
            out["next_actor"] = own.get("next_actor") or out["next_actor"]      # the task's own (a mergeable task of an auto-merge project is the rig's)
            return out

    if status == "waiting_for_confirmation" or row.get("verdict") == "confirm":
        return done("needs", "asks", what=str(row.get("pending_action") or "")[:120])
    if row.get("paid_consent_open"):
        return done("needs", "paid_consent")
    if status == "paused":
        if row.get("stall_gave_up"):
            return done("gaveup", "stall_gave_up", tries=int(row.get("stall_tries") or row.get("stall_of") or 0))
        return done("paused", "paused")
    if status in RUNS_STATUSES:
        revive = reviving(row)
        if revive:
            return done("waiting", "reviving", **revive)
        if silent is None or silent < quiet:
            return done("working", "alive")
        if silent < stuck:
            extra["stuck_in_min"] = round(stuck - silent, 1)
            return done("waiting", "quiet", minutes=int(silent), left=int(stuck - silent))
        return done("gaveup", "stuck", minutes=int(silent))
    if status == "stuck":
        return done("gaveup", "stuck", minutes=int(silent or 0))
    if status == "error":
        if row.get("held_gave_up"):
            return done("gaveup", "gave_up")
        if row.get("held"):
            return done("working", "retry", attempts=int(row.get("held_attempts") or 0))
        # the window runs from the room's last activity (`last_step`, the clock `stale.error_hold_left_h` and the dispatcher use), not
        # `updated`: the rig's tag writes bump that
        active = row.get("last_step")
        active_min = silent if active is None else _hoststop.quiet_age(float(active), now) / 60.0
        if active_min is not None and active_min > ERROR_WINDOW_H * 60:
            return None
        if _stale.resumes_itself(row, now):
            return done("waiting", "resuming", fail=str(row.get("fail_code") or ""))
        return done("gaveup", "error", fail=str(row.get("fail_code") or ""))
    return None


def is_rig_owned(row):
    """A reviewer or other machinery room: shown on Now only when stuck or errored."""
    return bool(row.get("review_of")) or row.get("kind") == "review" or row.get("lane") == "machinery"
