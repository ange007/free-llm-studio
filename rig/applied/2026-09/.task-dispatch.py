# -*- coding: utf-8 -*-
"""A task with work left in it and no room working on it gets a button that starts one.

Today a task moved from the file to a room through me: I read the file, wrote a brief, called the canvas API.
That is fine while I am here and it is nothing while I am not - which is the same gap `model-guard` closes on
the model side. So the panel gets the button, under exactly the condition that makes it meaningful:

* the file still has unchecked boxes (`- [ ]`), and
* no conversation on the server carries this task's tag, in any state, and
* the gateway is not on limit (starting a room while nothing answers spends its iterations on 429s).

The brief is built from the file rather than typed: read it in full, work in the order it sets out, write the
measured lines back into it as you go, do not commit. The tool notes are the same ones every dispatch has
carried since the rooms started losing steps to malformed calls.
"""
import io

SERVER = "/usr/local/bin/review-server"
text = io.open(SERVER, encoding="utf-8").read()

# ---------------------------------------------------------------- 1. the task rows carry the two facts
OLD = '''                match = TASK_HEAD.search(head)
                entry["open"].append({"id": name[:-3], "severity": match.group(1) if match else "?",
                                      "age": round(age, 1)})'''
NEW = '''                match = TASK_HEAD.search(head)
                # What is left to do, so the panel can offer to start work only where there is any. The
                # whole file is read for this (they run a few kilobytes); `head` above is only the front
                # matter and the boxes are spread through the body.
                try:
                    body = io.open(path, encoding="utf-8", errors="replace").read(60000)
                except OSError:
                    body = head
                entry["open"].append({"id": name[:-3], "severity": match.group(1) if match else "?",
                                      "age": round(age, 1),
                                      "todo": body.count("- [ ]"),
                                      "done_boxes": body.count("- [x]") + body.count("- [X]")})'''
if '"todo": body.count' not in text:
    assert OLD in text, "the task row is not where this patch expects it"
    text = text.replace(OLD, NEW, 1)
    print("  task rows carry the count of open boxes")

# ---------------------------------------------------------------- 2. and which room is on them
OLD = '''            done = os.path.join(root, "done")
            if os.path.isdir(done):
                entry["done"] = len([1 for name in os.listdir(done) if name.endswith(".md")])
        return found'''
NEW = '''            done = os.path.join(root, "done")
            if os.path.isdir(done):
                entry["done"] = len([1 for name in os.listdir(done) if name.endswith(".md")])

        # Which task each live conversation is on. A room in any state counts as "taken": a stuck room is
        # resumed, not duplicated, and two rooms in the same worktree fight over the same files.
        taken = {}
        try:
            for room in (canvas("/api/conversations/search?limit=40", timeout=45).get("items") or []):
                tag = (room.get("tags") or {}).get("task")
                if tag:
                    taken[tag] = {"cid": room["id"][:8], "status": room.get("execution_status") or ""}
        except Exception:                                          # noqa: BLE001 - the list is still useful
            taken = {}
        for entry in found.values():
            for task in entry["open"]:
                task["room"] = taken.get(task["id"]) or {}
        return found'''
if '"room": taken.get' not in text and 'task["room"] = taken.get' not in text:
    assert OLD in text, "the done-count block moved"
    text = text.replace(OLD, NEW, 1)
    print("  task rows say which room is already on them")

# ---------------------------------------------------------------- 3. the brief and the dispatch
BRIEF = '''
# The same notes every hand dispatch has carried: each line here was a step some room lost.
DISPATCH_NOTES = """
How things run here (measured, not advice):

* `install_deps(app)`, `run_npm_script(app, script)`, `run_tests(app, filter)`, `run_e2e(app, spec)` - all
  through the serverkit tools, all with an optional `timeout` in seconds (60..1800).
* `file_editor` needs `command` (`view|create|str_replace|insert|undo_edit`), an absolute `path`, and
  `file_text` on create or `old_str`+`new_str` on a change. There is no `text` field and no `read` tool.
* `terminal` needs `command`; `think` needs `thought`. A call missing a required field ends the step, and
  that is a whole step paid for and lost.
* The sandbox has no browsers: `npx playwright test` dies at `browserType.launch`. Use `run_e2e`.
* Open dev sites over http, never https.
* `[Errno 5] Input/output error` under `/workspace` is the NFS mount blipping: repeat the read once, and if
  it fails twice write that in the task file and stop.

Write every measured line into the task file **as you go**. A finding that is not in the file does not exist.
**Do not commit.**
"""

DISPATCH_BRIEF = """Take `%(task)s` in `%(project)s`. Read `%(project)s/docs/TASKS/%(task)s.md` in full first
- it carries the measurement that opened it and the acceptance it closes on, and the numbers in it are what
you are moving.

There are %(todo)d unchecked boxes in that file. Work them in the order the file sets out, and after each one
write the printed line - the command and its output - back into the file. If you find that the task's own
framing is wrong, say so with a new measurement instead of working around it.

Check `git status` in the project before you start and say in the task file what you found there: another room
may have left edits, and if so judge them on their merits rather than assuming they are good or bad.

Boundaries: no new dependency without its cost in the report; no refactor beyond what the task names; anything
else you notice becomes its own task file.
""" + DISPATCH_NOTES


def dispatch_task(task, project):
    """Start one room on one task file. Returns (payload, http status)."""
    held = lane_pause()
    if held:
        left = int((int(held["until"]) - time.time()) // 60)
        return {"ok": False, "error": "the gateway has no lane that answers - %d min to the reset" % left}, 409

    rows = (dash_tasks().get(project) or {}).get("open") or []
    row = ([item for item in rows if item["id"] == task] or [None])[0]
    if not row:
        return {"ok": False, "error": "no open task file %s in %s" % (task, project)}, 404
    if row.get("room"):
        return {"ok": False, "error": "room %s is already on it (%s)"
                                      % (row["room"].get("cid"), row["room"].get("status"))}, 409
    if not row.get("todo"):
        return {"ok": False, "error": "nothing is unchecked in that file - it wants a verdict, not a room"}, 409

    try:
        profile = (canvas("/api/agent-profiles", timeout=30).get("active_agent_profile_id") or "")
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": "no profile to start with: %s" % str(error)[:80]}, 502

    brief = DISPATCH_BRIEF % {"task": task, "project": project, "todo": row["todo"]}
    payload = {
        "workspace": {"kind": "LocalWorkspace", "working_dir": "/workspace/" + project},
        "initial_message": {"role": "user", "content": [{"type": "text", "text": brief}]},
        "agent_profile_id": profile,
        "max_iterations": 300,
        "stuck_detection": True,
        "autotitle": True,
        "tags": {"source": "panel-dispatch", "task": task, "project": project},
    }
    request = urllib.request.Request(CANVAS + "/api/conversations",
                                     data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            cid = str(json.load(response).get("id") or "")
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": str(error)[:140]}, 502
    _CACHE.pop("dash_tasks", None)
    _CACHE.pop("dash_rooms", None)
    return {"ok": True, "cid": cid, "url": CANVAS_UI % cid}, 200

'''
if "def dispatch_task(" not in text:
    anchor = "\ndef note_action("
    assert anchor in text, "the anchor for the dispatcher moved"
    text = text.replace(anchor, BRIEF + anchor, 1)
    print("  dispatch_task() added")

# ---------------------------------------------------------------- 4. the endpoint
OLD = '        if parts.path == "/api/dash/room":'
NEW = ('''        if parts.path == "/api/dash/task":
            if str(data.get("action") or "") != "dispatch":
                return self._json({"ok": False, "error": "only dispatch"}, 400)
            task = str(data.get("task") or "")
            project = str(data.get("project") or "")
            if not task or not project:
                return self._json({"ok": False, "error": "which task, in which project?"}, 400)
            body, status = dispatch_task(task, project)
            note_action("dispatch", "%s/%s" % (project, task), body)
            return self._json(body, status)

''' + OLD)
if '"/api/dash/task"' not in text:
    assert OLD in text, "the room endpoint moved"
    text = text.replace(OLD, NEW, 1)
    print("  POST /api/dash/task added")

import ast                                                          # noqa: E402 - after the edit on purpose
ast.parse(text)
io.open(SERVER + ".bak-dispatch", "w", encoding="utf-8").write(
    io.open(SERVER, encoding="utf-8").read())
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
