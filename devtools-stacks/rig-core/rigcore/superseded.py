"""`rigcore.superseded` - close an older attempt of a task once a newer attempt exists and the old one has sat idle.

rig-canvas-2026-10-10: a task keeps every attempt it ever had (8 rooms on one task), each paused or in error, none of
them going anywhere. `merge.finish.supersede_sibling_attempts` retires siblings when one of them MERGES; this retires
the ones nobody will return to when nothing merged. Same marks, same rule: the goal record says `superseded_by`, the
branch is kept (`parked`), the room's gateway key is revoked, nothing is deleted.

A room is closed when all of these hold: it is an attempt (a task tag, not a reviewer), it sits in `error` or
`paused`, it has been idle longer than the setting, another attempt of the same project and task was created after it,
its record is not merged, parked or already superseded, and its own worktree holds no uncommitted work. A tree that
cannot be read counts as holding work. Host-safe: records, a canvas list and two injected calls, nothing else.
"""
import datetime
import hashlib
import json

import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.roomgc as _roomgc
import rigcore.common.treekeep as _treekeep
import rigcore.records as _records

CLOSABLE = _places.CLOSABLE_STATES
DEFAULT_HOURS = 24.0
# rig-room-2026-10-19-a-room-loses-its-worktree-while-it-runs: what these sweeps never end. A room that is running, or paused while its heir is
# still being put on its branch, keeps its tree; the status is the canvas's, read again (`live`) right before each room is ended. A sweep ends
# rooms that have gone quiet, so a room that is only `idle`/`stuck` for the sweep's own silence window is still its business.
WORKING = _places.LANE_STATES


def _epoch(stamp):
    try:
        when = datetime.datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.timestamp() if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc).timestamp()


def _key(room):
    tags = room.get("tags") or {}
    task = str(tags.get("task") or "")
    return (str(tags.get("project") or tags.get("projects") or ""), task) if task and not tags.get("reviewof") else None


def _keeps(room, rooms, goals):
    """Why this room is not ended now ("" when it may be): running, or paused while its heir is still pending (`treekeep.keep_why`)."""
    status = str(room.get("execution_status") or "")
    if not status:
        return ""                                                 # a list item with no status: the live reading (`live`) decides, and it fails closed
    heir = _treekeep.pending_heir(str(room.get("id") or ""), rooms, goals) if status == "paused" else ""
    return _treekeep.keep_why(status, heir, WORKING)


Kept = _roomgc.Kept                                               # an `abandon` callback raises it to leave the room (work not saved, the panel refused)


def _asked_live(room, live, kept, item):
    """True when the live reading (`live(room)`: the canvas's status NOW, not the list's from earlier in the pass) says keep the room; the
    reason is appended to `kept` (`item + (why,)`)."""
    why = live(room) if live else ""
    if why and kept is not None:
        kept.append(tuple(item) + (why,))
    return bool(why)


def candidates(rooms, goals, now, hours=DEFAULT_HOURS):
    """`[(room, newer_cid)]`: the rooms of `rooms` (canvas search items) to close. `goals` is `{cid: goal record}`."""
    newest = {}
    for room in rooms:
        key, created = _key(room), _epoch(room.get("created_at"))
        if key and created is not None and created >= newest.get(key, (0, ""))[0]:
            newest[key] = (created, str(room.get("id") or ""))
    out = []
    for room in rooms:
        cid, key = str(room.get("id") or ""), _key(room)
        row = goals.get(cid) or {}
        if not key or room.get("execution_status") not in CLOSABLE or row.get("review_of"):
            continue
        if _mergetruth.is_merged(row) or row.get("parked") or _places.superseded_why(row):
            continue
        if _keeps(room, rooms, goals):
            continue
        created = _epoch(room.get("created_at"))
        idle = _epoch(room.get("updated_at") or room.get("created_at"))
        newer_created, newer = newest[key]
        if created is None or idle is None or newer == cid or newer_created <= created:
            continue
        if now - idle >= hours * 3600:
            out.append((room, newer))
    return out


def close(cid, newer, row, revoke):
    """Mark one attempt superseded by `newer`, keep its branch, revoke its key. Returns the aliases revoked."""
    branch = str(row.get("branch") or "")
    row["superseded_by"] = str(newer)[:8]
    row.pop("branch", None)
    row["parked"] = branch
    _records.save_goal(cid, row)
    _records.card_record_outcome(cid, "superseded", "superseded",
                                 _i18n.t("superseded.closed", newer=str(newer)[:8], branch=branch), "bridge")
    return revoke(cid)


def _project(room):
    tags = room.get("tags") or {}
    return str(tags.get("project") or tags.get("projects") or "")


def branch_of(room, row=None):
    """The branch an ended room leaves behind, as its note names it: the record's (`branch`, or `parked` once closed), else the canvas tag."""
    row = row or {}
    return str(row.get("branch") or row.get("parked") or (room.get("tags") or {}).get("branch") or "?")


def run(rooms, goals, now, hours, dirty, revoke, apply=False, live=None, kept=None, paused=None):
    """`(closed, skipped)`: lists of `(cid8, task, newer8)`; `skipped` are the ones whose tree holds work.
    Without `apply` nothing is written and `closed` is what would be. `live(room)` is the canvas's status NOW (the list is older): a reason
    to keep the room is appended to `kept` as `(cid8, task, newer8, why)` and the room is left alone. `paused(project)`: the owner paused the
    project, so its rooms are left alone (a resume finds them as they were)."""
    closed, skipped = [], []
    for room, newer in candidates(rooms, goals, now, hours):
        cid, task = str(room["id"]), str((room.get("tags") or {}).get("task") or "")
        if paused and paused(_project(room)):
            continue
        if _asked_live(room, live, kept, (cid[:8], task, newer[:8])):
            continue
        if dirty(room):
            skipped.append((cid[:8], task, newer[:8]))
            continue
        if apply:
            close(cid, newer, goals.get(cid) or _records.recall_goal(cid) or {}, revoke)
        closed.append((cid[:8], task, newer[:8]))
    return closed, skipped


# ---------------------------------------------------------------------------------------- tasks that are already done


DONE_HOURS = 1.0
FINAL = _places.ENDED_STATES


def done_candidates(rooms, goals, now, hours, done):
    """`[(room, why)]`: the attempts of `rooms` whose task is already done on the project's base branch
    (`common.taskdone`; `done(room)` answers "" or the reason, probed once per project and task by the caller).
    rig-autodispatch-2026-10-11: three rooms kept working a pie-js task whose file had moved to `done/` on the base branch.
    Not an attempt that is merged, parked or superseded already (the room that closed the task is merged - or, before its
    merge is recorded, `done` answers "" because its own branch is in the base) and not one that moved within `hours`: a
    merge in progress is seconds, an hour of silence is not a merge."""
    out = []
    for room in rooms:
        cid, key = str(room.get("id") or ""), _key(room)
        row = goals.get(cid) or {}
        if not key or str(room.get("execution_status") or "") in FINAL or row.get("review_of"):
            continue
        if _mergetruth.is_merged(row) or row.get("parked") or _places.superseded_why(row):
            continue
        if _mergetruth.tags_merged(room.get("tags")):
            continue
        if _keeps(room, rooms, goals):
            continue                                              # 2026-10-19: a room that is running is not "idle" because its record is old
        idle = _epoch(room.get("updated_at") or room.get("created_at"))
        if idle is None or now - idle < hours * 3600:
            continue
        why = done(room)
        if why:
            out.append((room, why))
    return out


def run_done(rooms, goals, now, hours, done, dirty, abandon, apply=False, live=None, kept=None):
    """`(closed, skipped)`: lists of `(cid8, project, task, why)`. `abandon(cid)` removes the room, keeps its branch and
    revokes its key (the panel's `abandon`); a room whose own tree holds uncommitted work is skipped. Without `apply`
    nothing is done and `closed` is what would be. `live(room)` is the canvas's status NOW: a room it says to keep (running, or
    paused with its heir pending) is appended to `kept` as `item + (why,)` and left alone."""
    closed, skipped = [], []
    for room, why in done_candidates(rooms, goals, now, hours, done):
        tags = room.get("tags") or {}
        cid = str(room["id"])
        item = (cid[:8], str(tags.get("project") or tags.get("projects") or ""), str(tags.get("task") or ""), why)
        if _asked_live(room, live, kept, item):
            continue
        if dirty(room):
            skipped.append(item)
            continue
        if apply:
            try:
                abandon(cid)
            except Kept as why:
                if kept is not None:
                    kept.append(item + (str(why),))
                continue
        closed.append(item)
    return closed, skipped


# ---------------------------------------------------------------------------------- rooms nobody is coming back to


STALE_HOURS = 24.0
STALE_ENDABLE = _places.STALE_ENDABLE


def _short(cid):
    return str(cid or "").replace("-", "").strip()[:8]


def _reviewer_over(parent, by_short, held_of, done):
    """"" while the room a reviewer reads is still alive, else why not: it is gone from the canvas, over (`places.subject_over_why`,
    `places.ended_reason`: merged, closed, retired, abandoned, superseded by a newer attempt), or its task is already done."""
    room = by_short.get(_short(parent))
    held = held_of.get(_short(parent)) or {}
    why = _places.subject_over_why(held, subject_exists=room is not None)
    if not why and room is not None:
        why = _places.ended_reason(held, room.get("tags"))
    if not why and (held.get("handed_over") or held.get("task_parked")):
        why = "the room it reviews was handed over to an heir or its task parked"   # the heir gets its own reviewer; 2026-10-19: two reviewers of a handed-over room stood paused for 14 h
    if not why and room is not None:
        gone = done(room)
        why = "the task of the room it reviews is already done (%s)" % gone if gone else ""
    return why


def stale_candidates(rooms, goals, now, hours, done, recommended, owner, done_hours=None):
    """`[(room, rule, detail)]`: the rooms of `rooms` (canvas search items; `goals` is `{cid: goal record}`) a person will not
    come back to, over for `hours`, in a state that does no work (paused, idle, error, or finished without a merge). Four rules:
      ended       the rig itself ended it for good (`places.ended_by_rig`: the calls ceiling, the action budget or a repeat cut it, its ladder ended in
                  a split or a park and was told) - its task goes on as stages or as the owner's card, never in this room, and it holds no place
                  (2026-11-19: 34 such rooms sat paused for up to 8 days, `rig-stale-holds` reported each; no rule below named them);
      task_done   its task is merged, closed or in `done/` (`places.holds_nothing_why`, `done(room)` for the task file);
      superseded  a newer attempt of the same task exists and this is not the attempt the panel recommends (`recommended`,
                  `{task: cid}` as the panel's own task list names it), or the record says `superseded_by`;
      reviewer    a reviewer whose room is gone, merged, ended, superseded or on a finished task.
    Never: a room a person stopped by hand (`places.stopped_by_hand`; the rig's own stops, `places.RIG_STOP_WHY`, are not one), a TASK room whose
    short id is in `owner` (the panel's next_actor is the owner: a question, a park, a merge to confirm; a reviewer in `owner` whose subject is over
    is no one's decision any more and is ended, 2026-11-20), the recommended attempt of its task, or any room that works.
    2026-11-20: a task the base branch REJECTED is done for the reviewer rule and the `task_done` rule alike (`done(room)` answers
    for a rejected task too): 12 rooms sat paused 9-25 days on closed tasks.
    `hours` is the silence of every rule; `done_hours` (the setting `rooms.done_grace_hours`, shorter) is the silence of `task_done` alone - a room
    whose task is finished has nothing left to wait for. None: `hours` for all."""
    quiet, done_quiet = hours * 3600, (hours if done_hours is None else done_hours) * 3600
    newest = {}
    for room in rooms:
        key, created = _key(room), _epoch(room.get("created_at"))
        if key and created is not None and created >= newest.get(key, (0, ""))[0]:
            newest[key] = (created, str(room.get("id") or ""))
    by_short = {_short(room.get("id")): room for room in rooms}
    held_of = {_short(cid): row for cid, row in goals.items()}
    newest_review = {}                                            # {short id of the room read: (created, newest reviewer of it)}
    for room in rooms:
        read, created = _short((room.get("tags") or {}).get("reviewof")), _epoch(room.get("created_at"))
        if read and created is not None and created >= newest_review.get(read, (0, ""))[0]:
            newest_review[read] = (created, str(room.get("id") or ""))
    out = []
    for room in rooms:
        cid, tags = str(room.get("id") or ""), room.get("tags") or {}
        row, status = held_of.get(_short(cid)) or {}, str(room.get("execution_status") or "")
        parent = str(row.get("review_of") or tags.get("reviewof") or "")
        if status not in STALE_ENDABLE or _places.stopped_by_hand(row) or (_short(cid) in owner and not parent):
            continue                                              # a REVIEWER in `owner` is judged below: it is the owner's only while its subject lives
        if _keeps(room, rooms, goals):
            continue                                              # paused while its heir is still being put on its branch
        if status == "finished" and _places.ended_reason(row, tags):
            continue                                              # a merged card that finished is how a card ends, not a stale room
        idle = _epoch(room.get("updated_at") or room.get("created_at"))
        if idle is None or now - idle < min(quiet, done_quiet):
            continue
        age = now - idle

        def due(rule, age=age):
            return age >= (done_quiet if rule == "task_done" else quiet)
        if parent:
            why = _reviewer_over(parent, by_short, held_of, done)
            if not why and _short(cid) in owner:
                continue                                          # the owner's turn and its subject lives: left alone
            newer = newest_review.get(_short(parent), (0, ""))
            if not why and newer[1] and newer[1] != cid and newer[0] > (_epoch(room.get("created_at")) or 0):
                why = "a newer reviewer %s replaced it" % _short(newer[1])    # a hung reviewer is reaped and the next pass starts another
            if why and due("reviewer"):
                out.append((room, "reviewer", why))
            continue
        if _places.ended_by_rig(row):
            if due("ended"):
                out.append((room, "ended", str((row.get("ladder_state") or {}).get("rung") or "")))
            continue
        key = _key(room)
        gone = done(room) if key else ""
        why = _places.holds_nothing_why(row, tags, task_done=bool(gone))
        if why:
            if due("task_done"):
                out.append((room, "task_done", "its task is already done (%s)" % gone if gone else why))
            continue
        if not key:
            continue
        task = key[1]
        if _places.superseded_why(row):
            if due("superseded"):
                out.append((room, "superseded", str(row["superseded_by"])[:8]))
            continue
        pick, created = recommended.get(task), _epoch(room.get("created_at"))
        newer_created, newer = newest[key]
        if pick and _short(pick) != _short(cid) and created is not None and newer != cid and newer_created > created and due("superseded"):
            out.append((room, "superseded", _short(newer)))
    return out


# The fields of a room record that mean the room really changed (it ended, was replaced, merged, handed on or came back to work). Anything else a hook or a
# periodic pass writes into the record (stamps, counters, the stop before a removal) must not give a refused room a new life.
STAMP_FIELDS = tuple(_places.OVER_FLAGS) + ("merged", "merged_git", "outcome", "ceiling_cut", "stall_gave_up", "ladder_state")


def record_stamp(goal, room=None):
    """A short digest of what makes a room a different case: its canvas status and the `STAMP_FIELDS` of its record. A refusal count belongs to one such state."""
    goal = goal or {}
    state = {key: goal.get(key) for key in STAMP_FIELDS if goal.get(key) not in (None, "", False)}
    state["status"] = str((room or {}).get("execution_status") or "")
    return hashlib.sha1(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()[:12]


def run_stale(rooms, goals, now, hours, done, recommended, owner, dirty, abandon, apply=False, live=None, kept=None, paused=None, done_hours=None,
              refused=None, tries=None, give_up=None):
    """`(ended, skipped)`: lists of `(cid8, project, task, rule, detail)`; `skipped` are the rooms whose own tree holds
    uncommitted work. With `apply` each ended room first gets one card note saying why and naming the branch it leaves (`stale_sweep.<rule>`),
    then `abandon(cid)` - the panel's `abandon`: the room removed, its branch kept, its key revoked. Without it nothing is
    done and `ended` is what would be. `paused(project)`: the owner paused the project - its rooms are left alone unless their task is done
    (`task_done`: nothing is left to resume).
    `refused` (the caller keeps it between passes, `{cid8: {n, why, stamp}}`) remembers the rooms `abandon` could not delete: a `roomgc.DeleteRefused` (the
    panel failed, the room is not working) of the same cause at the same record `tries` times in a row (`budgets.STALE_DELETE_TRIES`) is the last:
    the room is listed once in `kept` as undeletable, `give_up(item, why, n)` tells the owner once, and the room is not offered again until its
    record changes. Any other outcome (deleted, `Kept` for work that could not be saved or a room that works, another cause) clears or restarts the count;
    a room no longer in `rooms` drops out."""
    ended, skipped = [], []
    if refused is not None:
        present = {str(room.get("id") or "")[:8] for room in rooms}
        for gone in [key for key in refused if key not in present]:
            del refused[gone]
    for room, rule, detail in stale_candidates(rooms, goals, now, hours, done, recommended, owner, done_hours=done_hours):
        tags, cid = room.get("tags") or {}, str(room["id"])
        item = (cid[:8], _project(room), str(tags.get("task") or ""), rule, detail)
        if paused and rule != "task_done" and paused(item[1]):
            continue
        stamp = record_stamp(goals.get(cid), room)
        mark = refused.get(cid[:8]) if refused is not None else None
        if mark and mark.get("stamp") != stamp:
            del refused[cid[:8]]                                  # the record changed: a new life for the room
            mark = None
        if mark and tries and mark.get("n", 0) >= tries:
            continue                                              # undeletable: said once when it was given up
        if _asked_live(room, live, kept, item):
            continue
        if dirty(room):
            skipped.append(item)
            continue
        if apply:
            try:
                abandon(cid)                                      # first: a room that is kept (`Kept`) gets no note saying it was ended
            except _roomgc.DeleteRefused as why:
                n = (mark["n"] if mark and mark.get("why") == str(why) else 0) + 1
                if refused is not None and tries:
                    refused[cid[:8]] = dict(n=n, why=str(why), stamp=stamp)
                if refused is not None and tries and n >= tries:
                    if kept is not None:
                        kept.append(item + ("cannot be deleted, given up after %d refusals: %s" % (n, why),))
                    if give_up:
                        give_up(item, str(why), n)
                elif kept is not None:
                    kept.append(item + (str(why),))
                continue
            except Kept as why:
                if refused is not None:
                    refused.pop(cid[:8], None)                    # another reason to keep it: the count of the refusal ends
                if kept is not None:
                    kept.append(item + (str(why),))
                continue
            if refused is not None:
                refused.pop(cid[:8], None)
            _records.card_record_outcome(cid, "stale_sweep", "abandoned",
                                         _i18n.t("stale_sweep." + rule, detail=detail, hours="%g" % (done_hours if rule == "task_done" and done_hours is not None else hours),
                                                 branch=branch_of(room, goals.get(cid))), "bridge")
        ended.append(item)
    return ended, skipped
