"""2026-10-21, the owner: split stages are on the tasks page and nowhere else, and nothing happens to them. Measured on CT 109 (2026-10-20,
components/pie-js, pie-js-32):

- Now judged a task's room from the canvas's room row (no `carried_ok`, no auto-merge), the inbox from the task's record room: Now said the
  carried stage 0 (227e5ba4) "needs you: merge refused" while "Needs me" had no card for it, and the green s3 (510c45ff) was the owner's
  merge on Now and the rig's in the inbox. Now now uses the inbox's answer per task (`inbox.task_answers`).
- s3 was scheduled by auto-merge at 22:01 for 22:31 and merged at 22:34 (1dc9aa0): the panel said "the rig merges it itself" and never
  when. A scheduled merge is a line of Now's plan.
- Now's queue said why a task is held and never which task: the held tasks are named.
Tier 1, no network."""
import json
import os
import time

import conftest
from rigcore.panel import now as pn

NOW = time.time()


def _room(cid, task, status="finished", **fields):
    return dict({"cid": cid, "task": task, "project": "components/pie-js", "status": status, "kind": "task",
                 "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 600))}, **fields)


def _now(tmp_path, rooms, tasks, **sources):
    mirror, state = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    base = {"rooms": lambda: {"rows": rooms}, "tasks": lambda: tasks, "health": lambda: {"gateway": {"ok": True}}}
    base.update(sources)
    return pn.now_answer(base, str(mirror), str(state), NOW)


def _page():
    return conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "now.html"))


def test_now_judges_a_tasks_room_by_the_inboxs_answer_a_carried_stage_0_and_an_auto_merge_branch(tmp_path):
    s0_cid, s3_cid = "227e5ba4" + "-0" * 14, "510c45ff" + "-1" * 14
    tasks = {"components/pie-js": {"open": [
        {"id": "s0", "boxes": 0, "todo": 0, "carried_by": ["s4"], "cause": {"gate": "merge_refused_other", "why": "stage 0 is carried"},
         "room": {"room_id": s0_cid, "cid": s0_cid[:8], "status": "finished", "merge_ok": False, "carried_ok": True}},
        {"id": "s3", "boxes": 0, "todo": 0, "cause": {"gate": "ok"},
         "room": {"room_id": s3_cid, "cid": s3_cid[:8], "status": "finished", "merge_ok": True}},
        {"id": "s4", "boxes": 0, "todo": 0, "depends_on": "s3, s0", "carried_from": "s0", "carried_deps": ["s0"], "room": {}}]}}
    rooms = [_room(s0_cid, "s0"), _room(s3_cid, "s3")]                 # the canvas's rows: no carried_ok, no merge_ok
    out = _now(tmp_path, rooms, tasks, automerge=lambda: ["components/pie-js"])
    by = {r["task"]: r for r in out["rooms"]}
    inbox = pn._inbox.inbox_answer(tasks, rooms=rooms, automerge=["components/pie-js"], now=NOW)
    said = {r["task"]: r for r in inbox["rig"]}
    assert inbox["cards"] == [] and out["inbox"] == 0, "nothing of these is the owner's"
    assert (by["s0"]["state"], by["s0"]["next_actor"], by["s0"]["reason"]["code"]) == ("waiting", "rig", "carried_by") == \
        (said["s0"]["state"], said["s0"]["next_actor"], said["s0"]["reason"]["code"]), "it read 'needs you: merge refused'"
    assert (by["s3"]["state"], by["s3"]["next_actor"]) == ("mergeable", "rig") == (said["s3"]["state"], said["s3"]["next_actor"])


def test_a_scheduled_automatic_merge_is_a_line_of_the_plan_and_a_stopped_or_merged_one_is_not(tmp_path):
    goals = [{"task": "s3", "projects": ["components/pie-js"], "automerge_at": NOW + 1800},
             {"task": "gone", "projects": ["components/pie-js"], "automerge_at": NOW + 60, "merged": True},
             {"task": "stopped", "projects": ["kontrl"], "automerge_at": NOW + 60, "automerge_stopped": True},
             {"task": "never", "projects": ["kontrl"]}, "not a record"]
    out = _now(tmp_path, [], {}, goals=lambda: goals)
    assert out["plan"]["ahead"] == [{"at": NOW + 1800, "code": "automerge", "vars": {"task": "s3", "project": "components/pie-js"}}]
    assert _page().count("p_automerge:") == 2, "worded in both languages"


def test_the_queue_names_the_held_tasks_it_holds(tmp_path):
    _now(tmp_path, [], {})
    (tmp_path / "state" / "last.json").write_text(json.dumps({"at": NOW - 30, "decision": "idle", "code": "nothing", "pool": {"open": 3},
        "held": [{"project": "components/pie-js", "code": "depends", "why": "it waits for s3, which is still open", "count": 1, "tasks": ["s4"]}]}))
    out = _now(tmp_path, [], {})
    assert out["queue"]["held"][0]["tasks"] == ["s4"]
    assert "heldTasks(g)" in _page() and "g.tasks.map(" in _page(), "the page draws the task names the answer carries"
