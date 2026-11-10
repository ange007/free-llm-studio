"""`rigcore.state.roles` - which room is a task's, and what every room is for it. Pure: a bundle in (`inputs.gather_inputs`), rooms out.

One answer to "which room speaks for this task" replaces the eight rules the pages kept (design A(a)). A room's `kind` is `attempt`, `reviewer`,
`resolver` or `service`; its `role` is decided in this order, first match wins:

    done        the attempt is merged and that merge is newer than the task's last re-open; or the task's file is in `done/` on the base
    orphan      a rig-started attempt whose task is gone (not open, not in `done/` on the base) for ORPHAN_BUILDS builds in a row, git and the
                task folder readable and the tree on its base; or a helper whose subject is over. An input error never makes an orphan
    current     the holder (below)
    reviewer / resolver   a helper whose subject is the holder
    superseded  every other attempt (and a helper whose subject is not the holder); `service` is a room with no task

The holder of an open task, first match wins:

    a  a merged attempt whose merge is newer than the file's last re-open (the owner's edit, or the file entering the open folder) while the file
       is still open: the task reads `merged`
    b  an attempt carrying the owner's decision the rig is carrying out
    c  an attempt that is working or waiting, or quiet, and whose task the rig did not stop it for as moved on: the newest by `created`
    d  the recommended attempt (`recommend`, the panel's one ranking `attemptrank`) of those eligible: the last room of its branch (`branch_tips`), not a helper,
       not moved on (parked for the owner may: the pages name a parked current attempt), not superseded, created after the owner's last edit of the brief, its approved head on its branch and not only under an
       `attempt/` tag. When it is older than the newest eligible attempt the holder is `outranked_newer`
    e  none

`live` of a room is one reading of its status and silence: working, waiting, quiet (idle or paused, silent less than its lane's stuck limit),
stuck (past it), stopped (error), ended, unknown (a status nobody can read, or a canvas list older than CANVAS_FRESH_S).
"""
import rigcore.common.attemptrank as _attemptrank
import rigcore.common.places as _places
import rigcore.panel.states as _states

ORPHAN_BUILDS = 3                  # builds in a row a rig-started room's task must be absent before the room is an orphan
CANVAS_FRESH_S = 120               # a canvas list older than this says nothing about any room's `live`
ENDED = ("finished", "deleted", "deleting")
NEEDS_PLACE = ("working", "waiting")
HELPERS = ("reviewer", "resolver")
OVER_FLAGS = ("retired", "closed", "abandoned", "superseded_by", "handed_over", "task_parked")   # a goal-record mark that says the room's work is over


def short_id(cid):
    return str(cid or "").replace("-", "").strip()[:8]


def at_of(text):
    return _places.epoch(text) or 0.0


def silent_of(row, now):
    """Minutes since the room's last step (its own doing, `last_step`), else since the canvas stamp; None when neither is readable."""
    then = row.get("last_step")
    then = _places.epoch(row.get("updated")) if then is None else then
    return None if then is None else max(0.0, (now - float(then)) / 60.0)


def stuck_limit(row, limits):
    """The silence past which an idle or paused room is stuck: its lane's, else the rig's (`states.room_limits`)."""
    lane = ((limits or {}).get("lanes") or {}).get(str(row.get("queue") or "")) or {}
    return lane.get("stuck_min", (limits or {}).get("stuck_min", _states.STUCK_MIN))


def live_of(row, silent, limits, fresh):
    """`working | waiting | quiet | stuck | stopped | ended | unknown`: the one reading of a room's liveness."""
    status = str(row.get("status") or "").lower()
    if not fresh:
        return "unknown"
    if status in ("running", "starting"):
        return "working"
    if status == "waiting_for_confirmation":
        return "waiting"
    if status in ("idle", "paused"):
        return "stuck" if silent is not None and silent >= stuck_limit(row, limits) else "quiet"
    if status in ("stuck", "error"):
        return "stopped"
    return "ended" if status in ENDED else "unknown"


def holds_a_place(room):
    """True when the room holds a place of its project: the holder, unless it is a silent room the dispatcher has let go (`released`:
    `places.released`, the one hold rule - it stays the task's holder and its card says the next room continues its branch), or an attempt
    that is working (the owner's second room, a resumed room). A helper is a lane and never a place; an attempt that is done or an orphan holds
    nothing."""
    if room["kind"] != "attempt" or room["role"] in ("done", "orphan"):
        return False
    return room["live"] in NEEDS_PLACE or (room["role"] == "current" and not room.get("released"))


def task_filed_as(bundle, project, task):
    """`open` (the task file is in the open folder), `done` (it is in `done/` on the base), `rejected` (it is in `rejected/` on the base: nothing was done,
    `taskfile.place_of`), `gone` (none of them, and git and the folder were read), else `unknown`."""
    entry = (bundle.get("projects") or {}).get(project) or {}
    if any(row["id"] == task for row in entry.get("tasks") or []):
        return "open"
    git = entry.get("git") or {}
    if task in (git.get("rejected") or []) and task not in (git.get("done") or []):
        return "rejected"
    if task in (git.get("done") or []):
        return "done"
    return "gone" if entry.get("readable") and git.get("readable") else "unknown"


def merged_at(room, goal):
    """When the attempt merged: the merge ledger line kept in its record, else the room's last stamp (a merged room is finished and written little)."""
    return float((goal or {}).get("merged_at") or 0) or at_of(room["updated"])


def attempt_only(bundle, project, goal):
    """True when the head the review approved lives only under an `attempt/` tag (work the owner threw away): no branch of the project is at it."""
    head = str((goal or {}).get("review_ok_head") or "")
    refs = (((bundle.get("projects") or {}).get(project) or {}).get("git") or {}).get("refs") or {}
    return bool(head) and head in (refs.get("attempts") or {}).values() and head not in (refs.get("heads") or {}).values()


def recommend(attempts):
    """The attempt a person would pick: the panel's own ranking (`attemptrank.pick_recommended_attempt`, the one rule), over the rooms as the panel
    reads them - recency is when the room's record was last written (`written_at`), the canvas's stamp only for a room with no record."""
    cards = [{"room": a, "execution_status": a["status"], "test_green": a["test_green"], "merge_ok": a["merge_ok"], "reviewed": a["reviewed"],
              "review_verdict": a["review_verdict"], "updated": a.get("record_at") or at_of(a["updated"]), "ahead": a["ahead"] or 0, "started": _attemptrank.started_of(a),
              "active": at_of(a["updated"])} for a in attempts]
    return _attemptrank.pick_recommended_attempt(cards)["room"]


def branch_tips(attempts):
    """The attempts that may speak for their branch. One branch is one attempt, continued (owner rule 2026-09-27, one branch per task): a hand-over's
    heir, a fix round or a re-dispatch works on in a fresh room, so of the rooms on one branch only the one that continued it last is a candidate -
    a room no other names as its predecessor (`inherit_of`), the newest by `created` (`taskrows`' own fold of a task's records by branch). A room with
    no branch is its own. 2026-10-27: the model named the reviewed predecessor of four hand-overs (d9c92fe5, ae0d1120, 12b6e647, 5c3003c4) while
    their heirs held the branch, and read a fix round as pending that the heir already was."""
    by_branch, out = {}, []
    for room in attempts:
        if room["branch"]:
            by_branch.setdefault(room["branch"], []).append(room)
        else:
            out.append(room)
    for rooms in by_branch.values():
        named = {short_id(r.get("inherit_of")) for r in rooms if r.get("inherit_of")}
        last = [r for r in rooms if short_id(r["cid"]) not in named] or rooms
        out.append(max(last, key=lambda r: r["created"]))
    return out


def _base_room(row, goal, now, limits, fresh, bundle):
    silent = silent_of(row, now)
    refs = ((((bundle.get("projects") or {}).get(row["project"]) or {}).get("git") or {}).get("refs") or {})
    kind = row["kind"]
    return {"cid": row["cid"], "project": row["project"], "task": row["task"], "kind": kind, "role": "", "of": row.get("of") or "", "origin": row["origin"],
            "status": row["status"], "live": live_of(row, silent, limits, fresh), "silent_min": None if silent is None else round(silent, 1),
            "holds_place": False, "last_step": row["last_step"], "branch": row["branch"], "inherit_of": row.get("inherit_of") or "", "branch_shared_with": [], "ahead": (refs.get("ahead") or {}).get(row["branch"]),
            "created": at_of(row["created"]), "updated": row["updated"], "merged": bool(row["merged"]), "merge_ok": bool(row["merge_ok"]),
            "reviewed": bool(row["reviewed"]), "review_verdict": row["review_verdict"], "test_green": (goal or {}).get("test_green"),
            "record_at": float((goal or {}).get("written_at") or 0), "card": None, "close": None,
            "released": _places.released(row["status"], goal, row["last_step"], now)}


def _eligible(room, goal, edit, bundle):
    """May the room be the task's holder by `recommend`: not superseded, not moved on - except parked for the owner, which the current attempt
    may be (`places.speaks_for_task(current=True)`, the pages' rule: owner decision 2026-10-31) - made after the owner's last edit of the brief,
    its approved head on its branch."""
    goal = goal or {}
    if (_places.task_moved_on(goal) and not _places.parked_for_owner(goal)) or _places.superseded_why(goal):
        return False
    if edit and room["created"] <= edit:
        return False
    return not attempt_only(bundle, room["project"], goal)


def pick_holder(attempts, goals, ctx, bundle, deciding):
    """`{cid, rule, outranked_newer}` for the task whose attempts are `attempts` (rooms with a `role` not yet set to `done` by the file, orphans
    removed), or None. `ctx` is `{file, reopen, edit}` of the task."""
    merged = [a for a in attempts if a["merged_new"]]
    if merged and ctx["file"] == "open":
        return {"cid": max(merged, key=lambda a: a["merged_when"])["cid"], "rule": "a", "outranked_newer": False}
    live = [a for a in attempts if a["role"] not in ("done", "orphan")]
    for room in live:
        if room["cid"] in deciding:
            return {"cid": room["cid"], "rule": "b", "outranked_newer": False}
    working = [a for a in live if a["live"] in NEEDS_PLACE + ("quiet",) and not _places.task_moved_on(goals.get(a["cid"]))]
    if working:
        return {"cid": max(working, key=lambda a: a["created"])["cid"], "rule": "c", "outranked_newer": False}
    eligible = [a for a in branch_tips(live) if _eligible(a, goals.get(a["cid"]), ctx["edit"], bundle)]
    if not eligible:
        return None
    pick, newest = recommend(eligible), max(eligible, key=lambda a: a["created"])
    return {"cid": pick["cid"], "rule": "d", "outranked_newer": pick["created"] < newest["created"]}


def _subject_over(subject, goal, fstate, fresh):
    """Why a helper's subject is over, "" while it is not: gone from the canvas (a fresh list), merged, a mark in its record, its task done."""
    if subject is None:
        return "its subject is gone from the canvas" if fresh else ""
    if subject["merged"] or any((goal or {}).get(flag) for flag in OVER_FLAGS):
        return "its subject is over"
    return {"done": "its task is done", "rejected": "its task was rejected"}.get(fstate, "")


def classify_rooms(bundle, prev, now):
    """`(rooms, holders, absent)`: `{cid: room}`, `{"project/task": holder}` and the per-task counts of builds a task has been absent (kept in the snapshot)."""
    inputs, limits = bundle.get("inputs") or {}, bundle.get("limits") or {}
    canvas = inputs.get("canvas") or {}
    fresh = bool(canvas.get("ok")) and now - float(canvas.get("at") or 0) <= CANVAS_FRESH_S
    sound = all((inputs.get(name) or {}).get("ok") for name in ("canvas", "goal_records", "projects"))
    goals, edits = bundle.get("goals") or {}, bundle.get("edits") or {}
    deciding = set((bundle.get("decisions") or {}))
    cards = bundle.get("cards") or {}
    rooms = {}
    for row in bundle.get("rooms") or []:
        room = _base_room(row, goals.get(row["cid"]), now, limits, fresh, bundle)
        room["card"] = ({"open": True, "touched_at": cards[row["cid"]]["touched_at"]} if row["cid"] in cards else None)
        rooms[row["cid"]] = room
    by_short = {short_id(cid): room for cid, room in rooms.items()}
    tasks = {}
    for room in rooms.values():
        if room["kind"] == "attempt":
            tasks.setdefault("%s/%s" % (room["project"], room["task"]), []).append(room)
        elif room["kind"] == "service":
            room["role"] = "service"
    holders, absent = {}, {}
    for key, attempts in tasks.items():
        project, task = attempts[0]["project"], attempts[0]["task"]
        git = (((bundle.get("projects") or {}).get(project) or {}).get("git") or {})
        ctx = {"file": task_filed_as(bundle, project, task), "edit": float(edits.get(key) or 0),
               "reopen": max(float((git.get("reopened") or {}).get(task) or 0), float(edits.get(key) or 0))}
        gone = ctx["file"] == "gone" and sound and bool(git.get("on_base")) and not git.get("staged")
        absent_n = (float(((prev or {}).get("absent") or {}).get(key) or 0) + 1) if gone else 0
        if absent_n:
            absent[key] = int(absent_n)
        for room in attempts:
            room["merged_new"] = bool(room["merged"]) and merged_at(room, goals.get(room["cid"])) > ctx["reopen"]
            room["merged_when"] = merged_at(room, goals.get(room["cid"]))
            if room["merged_new"] or ctx["file"] in ("done", "rejected"):          # a rejected task is over too: nothing more is done on it
                room["role"] = "done"
            elif room["origin"] == "rig" and absent_n >= ORPHAN_BUILDS:
                room["role"] = "orphan"
        holder = pick_holder(attempts, goals, ctx, bundle, deciding) if ctx["file"] == "open" else None      # only an open task has a holder
        if holder:
            holders[key] = holder
        for room in attempts:                                # a merged holder (rule a) stays `done`: the task reads merged
            if room["role"] == "":
                room["role"] = "current" if holder and room["cid"] == holder["cid"] else "superseded"
        by_branch = {}
        for room in attempts:
            if room["branch"]:
                by_branch.setdefault(room["branch"], []).append(room["cid"])
        for room in attempts:
            room["branch_shared_with"] = [c for c in by_branch.get(room["branch"], []) if c != room["cid"]]
        for room in attempts:
            room["holds_place"] = holds_a_place(room)
    for room in rooms.values():                               # a helper, once its subject has its role
        if room["kind"] not in HELPERS:
            continue
        subject = by_short.get(short_id(room["of"]))
        fstate = task_filed_as(bundle, subject["project"], subject["task"]) if subject and subject["task"] else ""
        if _subject_over(subject, goals.get(subject["cid"]) if subject else None, fstate, fresh) or (subject and subject["role"] == "orphan"):
            room["role"] = "orphan"
        elif subject and subject["role"] == "current":
            room["role"] = room["kind"]
        else:
            room["role"] = "superseded"
    return rooms, holders, absent
