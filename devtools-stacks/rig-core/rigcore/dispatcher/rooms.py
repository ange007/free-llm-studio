"""`rigcore.dispatcher.rooms` - what the rooms the panel lists mean for the next dispatch: which hold a project and which no longer do, which spend
a lane, which look stale, whether a waiting fix round will start, and whether the last three rooms this scheduler opened all ended badly (the
failure breaker's reading).

The breaker replaced the old fixed cap of four rooms a day, which was standing in for one thing: nothing stopped a scheduler from dispatching
four rooms in a row that all did nothing. It reads only what the tick already reads for other reasons - the panel's `/api/dash/rooms` rows and
`state["dispatched"]`, this scheduler's own record of what it sent - plus one read-only git query per candidate room (`branches.commits_ahead`),
to answer the one question neither carries: did the branch get a commit at all.
"""
import calendar
import os
import time

import rigcore.admission as _admission
import rigcore.common.calltext as _calltext
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.settings as _settings
import rigcore.common.stale as _stale
import rigcore.common.taskfile as _taskfile
import rigcore.dispatcher.branches as _branches
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.panelio as _panelio
import rigcore.dispatcher.taskstate as _taskstate
import rigcore.records as _records


def round_task_hold(entry):
    """The sentence when the fix round waiting as `entry` (`{"cid", "task", "projects"}`) may not start because its task may get no
    further room, else "": `admission.task_hold_why` over the local task file, the very predicate `task_hold_refusal` asks at
    start. Unreadable state holds nothing: the round stays waited for."""
    project = next((p for p in entry.get("projects") or [] if p), "")
    task = str(entry.get("task") or "")
    if not project or not task:
        return ""
    try:
        tasks = os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS")
        in_done = os.path.isfile(os.path.join(tasks, "done", task + ".md")) and not os.path.isfile(os.path.join(tasks, task + ".md"))
        fields, text = _taskstate.front_matter(os.path.join(tasks, "done" if in_done else "", task + ".md"))
        return _admission.task_hold_why(project, task, fields, in_done, _records.peek_goal(entry["cid"], _knobs.GOAL_DIR) or {},
                                        _taskstate.run_read("parks"), [] if in_done else _taskstate.run_read("rows"), text or "",
                                        parent_done="" if in_done else _taskfile.parent_in_done(tasks, fields, task))
    except Exception as error:                                       # noqa: BLE001 - what cannot be read holds nothing
        _explain.say_line("  hold of the waiting round %s not read: %s" % (str(entry.get("cid"))[:8], str(error)[:80]))
        return ""


def place_rows(busy):
    """`places.admit` rows out of `busy` (`project_locks`' `{project: [{cid, task, reviewer}]}`): one per room holding a project - a
    reviewer writes nothing, so it holds no place. The one reading of the project's places here: `project_usable` and the rounds ask it."""
    return [{"cid": h["cid"], "task": h.get("task") or "", "projects": [project], "holds": True, "lane": False, "reviewer": False}
            for project, holding in busy.items() for h in holding if not h.get("reviewer")]


def rounds_that_may_start(waiting, recommended=None, busy=None):
    """`waiting` without the fix rounds that will not start: their task may get no further room (`round_task_hold`), or the bridge's
    fix loop would skip them (`admission.fix_round_startable`: not the recommended attempt, the task done on the base, and - when
    `busy` is given - no place left in the project). Such a round reserves no lane. The panel is asked for its recommended attempts
    only when a round waits and `recommended` is not given."""
    waiting = [w for w in waiting if not round_task_hold(w)]
    if waiting and recommended is None:
        recommended = _panelio.recommended_attempts()
    rows = None if busy is None else place_rows(busy)
    out = []
    for entry in waiting:
        ok, why = _admission.fix_round_startable(entry, recommended, root=_knobs.PROJECTS_ROOT, rooms=rows, policy=_settings.projects())
        if ok:
            out.append(entry)
        else:
            _explain.say_line("  fix round %s reserves no lane: %s" % (str(entry.get("cid"))[:8], why))
    return out


def lost_call_why(cid):
    """The sentence when room `cid` ended on a tool call the model wrote as text (`rigcore.common.calltext`: its last word was a lost step, so
    the room finished with nothing done), else "". That is the model's fault, not the task's and not the scheduler's: it counts for the breaker
    as no failure at all (bf193345, 2026-10-21). An unreadable room, or a host without `infra_fault` (it reads the canvas), is not one."""
    if not cid or _optional.infra_fault is None:
        return ""
    try:
        said = _calltext.ended_on_call_text(_optional.infra_fault.recent_events(str(cid)))
    except Exception:                                                  # noqa: BLE001 - unread: judged as before
        return ""
    return "ended on a tool call the model wrote as text - the model's fault, not counted against the scheduler" if said else ""


def room_ended_badly(project, row):
    """(bad, why) - one of item 3's three conditions, for a room that has already finished (see
    scheduler_failure_streak(): a room still in BUSY_STATES is never passed here at all).

    rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving: `status == "error"` alone is
    not "this scheduler dispatched a room that failed" - room 40b95573 and room 0f9df87c both ended
    `error` on the gateway being briefly unreachable (an `LLMServiceUnavailableError`), not on anything
    the room did, and both counted here anyway, alongside one room that had genuinely failed, and
    together tripped the breaker on a 2-of-3 real rate. `infra_fault` classifies the same way
    canvas-lane-follow's auto-resume does (shared, not copied) - unread or unavailable counts as *not*
    infra-classified, so a room this cannot ask about still judges exactly as it did before this."""
    status = str(row.get("status") or "")
    if _mergetruth.is_merged(row):
        return False, "merged"                      # its branch is in the base - whatever the canvas still calls the room (d362cf9b: `error`, merged 02:34)
    if status == "error":
        cid = str(row.get("cid") or "")
        if cid and _optional.infra_fault is not None:
            try:
                is_fault, code = _optional.infra_fault.infra_fault(cid)
            except Exception:                                      # noqa: BLE001 - unread: judge as before
                is_fault, code = False, ""
            if is_fault:
                return False, "status error, but infra-classified (%s) - not counted against the scheduler" % code
        return True, "status error"
    commits = _branches.commits_ahead(project, str(row.get("branch") or ""))
    has_commit = bool(commits)
    calls = int(row.get("calls") or 0)
    if not has_commit and (status == "finished" or calls < _knobs.FAILURE_MIN_CALLS):
        lost = lost_call_why(row.get("cid"))
        if lost:
            return False, lost
    if status == "finished" and not has_commit:
        return True, "finished with 0 commits on its branch"
    if calls < _knobs.FAILURE_MIN_CALLS and not has_commit:
        return True, "%d call(s) (under %d) with no commit" % (calls, _knobs.FAILURE_MIN_CALLS)
    return False, "status %s, %d call(s), %s" % (
        status or "?", calls, ("%d commit(s) ahead" % commits) if commits else "commit state unclear")


def retried_empties():
    """The short ids of EVERY room the audit read as `empty` whose verdict was one retry on the next rung (`retries`, per room) (`cause.decide_end`: `retry_rung`). The rig is
    EXECUTING a policy there, not failing: such a room is not counted by the failure breaker. An empty that ended in an owner park is counted."""
    return set((_panelio.audit_verdicts() or {}).get("retries") or ())


def merged_tasks(rooms_by_cid):
    """`{(project, task)}` of every task a room of which the base already holds (the panel's `merged` flag on any room of it: the heir that
    finished a task its predecessor errored on is the usual one). A task whose file sits under `docs/TASKS/done/` is checked per task where it is
    asked (`task_merged`)."""
    out = set()
    for row in rooms_by_cid.values():
        if _mergetruth.is_merged(row) and row.get("task"):
            out.update((project, str(row["task"])) for project in _places.room_projects(row.get("project"), row.get("projects")))
    return out


def task_merged(project, task, merged):
    """Whether `task` of `project` is over: a room of it merged (`merged`, from `merged_tasks`) or its file is under `done/`. Unreadable is not merged."""
    if (project, task) in merged:
        return True
    try:
        return _taskfile.task_in_done(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), task)
    except Exception:                                                  # noqa: BLE001
        return False


def scheduler_failure_streak(dispatched, rooms_by_cid, floor=0.0):
    """Up to the last 3 TASKS *this scheduler* opened a room for that have actually ended, oldest first, each as
    (cid, project, task, bad, why) of the task's NEWEST room. A room still in BUSY_STATES, or missing from the panel's rooms list
    entirely (deleted since), is skipped rather than judged - "do not count rooms still running" (item 3),
    and a room this cannot see at all is not evidence either way. Stops once 3 are found or the dispatch
    history runs out, so a short history simply cannot trip the breaker yet.

    One task is one witness (2026-10-21: three rooms of two tasks tripped it and held the rig for 14 h, two of them the same stuck
    task - that is the task's problem, which the per-task attempt and park rules already answer, not the scheduler failing three
    times), and a task that merged - through the room itself, an heir or a later room - did not fail at all (`d362cf9b` ended `error`, its
    heir `655f8303` merged the task an hour later).
    """
    judged, retrying, seen, merged = [], retried_empties(), set(), merged_tasks(rooms_by_cid)
    for entry in reversed(dispatched or []):
        if len(judged) >= 3:
            break
        # a-reset-breaker-re-trips-on-the-same-rooms: a clear means "judge only what came after it"
        if floor and float(entry.get("at") or 0) < floor:
            break
        cid = str(entry.get("cid") or "")
        if not cid:
            continue
        row = rooms_by_cid.get(cid)
        if row is None:
            continue
        project = str(entry.get("project") or row.get("project") or "")
        task = str(entry.get("task") or "")
        witness = (project, task) if task else (project, cid)
        if witness in seen:
            continue                                                   # an older room of a task already judged by its newest one
        seen.add(witness)
        if str(row.get("status") or "") in _knobs.BUSY_STATES:
            continue                                                   # being tried right now: its older rooms say nothing either
        bad, why = room_ended_badly(project, row)
        if bad and cid[:8] in retrying:
            bad, why = False, "left nothing - one retry on the next rung is the rig's own policy, not a failure"
        if bad and task and task_merged(project, task, merged):
            bad, why = False, "its task merged (through this room's heir or the base): not a failure"
        judged.append((cid, project, task, bad, why))
    judged.reverse()
    return judged


def streak_all_bad(judged):
    """Whether a `scheduler_failure_streak()` result is a full, all-bad streak - the one condition that
    both trips the breaker and, re-checked with fresh rooms while it is already tripped, keeps it
    tripped. Factored out so both call sites agree on the rule by construction, and so a test can drive
    it without going through `run()`'s panel/mode/budget plumbing."""
    return len(judged) == 3 and all(bad for _cid, _project, _task, bad, _why in judged)


# rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it: `judge_task()` used
# to treat *any* room dash_tasks() had ever tagged with a task as "on it", never looking at that room's
# own status or the bridge's own `merged` tag - measured live, pie-js-19's room 0b043ca4 was `merged:
# true` and `status: finished` and still refused a re-dispatch with "room 0b043ca4 is on it", and
# pie-js-15's room 0c6429f5 - the legacy attempt, its own worktree broken, superseded by 902c23b8 - held
# the task the same way. The status rule is `places.holds_place` (review-server's `dispatch_room_holds()` and the state
# model's `roles.holds_a_place` read the same `places.stale`), so none of them disagree about the same room;
# `recommended_cid`, when review-server knows one (`row["recommended_cid"]`, dash_tasks()'s own
# `pick_recommended_attempt()` result), makes a non-recommended attempt hold nothing either.


def room_still_holds(room_row, recommended_cid=""):
    """True while `row["room"]` (dash_tasks()'s own per-task room dict) is a room this rig should still
    treat as "on it". False for an empty dict (no room at all), a room the bridge recorded as `merged`,
    a room that is not the task's recommended attempt when one is known, and a room that holds no place by
    `places.holds_place` (a silent one only until `places.released`: handed over, ended, or silent past
    HOLD_SILENT_MIN) - the rule the state model's holder reads too."""
    if not room_row:
        return False
    if _mergetruth.is_merged(room_row):
        return False
    cid8 = str(room_row.get("cid") or room_row.get("room_id") or "")[:8]
    if recommended_cid and cid8 and recommended_cid != cid8:
        return False
    status = str(room_row.get("status") or "")
    held = _records.peek_goal(str(room_row.get("cid") or ""), _knobs.GOAL_DIR) if status in _places.SILENT_STATES else None
    return _places.holds_place(status, held, room_row.get("last_step"))


def fix_round_will_start(project, task, room):
    """Whether the fix round a red gate waits for will really start (`admission.fix_round_startable`, the predicate the bridge's fix loop and the panel share):
    not when another attempt is the recommended one or the task is done on the base. A hold that waits for a round that never starts is a dead hold."""
    entry = {"cid": str((room or {}).get("_cid") or (room or {}).get("cid") or ""), "task": task, "projects": [project]}
    got = _taskstate._RUN_READ.get("recommended")
    if got is None or time.time() - got[0] > 60:
        got = (time.time(), _panelio.recommended_attempts())
        _taskstate._RUN_READ["recommended"] = got
    return bool(_admission.fix_round_startable(entry, got[1], root=_knobs.PROJECTS_ROOT)[0])


def fix_round_waits_for_place(project, task, room):
    """Whether the fix round of `room` (a red gate) is queued for a place only: it would start (`fix_round_will_start`) and the places refuse it for lack of
    room (`admission.round_waits_for_place`). Kept 60 s per room, like the recommended attempts: the canvas is read for it."""
    cid = str((room or {}).get("_cid") or (room or {}).get("cid") or "")
    seen = _taskstate._RUN_READ.setdefault("round_waits", {})
    got = seen.get(cid)
    if got is None or time.time() - got[0] > 60:
        waits = bool(cid) and fix_round_will_start(project, task, room) and _admission.round_waits_for_place(cid, task, [project])
        got = seen[cid] = (time.time(), waits)
    return got[1]


def stuck_still_calling(cid, calls, updated, watch):
    """(True, why) while a room the canvas calls `stuck` still looks like it is spending a lane, else
    (False, why). `watch` is `state["stuck_watch"]`, read and written here.

    `execution_status: stuck` is the canvas's own verdict that an agent is not making progress, and every
    other reader in this rig already treats it as a dead end no different from `error` -
    `room-outcome-audit`'s `replace_stranded()`/`hold_stranded_lane()` say so in as many words ("there is
    no call in flight to interrupt or wait out"). But a scheduler counting lanes should not take that on
    faith when the row already carries the fields that would prove it: `calls` (the gateway's own count
    of what this room's key has spent) and `updated` (the canvas's last-touched stamp for the room).

    A room seen `stuck` for the first time is counted as still using its lane - the conservative
    direction, because undercounting a lane that is genuinely busy is what would let this scheduler pile
    a second room on top of one still running; overcounting merely costs one refused tick, the mistake
    this whole change exists to stop being made forever rather than occasionally. Only once a *later* run
    finds the same `calls` and the same `updated` as the run before does this stop counting it - proof,
    across a full tick (in practice the 3 minute timer), that nothing
    happened in between.
    """
    seen = watch.get(cid)
    watch[cid] = {"calls": calls, "updated": updated}
    if seen is None:
        return True, "stuck, first seen this run - counted until a later tick proves it idle"
    if seen.get("calls") != calls or seen.get("updated") != updated:
        return True, "stuck, but calls/updated moved since the last tick - still spending its lane"
    return False, ("stuck and unchanged since the last tick (calls=%d, updated %s) - room-outcome-audit's "
                  "own reading of `stuck` applies: no call in flight" % (calls, updated))


# Item 3 thresholds - derived from what this rig's own rooms do, not guessed.
#
# Create-to-first-call: measured live while this was being written, 2026-09-26 ~19:30 UTC - two freshly
# dispatched task rooms (`726380ef`, `720bd730`) and a reviewer room the bridge opened on one of them
# (`19efc4d4`) each showed `calls > 0` within one to four minutes of `created`. `STALE_IDLE_MIN` gives
# that an order of magnitude of margin and is still two orders of magnitude under the ~49 h the
# 2026-09-24 incident's own idle reviewer rooms sat unflagged (0 calls, `idle`, never started) - a room
# merely between calls for a tick or two is never caught, but nothing sits unflagged for two days again.
STALE_IDLE_MIN = float(os.environ.get("AUTODISPATCH_STALE_IDLE_MIN", "60"))

# Runaway `running`: measured over the rooms this rig actually finished in the days before this was
# written - 27 to 621 calls, up to 235,419 s (65.4 h) wall time (`0b043ca4`, `pie-js-19-...`, 621 calls
# over 65.4 h). The incident's own runaway pilot room ran 58 h and made 4,134 calls - *fewer* hours than
# that longest legitimate room, so wall time alone would have missed it; the call count is what is
# nowhere close to normal. `RUNAWAY_CALLS` sits comfortably above the measured maximum and comfortably
# below the incident's own number; `RUNAWAY_HOURS` is a backstop for a room that hangs `running`
# near-silently instead (which a call-count gate alone would never catch), set well past the longest real
# room measured.
RUNAWAY_CALLS = int(os.environ.get("AUTODISPATCH_RUNAWAY_CALLS", "1500"))

RUNAWAY_HOURS = float(os.environ.get("AUTODISPATCH_RUNAWAY_HOURS", "96"))


def stale_room(row):
    """(True, why) when a room's own numbers look wrong for what it claims to be doing, else (False, "").

    Reported only (item 3) - see run(): this never stops or deletes a room, it only tells `rig-notify`.
    `idle` and `running` are the only two shapes this looks at, because they are the two this has a real
    signal for; `paused` is a person's own decision on record, not a surprise to flag, and `stuck`/`error`
    already read as failed everywhere else in this rig.
    """
    status = str(row.get("status") or "")
    calls = int(row.get("calls") or 0)
    try:
        created = calendar.timegm(time.strptime(
            str(row.get("created") or "").replace("Z", "").split(".")[0], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return False, ""                                        # no readable date: nothing to compare
    age_min = (time.time() - created) / 60.0
    if status == "idle" and calls == 0 and age_min > STALE_IDLE_MIN:
        return True, ("idle with 0 calls for %.0f min (flag past %.0f) - created but never actually "
                      "started" % (age_min, STALE_IDLE_MIN))
    if status == "running":
        if calls > RUNAWAY_CALLS:
            return True, ("running with %d calls (flag past %d) - far outside what a real room needed"
                          % (calls, RUNAWAY_CALLS))
        if age_min > RUNAWAY_HOURS * 60:
            return True, "running for %.1f h (flag past %.0f h)" % (age_min / 60.0, RUNAWAY_HOURS)
    return False, ""


def room_holds_nothing(room, project):
    """The sentence when this panel row holds nothing in `project` (`admission.room_holds_nothing_why`, the predicate the panel's
    one-room-per-project admission asks too), else "". A record or a path this host cannot read holds as before."""
    try:
        cid = str(room.get("cid") or "")
        return _admission.room_holds_nothing_why(_records.peek_goal(cid, _knobs.GOAL_DIR) or {}, None, project, str(room.get("task") or ""),
                                                 str(room.get("workdir") or ""), _knobs.PROJECTS_ROOT)
    except Exception:                                                  # noqa: BLE001 - what cannot be read holds as before
        return ""


def project_locks(rows):
    """`(busy, troubled, released_pauses, released_errors)` out of the panel's room rows: `busy` is `{project: [{cid, branch,
    workdir, task}]}` for every room holding its project, `troubled` `{project: {cid, left}}` for a project an errored room still
    holds (`left` hours, rigcore.common.stale), the two lists the rooms that no longer hold theirs, as `cid on project`."""
    busy, troubled, released_pauses, released_errors, dead = {}, {}, [], [], []
    # a room that is not working whose task MERGED through a later room (its heir) holds nothing - the very rule the panel's admission applies (`places.admit`)
    over = _places.superseded_by_merge([dict(r, reviewer=bool(r.get("review_of")) or str(r.get("kind") or "") == "review") for r in rows])
    for room in rows:
        status = str(room.get("status") or "")
        cid8 = str(room.get("cid") or "")[:8]
        done = str(room.get("cid") or "") in over or _mergetruth.is_merged(room)
        # a room the rig stopped because its task was parked (`review.parkhold`) or abandoned holds nothing whatever its state: ef420d6f, paused by the
        # `attempts` park at 00:35, was counted for its whole silent window - and an errored one the same (`places.task_moved_on`).
        moved = status in _knobs.TROUBLED_STATES and _places.task_moved_on(_records.peek_goal(str(room.get("cid") or ""), _knobs.GOAL_DIR))
        # a-stale-pause-releases-its-project: a paused room whose work moved to an heir, or that has made no agent step for
        # `places.HOLD_SILENT_MIN`, is nobody's work in progress - it must not hold the project for days (dd27b3bd held vicus
        # from 2026-09-24; ea78bf37 held pie-js after handing over to 61d5eee1). The same for an idle or stuck one
        # (rigcore.common.places.SILENT_STATES). `places.stale` is the one rule; the row's `last_step` comes from the panel.
        silent = status in _places.SILENT_STATES and _places.stale(
            _records.peek_goal(str(room.get("cid") or ""), _knobs.GOAL_DIR), room.get("last_step"))
        for project in _places.room_projects(room.get("project"), room.get("projects")):      # the panel's own reading of a room's projects
            if done or room_holds_nothing(room, project):
                dead.append("%s on %s" % (cid8, project))      # its card is over, its task is in done/, merged through a later room, or its tree is gone: nothing left to do there
            elif silent:
                released_pauses.append("%s on %s" % (cid8, project))
            elif status in _knobs.BUSY_STATES:
                busy.setdefault(project, []).append(
                    {"cid": cid8, "branch": str(room.get("branch") or ""),
                     "workdir": str(room.get("workdir") or ""), "task": str(room.get("task") or ""),
                     "reviewer": bool(room.get("review_of")) or str(room.get("kind") or "") == "review"})
            elif status in _knobs.TROUBLED_STATES:
                # rigcore.common.stale: an errored room holds its project only while something can still recover it - a
                # room nothing can resume (canvas: not retryable) or one nobody did in ERROR_HOLD_H hours holds nothing, and
                # its task is a card on the panel instead. Without that bound one such room shut a whole project for good.
                left = 0.0 if moved else _stale.error_hold_left_h(room)
                if left <= 0:
                    released_errors.append("%s on %s" % (cid8, project))
                elif project not in troubled:
                    troubled[project] = {"cid": cid8, "left": min(left, _stale.ERROR_HOLD_H)}
    if dead:
        _explain.say_line("dead rooms not holding their project (card over, task in done/ or merged through a later room, or tree gone): %s" % ", ".join(dead))
    return busy, troubled, released_pauses, released_errors


__all__ = ['lost_call_why', 'merged_tasks', 'task_merged', 'RUNAWAY_CALLS', 'RUNAWAY_HOURS', 'STALE_IDLE_MIN', 'fix_round_will_start', 'place_rows', 'project_locks', 'retried_empties', 'room_ended_badly', 'room_holds_nothing', 'room_still_holds', 'round_task_hold', 'rounds_that_may_start', 'scheduler_failure_streak', 'stale_room', 'streak_all_bad', 'stuck_still_calling']
