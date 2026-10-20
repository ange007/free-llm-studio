"""`rigcore.merge.leftovers` - merged rooms whose task file is still open on the base branch. Read-only, no model, no write.

A merge moves the task file into `docs/TASKS/done/`. When a merge could not name its task (an heir whose record had none: pie-js-40,
2026-10-18) the file stayed open and the dispatcher went on opening rooms for work that was already on the base. This lists what such a
merge left behind, so the operator can sweep it: for every room known merged (the merge flag, the git flag or a ledger line) it reads the
task along the lineage (`roomtask.of_room`) and asks the base branch whether that task file is still open (`common.taskdone`).

A listed task is a CANDIDATE: a task whose file was rewritten on purpose after the merge (its defects still on the base) is open
rightly. The line says which room merged it, with which commit and when, so the operator can tell which of the two it is.
"""
import rigcore.common.mergetruth as _truth
import rigcore.common.taskdone as _taskdone
from rigcore import records as _records
from rigcore import roomtask as _roomtask


def merged_rooms(goals, ledger):
    """`[(cid, row, ledger line or None)]`: the task rooms (no reviewer) known merged by the record's flags or by a ledger line."""
    lines = {str(line.get("cid") or "")[:8]: line for line in ledger or [] if line.get("cid")}
    out = []
    for cid, row in sorted(goals.items()):
        line = lines.get(str(cid)[:8])
        if row.get("review_of") or not (_truth.is_merged(row) or line):
            continue
        out.append((cid, row, line))
    return out


def leftovers(goals, ledger, root_of, run, base_cmd_of):
    """`(open, unnamed)`: `open` is `[{project, task, rooms, commit, at}]`, one per (project, task) whose file is still open on the base
    though a room merged it; `unnamed` is `[{cid, project, branch}]`, merged task rooms that name no task at all. `root_of(project)` is the
    project's checkout ("" when there is none here), `run(script)` runs a shell script and returns its stdout, `base_cmd_of(root)` is
    `git.base_branch_cmd`."""
    found, unnamed = {}, []
    for cid, row, line in merged_rooms(goals, ledger):
        task = _roomtask.of_room(cid, row)
        projects = _records.row_projects(row) or ([str(line.get("project"))] if line and line.get("project") else [])
        if not task:
            if _roomtask.is_task_room(row):
                unnamed.append({"cid": str(cid)[:8], "project": (projects or [""])[0], "branch": str(row.get("branch") or "")})
            continue
        for project in projects:
            item = found.setdefault((project, task), {"project": project, "task": task, "rooms": [], "commit": "", "at": 0})
            item["rooms"].append(str(cid)[:8])
            item["commit"] = item["commit"] or str(row.get("merged_commit") or "")
            item["at"] = max(item["at"], float((line or {}).get("at") or 0))
    out = []
    for (project, task), item in sorted(found.items()):
        root = root_of(project)
        if root and _taskdone.task_done_state(root, task, run, base_cmd_of(root))[0] == _taskdone.OPEN:
            out.append(item)
    return out, unnamed
