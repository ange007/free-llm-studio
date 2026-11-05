"""`rigcore.state.model` - the snapshot: every open task's answer, its card, its stages, every room's role, the counts. Pure.

`build_state(bundle, prev, now)` is the one place that states a task: it takes the holder `roles` chose, builds that room's row the way the pages
did (`states.task_state`, unchanged), reads the task's `cause` from the HOLDER's own record (the old readers took the newest record of the task,
which was another room's), and puts the task, its card, the stages and the counts together once. The pieces that decide a state
(`states.task_state`, `inbox.KIND_OF`, `inbox.counts`, `stages`) are the pages' own, called from here; the pages stop calling them in step 12.

A card exists exactly when the task's next actor is the owner. A holder that is `outranked_newer` (an older green attempt chosen over a newer one)
that would read `mergeable` reads `waiting`/`regate_on_base` until `bundle["regate"][cid]` says its head, merged onto the current base, was
measured green (the act phase asks for that measurement); it is then the owner's, whatever the project's auto-merge setting.
"""
import rigcore.common.cause as _cause
import rigcore.common.text as _text
import rigcore.common.places as _places
import rigcore.common.taskfile as _taskfile
import rigcore.panel.inbox as _inbox
import rigcore.panel.stages as _stages
import rigcore.panel.states as _states
import rigcore.state as _state
import rigcore.state.closeplan as _closeplan
import rigcore.state.roles as _roles

CLEAN_CAUSE = {"gate": "", "why": "", "kind": "", "next": "", "claim": "", "pending": False, "superseded": False, "stale_brief": False}
CHANGES_KEPT = 200                       # holder and state changes remembered in a snapshot, newest last


def _goal_of(row, goal):
    """The goal record of the room, else what its canvas tags say of it (the panel-started room that has no record: `records.recall_goal`'s fallback)."""
    if goal:
        return goal
    return {"review_verdict": row["review_verdict"], "merge_ok": row["merge_ok"], "check_state": row["check_state"], "branch": row["branch"],
            "created": row["created"], "merge_why": row["merge_why"], "check_line": row["check_line"]}


def _look_pending(goal, ended_at, now):
    """Whether a finished room's tree may still hold work the bridge has not looked at yet (`records.work_pending`, which needs the whole bridge to import)."""
    if not str(goal.get("branch") or "").startswith("task/") or goal.get("review_of"):
        return False
    state = goal.get("left_work_state")
    if state in ("clean", "committed"):
        return bool(ended_at) and float(goal.get("left_work_at") or 0) < float(ended_at) - 60
    if state:
        return True
    return bool(ended_at) and now - float(ended_at) < _cause.LOOK_GRACE_S


def _cause_of(row, goal, task, edit, only_attempt, audit, now):
    """The task's `cause` from the holder's record (`panel.rooms.task_cause_fields`): its gate, what the audit read it to have left, whether the bridge's look
    at its tree is pending, whether its work was thrown away (`superseded`), or the brief edited since (`stale_brief`)."""
    goal = _goal_of(row, goal)
    cid8 = row["cid"][:8]
    judged = (audit.get("judged") or {}).get(task) or {}
    own = str(judged.get("cid") or "")[:8] == cid8
    mark = (audit.get("told") or {}).get(task) or {}
    pending = (not own and row["status"] == "finished" and _look_pending(goal, _places.epoch(row["updated"]), now))
    gate = _cause.gate_of(goal)
    standing = (goal.get("automerge_blocked") or {}).get("why") if gate == _cause.MERGE_REFUSED_OTHER else ""
    created = _roles.at_of(goal.get("created") or row["created"])
    cause = {"gate": gate, "why": _text.trim_words(standing or goal.get("merge_why") or goal.get("check_line") or "", _cause.WHY_SHOWN),
             "kind": str(judged.get("kind") or "") if own else (str(mark.get("kind") or "") if str(mark.get("cid") or "")[:8] == cid8 else ""),
             "next": str(judged.get("next") or "") if own else "", "claim": str(mark.get("claim") or "") if own else "", "pending": pending,
             "stale_brief": bool(edit and created and edit > created), "superseded": bool(gate == _cause.REVIEW_STALE and only_attempt)}
    if gate == _cause.REVIEW_CHANGES:
        cause["fix_pending"] = bool(goal.get("fix_coming"))
    return cause


def _room_dict(row, room, bundle, ask):
    """The holder as `states.task_state` reads a room: the `/api/dash/tasks` row's `room`, from the one set of inputs."""
    dec = (bundle.get("decisions") or {}).get(row["cid"])
    keys = ("status", "queue", "updated", "last_step", "branch", "project", "task", "merge_ok", "merge_why", "reviewed", "carried_ok", "check_state", "check_line",
            "outcome", "outcome_note", "fail_code", "pending_action", "auto_fix_rounds", "review_rounds", "review_cid", "review_verdict", "held", "held_attempts",
            "held_gave_up")
    out = {key: row[key] for key in keys}
    out["merge_code"] = str(row.get("merge_code") or "")     # the gate's code: what the panel decides from (`panel.ending`), never the sentence
    out.update(room_id=row["cid"], cid=row["cid"][:8], merged=room["merged"], deciding=dec, dead=room["live"] == "stuck", ask_open=bool(ask),
               released=room["released"])
    return out


def _regated(bundle, cid, project):
    """True when the head of `cid` merged onto the project's current base was measured green (`bundle["regate"]`, written by the act phase)."""
    base = (((bundle.get("projects") or {}).get(project) or {}).get("git") or {}).get("sha")
    got = (bundle.get("regate") or {}).get(cid) or {}
    return bool(base) and got.get("base") == base and got.get("green") is True


def _answer_of(bundle, row, room_dict, holder, ids, automerge):
    answer = _states.task_state(row, room_dict, ids, automerge)
    if holder and holder["outranked_newer"] and answer["state"] == "mergeable":
        if _regated(bundle, room_dict["room_id"], room_dict["project"]):
            answer = dict(answer, next_actor="owner")                      # re-gated on the current base: the owner merges it, never the rig
        else:
            answer = _states._answer("waiting", "regate_on_base")
    return answer


def _card_of(kind, group, row, room_dict, answer, project, ask, working, now):
    cid = room_dict["room_id"] if room_dict else ""
    card = {"kind": kind, "group": group, "state": answer["state"], "reason": answer["reason"], "project": project, "task": row["id"], "room": cid,
            "room_status": room_dict["status"] if room_dict else "", "task_open": True, "working": working, "ask": None}
    if kind == "ask":
        card["ask"] = {"can_answer": bool(cid)}
    out = {"id": "%s:%s/%s@%s" % (kind, project, row["id"], cid[:8]), "kind": kind, "group": group, "room": cid,
           "waiting_min": _inbox._waiting_min(row, room_dict or {}, now), "why": _inbox._why(room_dict or {}), "actions": _inbox._actions(kind, card, {})}
    return out


def _tasks_of_project(bundle, project, entry, rooms, holders, now):
    """The open tasks of one project: `(task entries, lines for the counts, cards, judged tuples for the stages, info)`."""
    rows, ids = entry.get("tasks") or [], [r["id"] for r in entry.get("tasks") or []]
    by_cid = {r["cid"]: r for r in bundle.get("rooms") or []}
    goals, asks, audit = bundle.get("goals") or {}, bundle.get("asks") or {}, bundle.get("audit") or {}
    judged, info, out = [], [], {}
    for row in rows:
        key = "%s/%s" % (project, row["id"])
        holder = holders.get(key)
        room = rooms.get(holder["cid"]) if holder else None
        rrow = by_cid.get(holder["cid"]) if holder else None
        ask = asks.get(holder["cid"]) if holder else None
        if ask and _inbox.ask_is_stale(ask, rrow["status"]):
            info.append(_inbox._stale_ask(project, row["id"], holder["cid"], ask))
            ask = None
        room_dict = _room_dict(rrow, room, bundle, ask) if holder else {}
        edit = float((bundle.get("edits") or {}).get(key) or 0)
        goal = goals.get(holder["cid"]) if holder else None
        cause = dict(CLEAN_CAUSE) if not holder else _cause_of(
            rrow, goal, row["id"], edit, _roles.attempt_only(bundle, project, goal), audit, now)
        carried = [d for d in _taskfile.depends_ids(row.get("depends_on"))
                   if ((by_cid.get((holders.get("%s/%s" % (project, d)) or {}).get("cid")) or {}).get("carried_ok"))]
        full = dict(row, stop=entry.get("stop"), owner_hold=(bundle.get("owner_hold") or {}).get(key), cause=cause, carried_deps=carried, room=room_dict)
        answer = _answer_of(bundle, full, room_dict, holder, ids, bool(entry.get("automerge")))
        judged.append((full, room_dict, room_dict.get("room_id", ""), ask, answer))
        out[key] = {"project": project, "task": row["id"], "holder": holder["cid"] if holder else "", "holder_rule": holder["rule"] if holder else "",
                    "outranked_newer": bool(holder and holder["outranked_newer"]), "card": None, "stop": "", "parent": "", "stages": [],
                    "owner_hold": ((bundle.get("owner_hold") or {}).get(key) or {}).get("kind", ""),
                    "blocked_why": str(((goal or {}).get("automerge_blocked") or {}).get("why") or "")[:160],
                    "merged_at": room["merged_when"] if holder and holder["rule"] == "a" else None,
                    "rooms": sorted(c for c, r in rooms.items() if r["project"] == project and r["task"] == row["id"] and r["kind"] != "service")}
    return out, judged, info


def _since(prev_task, task, answer, now):
    """`(since, holder_since)`: when this state, and this holder, began (kept from the previous snapshot while they are the same)."""
    same = prev_task and (prev_task.get("state"), (prev_task.get("reason") or {}).get("code"), prev_task.get("next_actor")) == (
        answer["state"], answer["reason"]["code"], answer["next_actor"])
    holder_same = prev_task and prev_task.get("holder") == task["holder"]
    return (prev_task["since"] if same else now), (prev_task.get("holder_since", now) if holder_same else now)


def _label(task):
    return "%s/%s/%s" % (task["state"], task["reason"]["code"], task["holder"][:8])


def build_state(bundle, prev=None, now=None):
    """The snapshot of one bundle: `{version, at, inputs_ok, inputs, tasks, rooms, counts, info, closed, changes, absent}` (the producer adds `built_ms`,
    `rules` and the violations)."""
    now = bundle["at"] if now is None else now
    prev = prev or {}
    rooms, holders, absent = _roles.classify_rooms(bundle, prev, now)
    tasks, cards, lines, info, closed = {}, [], [], [], []
    goals = bundle.get("goals") or {}
    by_cid = {r["cid"]: r for r in bundle.get("rooms") or []}
    busy = _busy_tasks(rooms)
    for project, entry in sorted((bundle.get("projects") or {}).items()):
        mine, judged, extra = _tasks_of_project(bundle, project, entry, rooms, holders, now)
        info += extra
        rows = [j[0] for j in judged]
        parent_of = _inbox._umbrellas(judged, rows)
        stages_of = {}
        for stage in [r["id"] for r in rows]:
            if parent_of.get(stage):
                stages_of.setdefault(parent_of[stage], []).append(stage)
        for full, room_dict, cid, ask, answer in judged:
            key = "%s/%s" % (project, full["id"])
            task = mine[key]
            task.update(state=answer["state"], next_actor=answer["next_actor"], reason=answer["reason"], parent=parent_of.get(full["id"], ""),
                        stages=list(stages_of.get(full["id"], [])))
            task["since"], task["holder_since"] = _since((prev.get("tasks") or {}).get(key), task, answer, now)
            verdict = ((bundle.get("dispatch") or {}).get("verdicts") or {}).get(key)
            task["dispatch"] = {"verdict": "eligible" if verdict[0] == "eligible" else "held", "category": verdict[0], "code": verdict[1]} if verdict else None
            task["automerge_at"] = float((goals.get(cid) or {}).get("automerge_at") or 0) or None
            working = key in busy
            if answer["next_actor"] == "owner":
                kind, group = _inbox.GAVEUP if answer["state"] == "gaveup" else _inbox.KIND_OF.get(answer["reason"]["code"], ("merge", "merge"))
                task["card"] = _card_of(kind, group, full, room_dict, answer, project, ask, working, now)
                cards.append(dict(task["card"], project=project, task=full["id"]))
            else:
                line = {"project": project, "task": full["id"], "state": answer["state"], "reason": answer["reason"], "room": cid}
                stop = _states.stop_of(full) if _states.is_stopped(answer) or answer["reason"]["code"] in ("umbrella", "umbrella_stuck") else {}
                task["stop"] = stop.get("code", "") if stop else ""
                lines.append(line)
                if full.get("assumptions") and not cid:
                    info.append({"kind": "assumptions", "group": _inbox.INFO, "project": project, "task": full["id"], "assumptions": list(full["assumptions"])})
        tasks.update(mine)
    for cid, ask in sorted((bundle.get("asks") or {}).items()):          # a question whose room is not the holder of an open task: never a card
        row = by_cid.get(cid) or {}
        if cid not in {t["holder"] for t in tasks.values()}:
            info.append(dict(_inbox._stale_ask(row.get("project") or "", row.get("task") or "", cid, ask), kind="ask_off_holder"))
    out_rooms = _rooms_out(bundle, rooms, tasks, now)
    snapshot = {"version": _state.VERSION, "at": now, "inputs_ok": bool(bundle.get("inputs_ok")), "inputs": bundle.get("inputs") or {}, "tasks": tasks,
                "rooms": out_rooms, "counts": _inbox.counts(cards, lines), "info": info, "closed": closed, "absent": absent}
    snapshot["changes"] = ((prev.get("changes") or []) + _changes(prev.get("tasks") or {}, tasks, now))[-CHANGES_KEPT:]
    return snapshot


def _busy_tasks(rooms):
    """The `project/task` keys a room works on now: an attempt that is working or waiting, or a helper whose subject is one (their changing actions are off)."""
    by_short = {_roles.short_id(cid): room for cid, room in rooms.items()}
    keys = set()
    for room in rooms.values():
        if room["live"] in _roles.NEEDS_PLACE:
            owner = by_short.get(_roles.short_id(room["of"])) if room["kind"] in _roles.HELPERS else room
            if owner and owner["task"]:
                keys.add("%s/%s" % (owner["project"], owner["task"]))
    return keys


def _changes(before, after, now):
    """`[{key, from, to, at}]` for every task whose state, reason or holder moved since the previous snapshot."""
    out = []
    for key, task in after.items():
        old = before.get(key)
        if old and _label(old) != _label(task):
            out.append({"key": key, "from": _label(old), "to": _label(task), "at": now})
    return out


def _rooms_out(bundle, rooms, tasks, now):
    """The rooms as the snapshot keeps them, each with its close plan (`closeplan`, computed here, shown from step 9)."""
    goals, policy = bundle.get("goals") or {}, bundle.get("settings") or {}
    heirs = {}
    for row in bundle.get("rooms") or []:
        if row.get("inherit_of"):
            heirs.setdefault(_roles.short_id(row["inherit_of"]), []).append(row["cid"])
    out = {}
    for cid, room in rooms.items():
        task = tasks.get("%s/%s" % (room["project"], room["task"])) or {}
        holder = rooms.get(task.get("holder")) if task.get("holder") else None
        stop = ((bundle.get("projects") or {}).get(room["project"]) or {}).get("stop")
        if (stop or {}).get("code") == "project_off":
            stop = None                  # nobody listed the project: the dispatcher opens no room there, but a room that exists is closed on its own clock
        ctx = {"now": now, "grace_h": policy.get("close_grace_h"), "holder": holder, "holder_since": task.get("holder_since"), "stop": stop,
               "heirs": heirs.get(_roles.short_id(cid), [])}
        room["close"] = _closeplan.close_plan(room, goals.get(cid), ctx)
        out[cid] = {key: room[key] for key in ("project", "task", "kind", "role", "of", "origin", "status", "live", "silent_min", "holds_place", "released", "branch",
                                               "branch_shared_with", "ahead", "card", "close")}
    return out
