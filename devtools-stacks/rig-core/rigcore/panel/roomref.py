"""`rigcore.panel.roomref` - which task a room's link means (`/task?cid=`), as the one rule every page's link relies on.

A link carries a room id or its first characters. It resolves to the room's own task and project (the goal record names
them, else the canvas's row). A reviewer's room has neither: it resolves to the task it reviews, through its `review_of`,
and says which reviewer it came from, so the page can open the Review section on that task and mark where the owner came
from. What cannot be resolved is a code, never a sentence (the page words it in both languages): `bad_ref` (not a room id),
`unknown` (no such room), `ambiguous` (the characters fit several rooms), `no_task` (a room that belongs to no task).

Pure rules, no I/O: the host hands over the known room ids, the canvas's room rows and a reader of goal records.
"""
import re

REF = re.compile(r"[0-9a-fA-F-]{4,40}$")


def _match(asked, cids):
    """`(full id, "")` for the one room `asked` names (exactly, or as the only room that starts so), else `("", code)`."""
    asked = str(asked or "").lower()
    if not REF.match(asked):
        return "", "bad_ref"
    if asked in cids:
        return asked, ""
    hits = sorted({c for c in cids if c.startswith(asked)})
    return (hits[0], "") if len(hits) == 1 else ("", "ambiguous" if hits else "unknown")


def _own(cid, rows, goal_of):
    """`(project, task)` the room says it works on: its goal record, else its canvas row; ("", "") for a reviewer's."""
    goal = goal_of(cid) or {}
    projects = goal.get("projects") or []
    project = projects[0] if isinstance(projects, list) and projects else str(projects).strip("[]' ").split(",")[0]
    if goal.get("task") and project:
        return project, goal["task"]
    row = rows.get(cid) or {}
    return (row.get("project") or "", row.get("task") or "") if row.get("project") and not row.get("review_of") else ("", "")


def resolve(asked, cids, rooms, goal_of):
    """`{project, task, cid, reviewer, code}`: `cid` is the room whose task the page opens, `reviewer` the reviewer's room the
    link named (or ""), `code` why it cannot be resolved (or ""). `cids` are every room id known (the canvas's and the goal
    records'), `rooms` the canvas rows (`cid`, `review_of`, `project`, `task`), `goal_of(cid)` the goal record."""
    known = {str(c).lower() for c in cids} | {str(r.get("cid") or "").lower() for r in rooms or []}
    known.discard("")
    full, code = _match(asked, known)
    out = {"project": "", "task": "", "cid": full, "reviewer": "", "code": code}
    if code:
        return out
    rows = {str(r.get("cid") or "").lower(): r for r in rooms or []}
    parent = str((goal_of(full) or {}).get("review_of") or (rows.get(full) or {}).get("review_of") or "")
    if parent:
        target, _bad = _match(parent, known)
        if not target:
            return dict(out, code="no_task", reviewer=full)
        out.update(reviewer=full, cid=target)
        full = target
    out["project"], out["task"] = _own(full, rows, goal_of)
    if not out["task"]:
        out["code"] = "no_task"
    return out
