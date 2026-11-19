"""`rigcore.panel.taskdetail` - one task file opened by a click (`GET /api/dash/task`): its text, facts, rooms, gate and relations.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1)."""

import os
import time

import rigcore.common.filestore as _fs
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.rooms as _rooms
import rigcore.panel.taskrelations as _taskrelations
import rigcore.panel.taskrows as _taskrows
import rigcore.panel.taskwrite as _taskwrite
from rigcore import _legacy_panel


def task_detail(project, task):
    """What a task is about, read from its file: front matter, headings, boxes, and the opening paragraphs."""
    # rig-panel-52, extended by the 2026-09-27 follow-up: a project can be one level deep
    # (`components/<x>`, `libs/<x>` - the same shape dash_tasks()'s own candidates() enumerates).
    # `os.path.basename()` alone stripped that prefix and 404'd on every nested project's own task -
    # measured wiring the task modal back in on `components/JQueryFormStyler-Modern`. This still
    # refuses anything that could read outside PROJECTS_ROOT: no leading slash, no `..`, no empty
    # segment, at most one `/`.
    project = str(project or "").strip("/")
    task = os.path.basename(str(task or ""))
    parts = project.split("/") if project else []
    valid_project = bool(parts) and len(parts) <= 2 and all(p not in ("", ".", "..") for p in parts)
    if not valid_project or not task or task in (".", ".."):
        return {"error": "no such task file"}, 404
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
    path = os.path.join(root, task + ".md")
    closed = False
    if not os.path.isfile(path):
        path = os.path.join(root, "done", task + ".md")
        closed = os.path.isfile(path)
        if not closed:
            return {"error": "no such task file"}, 404
    raw = _fs.read_text(path, 120000, None)
    if raw is None:
        return {"error": "the task file cannot be read"}, 500

    out = {"id": task, "project": project, "closed": closed, "todo": [], "headings": [],
           "evidence": [], "severity": "", "acceptance": "", "title": "", "body": "",
           "reported": {}, "room": _taskwrite.room_gate_of({}),
           "age_days": round((time.time() - os.path.getmtime(path)) / 86400.0, 1)}

    # What the room said about this task, if one did. Read out of the sweep the table has already
    # cached, so opening a card costs no extra call - and left empty when no room ever reported, which
    # is itself the distinction this task was written to make visible.
    for row in ((_dash_tables.dash_tasks().get(project) or {}).get("open") or []):
        if row.get("id") != task:
            continue
        room = row.get("room") or {}
        # rig-panel-49: the gate travels with the claim. Without these the modal could show what
        # a room said and offer nobody a way to act on it, while the row for the same task - reading
        # the same sweep, one endpoint over - carried a working review button. `status` (rig-panel-82)
        # is one of them: it is what tells the modal the room has stopped working, and without it the
        # button stayed hidden here for exactly the reason this comment says it should not.
        # rig-panel-2026-09-27-each-task-says-who-acts-next: `room_gate_of()` carries only the gate's
        # own five fields (GATE_EMPTY) - the modal is a "card" too, and `taskStatus()` needs the fix
        # loop's own bookkeeping the row beside it already has.
        out["room"] = dict(_taskwrite.room_gate_of(room), fail_code=room.get("fail_code") or "", fail_kind=room.get("fail_kind") or "",
                           auto_fix_rounds=int(room.get("auto_fix_rounds") or 0),
                           review_rounds=int(room.get("review_rounds") or 0),
                           review_cid=room.get("review_cid") or "",
                           review_verdict=room.get("review_verdict") or "")
        if room.get("outcome"):
            out["reported"] = {"state": room.get("outcome") or "", "note": room.get("outcome_note") or "",
                               "quote": room.get("outcome_quote") or "", "cid": room.get("cid") or ""}
        break

    head, body = _taskfile.split(raw)
    if head is not None:
        meta = _taskfile.parse_head(head)
        out["severity"] = _taskfile.severity(meta.get("severity")) or str(meta.get("severity") or "")
        out["acceptance"] = _taskfile.flat(meta).get("acceptance", "")
        # the shared taxonomy (`common.taxonomy`): shown when the file states a valid kind, `writes:` or `difficulty:` (a legacy `kind: decision` states none)
        if _taxonomy.clean_kind(meta.get("kind")) or _taxonomy.clean_writes(meta.get("writes")) is not None or _taxonomy.clean_difficulty(meta.get("difficulty")):
            kind, writes, difficulty = _taxonomy.task_values(meta)
            out["taxonomy"] = {"kind": kind, "writes": writes, "difficulty": difficulty}
        evidence = meta.get("evidence")
        out["evidence"] = [str(item) for item in evidence] if isinstance(evidence, list) else (
            [str(evidence)] if evidence else [])

    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            name = stripped.lstrip("#").strip()
            if not out["title"]:
                out["title"] = name
            else:
                out["headings"].append(name)
        elif stripped.startswith("- [ ]") or stripped.startswith("- [x]") or stripped.startswith("- [X]"):
            out["todo"].append({"done": not stripped.startswith("- [ ]"), "text": stripped[5:].strip()[:160]})
    # The first prose after the title: enough to know what this is, not the whole file.
    prose = [line for line in body.splitlines() if line.strip() and not line.strip().startswith("#")]
    out["body"] = "\n".join(prose[:12])[:1400]
    # rig-panel-2026-09-27-tasks-that-need-a-person: the whole file, already read into `raw` above -
    # "відкрити файл задачі" opens this client-side (a Blob URL), so no second endpoint has to serve
    # the raw markdown. `owner_hold`/`wants_verdict` are the same two facts `dash_tasks()`'s own row
    # and the review list's card carry, read the same way here so the modal - the one place a person
    # can act on either - shows the same reason and the same actions.
    out["raw"] = raw
    out["owner_hold"] = None if closed else _rooms.task_cause_fields(project, task, (_taskfile.parse(raw)[0] or {}).get("cleared_on"), {})[0]
    out["wants_verdict"] = bool(out["todo"]) and not any(not item["done"] for item in out["todo"])

    # rig-panel-2026-09-27 follow-up: the modal showed the task's own words but drew no relation to
    # any other task or room, the exact gap the review list's card closed for itself with
    # attach_task_relations() - read here the same way, through the same task_file_facts()/
    # infer_parent(), so the two never say something different about the same task.
    facts = _taskrelations.task_file_facts(path)
    stated_parent = facts.get("parent") or ""
    inferred_parent = "" if stated_parent else _taskrelations.infer_parent(project, task)
    out["parent_task"] = stated_parent or inferred_parent
    out["parent_inferred"] = bool(inferred_parent and not stated_parent)
    out["depends_on"] = facts.get("depends_on") or ""
    out["blocked_on"] = facts.get("blocked_on") or ""
    out["assumptions"] = facts.get("assumptions") or []

    # Subtasks: any other task file in this project whose own parent - stated or id-suffix-inferred -
    # is this one. Nothing upstream already carries this per task, so it is read directly here.
    subtasks = []
    for other_id in sorted(_taskrelations.project_task_ids(project)):
        if other_id == task:
            continue
        other_open = os.path.join(root, other_id + ".md")
        other_path = other_open if os.path.isfile(other_open) else os.path.join(root, "done", other_id + ".md")
        other_facts = _taskrelations.task_file_facts(other_path)
        other_parent = other_facts.get("parent") or _taskrelations.infer_parent(project, other_id)
        if other_parent == task:
            subtasks.append(other_id)
    out["subtasks"] = subtasks

    # Sibling rooms: every room that resolved to this task file, across every branch it was ever tried
    # on - not only the single "taken" room dash_tasks() tracks. An abandon-and-redispatch otherwise
    # reads as two unrelated rooms (measured: pie-js-15's 902c23b8 and 0c6429f5, rig-panel-2026-09-27).
    rooms = []
    try:
        for card in _taskrows.tasks_cached():
            if (card.get("projects") or [""])[0] != project:
                continue
            for entry in [card] + (card.get("children") or []):
                if entry.get("task") == task:
                    rooms.append({"cid": entry.get("cid"), "title": entry.get("title") or "",
                                  "kind": entry.get("kind") or "", "state": entry.get("state") or "",
                                  "verdict": entry.get("verdict") or ""})
    except Exception:                                          # noqa: BLE001 - the rest of the modal still works
        pass
    out["rooms"] = rooms

    return out, 200


__all__ = ['task_detail']
