"""`rigcore.panel.projects` - what `GET /api/projects` answers (docs/research/panel-redesign-2026-10-04/design.md, the
Projects page): one row per project, and under it the project's open tasks.

Nothing is decided here. The state of a task, who acts next and the numbers are `rigcore.panel.inbox` (`inbox_answer`,
which is `rigcore.panel.states` applied to every open task, and `counts`): this module asks it once and groups what it
says by project, so a project's counts, the Now page's queue and the inbox's badge are the same numbers. A project's
`open` is `inbox.counts` of that project's own cards and rig lines; summed over the projects it is the inbox's `open`.

A row carries: the open tasks by state (`open`), what is running now (`running`), the last merge, the oldest thing that
waits for the owner, and the closed tasks the project's `done/` folder still names. A task carries its state and reason
as codes plus numbers (the page owns the words), `mine` when the owner acts next, and `depth` 1 when it is a stage that
stands under its umbrella. Owner text (the "about" line) is scrubbed and has no markdown left in it.

Pure rules, no I/O: the host hands over the task rows, the bridge's open questions, the rooms and the project policy.
"""
import re
import time

import rigcore.common.clock as _clock
import rigcore.panel.inbox as _inbox
import rigcore.common.scrub as _scrub
import rigcore.panel.stages as _stages

# The order of a project's tasks: what needs a person first, then what moves, then what waits.
ORDER = ("needs", "gaveup", "deciding", "mergeable", "working", "reviewing", "paused", "waiting", "queued")
ABOUT_LIMIT = 160
SUMMARY_LIMIT = 300
WEEK = 7 * 86400
JUNK_ABOUT = re.compile(r"^\W*\d*\W*$|^Salvage\b")      # "1." and the pointer to a salvaged room: not what the task is about


def _held(hold, keys):
    """The part of a hold the page draws: `keys` of it, and `indefinite: True` only for the owner's "until I resume" (whose `until` is not an end)."""
    out = {key: hold.get(key) for key in keys}
    if hold.get("indefinite"):
        out["indefinite"] = True
    return out


def _rank(task):
    return ORDER.index(task["state"]) if task["state"] in ORDER else len(ORDER)


def _about(row):
    """The task's own first words, scrubbed, with none of the lines that say nothing (`1.`, a salvage path)."""
    text = _scrub.plain((row or {}).get("about"), ABOUT_LIMIT)
    return "" if JUNK_ABOUT.search(text) else text


def _task(item, row, mine):
    """One open task: the state the inbox gave it, and the task file's own facts."""
    row = row or {}
    return {"id": item["task"], "state": item["state"], "reason": item["reason"], "mine": mine, "room": item.get("room") or "",
            "kind": item.get("kind") or "", "waiting_min": item.get("waiting_min") or 0, "depth": 0,
            "about": _about(row), "severity": str(row.get("severity") or ""),
            "age_min": int(float(row.get("age") or 0) * 1440), "parent": str(row.get("parent_task") or ""),
            "umbrella": _stages.is_umbrella(row.get("blocked_on")), "stages": 0, "ended": item.get("ended"), "stop": item.get("stop") or ""}


def _nested(tasks, parent_of):
    """The tasks in the page's order, each stage right under its umbrella (when the umbrella is open too). `parent_of` is
    `stages.parents`: the one rule for who belongs to whom."""
    kids = {}
    for t in tasks:
        t["parent"] = parent_of.get(t["id"], t["parent"])
        if t["id"] in parent_of:
            kids.setdefault(parent_of[t["id"]], []).append(t)
    roots = [t for t in tasks if t["id"] not in parent_of]
    for root in roots:
        root["stages"] = len(kids.get(root["id"], []))
    group_rank = lambda root: min([_rank(root)] + [_rank(k) for k in kids.get(root["id"], [])])      # noqa: E731
    out = []
    for root in sorted(roots, key=lambda r: (group_rank(r), r["id"])):
        out.append(root)
        for kid in sorted(kids.get(root["id"], []), key=lambda k: (_rank(k), k["id"])):
            kid["depth"] = 1
            out.append(kid)
    return out


def _closed(entry, now):
    """The project's closed tasks the `done/` folder still names (newest first), each with how it closed and a short
    summary, and the numbers that say how many there are: the ones in the list, in the last week, and in all."""
    rows = []
    for item in (entry or {}).get("done_recent") or []:
        rows.append({"id": item.get("id") or "", "at": item.get("closed_at") or "", "how": item.get("how") or "",
                     "sha": str(item.get("merged_sha") or "")[:10], "summary": _scrub.plain(item.get("summary"), SUMMARY_LIMIT)})
    cutoff = _clock.owner_day(now - WEEK)
    return {"rows": rows, "week": sum(1 for r in rows if r["at"] >= cutoff), "total": max(int((entry or {}).get("done") or 0), len(rows))}


def _last_merge(closed):
    """The newest closed task that really merged: `{id, at, sha}`, or None."""
    return next(({k: r[k] for k in ("id", "at", "sha")} for r in closed["rows"] if r["how"] == "merged"), None)


def _oldest(cards):
    """The task that has waited longest for the owner: `{task, room, kind, minutes}`, or None."""
    if not cards:
        return None
    oldest = max(cards, key=lambda c: (c["waiting_min"], c["id"]))
    return {"task": oldest["task"], "room": oldest["room"], "kind": oldest["kind"], "minutes": oldest["waiting_min"]}


def projects_answer(tasks, asks=None, rooms=None, automerge=(), now=None, deciding=None, holds=None, limits=None):
    """`{projects, count, gaveup, open, order, tasks}`. `holds` is the host's list of holds (`/api/dash/task-holds`): the ones on a whole project
    (task `*`) become that project's `held` (`{who, why, until, pause_rooms, text}`, else None) - the page says the rig opens no room there; the
    ones on one task become that task's `held` (`{who, why, since, until, text}`, else None). `indefinite: True` is added only for the owner's "until I
    resume": its `until` is not an end.

    `tasks` is `/api/dash/tasks` (`{project: {open: [row...], done, done_recent}}`), `asks`, `rooms` and `automerge` are
    what `inbox.inbox_answer` takes. `count`, `gaveup` and `open` are that answer's own (`inbox.counts`), `tasks` the number
    of open tasks, `order` the states in the order a page lists them. `projects` are in the order the owner needs them: the
    ones with something for him first (the most first), then the ones that work, then the rest by name."""
    now = time.time() if now is None else now
    answer = _inbox.inbox_answer(tasks, asks, rooms, automerge, now, deciding, limits=limits)
    stopped = {h.get("project"): _held(h, ("who", "why", "until", "pause_rooms", "text")) for h in holds or () if h.get("task") == "*"}
    taken = {(h.get("project"), h.get("task")): _held(h, ("who", "why", "since", "until", "text")) for h in holds or () if h.get("task") != "*"}
    cards, rig = {}, {}
    for card in answer["cards"]:
        cards.setdefault(card["project"], []).append(card)
    for line in answer["rig"] + answer["stopped"]:             # the tasks the rig opens no room on are the project's open tasks too, as `paused`
        rig.setdefault(line["project"], []).append(line)
    opened = {project: (entry or {}).get("open") or [] for project, entry in (tasks or {}).items()}
    rows = {project: {r.get("id"): r for r in its} for project, its in opened.items()}
    out = []
    for project in sorted(set(tasks or {}) | set(cards) | set(rig)):
        mine, its = cards.get(project, []), rig.get(project, [])
        open_tasks = [_task(c, rows.get(project, {}).get(c["task"]), True) for c in mine] + [
            _task(r, rows.get(project, {}).get(r["task"]), False) for r in its]
        for open_task in open_tasks:
            open_task["held"] = taken.get((project, open_task["id"]))        # a person or an agent took this task by hand: {who, why, since, until, text}
        closed = _closed((tasks or {}).get(project), now)
        counts = _inbox.counts(mine, its)
        out.append({"project": project, "count": counts["count"], "gaveup": counts["gaveup"], "open": counts["open"],
                    "total": len(open_tasks), "automerge": project in set(automerge or ()), "held": stopped.get(project),
                    "running": sorted(t["id"] for t in open_tasks if t["state"] == "working"),
                    "last_merge": _last_merge(closed), "oldest": _oldest(mine), "tasks": _nested(open_tasks, _stages.parents(opened.get(project, []))), "closed": closed})
    out.sort(key=lambda p: (-(p["count"] + p["gaveup"]), -len(p["running"]), p["project"]))
    return {"projects": out, "count": answer["count"], "gaveup": answer["gaveup"], "open": answer["open"], "order": list(ORDER),
            "tasks": sum(p["total"] for p in out)}
