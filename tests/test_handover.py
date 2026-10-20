"""Handover inherits the project tag, the task and inherit_of (bridge.py `maybe_auto_handover`).

rig-bridge-2026-09-27 (measured on 61d5eee1, heir of ea78bf37/pie-js-18): a hand-over used to leave
its successor with none of `project`/`task` and no lineage tag at all - `rig-autodispatch`'s project
lock and `review-server`'s `own_checkout()` both read the *singular* `project` tag that only a
panel-dispatched task carries, so the hand-over child was invisible to the very lock its parent held.
The fix reads the parent's own live conversation tags first, falling back to the room's own `projects`
list / title, and always sets `inherit_of` to the parent's cid.

This drives the real `maybe_auto_handover` end to end (a red run past the event threshold, past every
guard that would otherwise return None early) with every network/git call it makes stubbed at the
module boundary, and inspects the heir's own saved goal record afterwards.
"""


def _wire_handover_happy_path(bridge_module, router, *, cid, parent_tags, branch, heir_id="heir-x"):
    router.routes["oh_get:/conversations/%s/events/count" % cid] = {"count": 5000}
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": parent_tags}
    router.routes["oh_get:/conversations/%s" % heir_id] = {"id": heir_id}   # the canvas confirms the heir

    # Every /bash/execute_bash_command this path can reach is either individually try/except-wrapped
    # in maybe_auto_handover, or (the "dirty tree" count) needs a concrete "0" so the function does
    # not wait for more commits before handing over - except `switch_to_branch`'s own command, whose
    # last line is `git -C <where> rev-parse --abbrev-ref HEAD`: since rig-bridge-2026-09-27-a-
    # ceiling-handover-cuts-a-fresh-branch, a mismatch there is no longer a warning - it aborts the
    # whole handover - so this stub must answer as a real switch onto `branch` would, not "0" for
    # everything.
    def _bash_stub(body):
        if "rev-parse --abbrev-ref HEAD" in str(body.get("command") or "") or "branch --show-current" in str(body.get("command") or ""):
            return {"stdout": branch}
        return {"stdout": "0"}
    router.routes["oh_post:/bash/execute_bash_command"] = _bash_stub
    bridge_module.waits_for_person = lambda cid, row=None: False
    bridge_module.open_plan_items = lambda projects, names: 0
    bridge_module.task_home = lambda cid, row=None: "/tmp/heir-home" if str(cid).startswith("heir") else ""
    bridge_module.save_trajectory = lambda cid, path=None: None
    bridge_module.git_commit_task = lambda projects, title, cid=None, extra=None: None
    bridge_module.release_claims = lambda cid: []


def test_handover_inherits_project_task_and_inherit_of_from_parent_tags(bridge):
    cid = "parent-room-1"
    heir_id = "heir-room-1"
    router = bridge.router
    row = {"objective": "fix the bug", "projects": ["kontrl"], "branch": "task/fix-the-thing-abcd1234",
           "test_green": False, "test_line": "3 failed"}
    _wire_handover_happy_path(bridge.module, router, cid=cid,
                              parent_tags={"project": "kontrl", "task": "fix-the-thing"}, heir_id=heir_id,
                              branch=row["branch"])
    bridge.module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": heir_id})

    bridge.module.save_goal(cid, row)

    heir = bridge.module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="finished")

    assert heir == heir_id
    heir_row = bridge.module.recall_goal(heir_id)
    assert heir_row["inherit_of"] == cid
    assert heir_row["project"] == "kontrl"
    assert heir_row["task"] == "fix-the-thing"

    parent_row = bridge.module.recall_goal(cid)
    assert parent_row["handed_over"] == heir_id


def test_handover_falls_back_to_the_rooms_own_projects_when_parent_has_no_tags(bridge):
    """A Telegram-only room (never panel-dispatched) carries no `project`/`task` tag at all - the
    heir must still get *something* usable rather than nothing, per the fix's own fallback order."""
    cid = "parent-room-2"
    heir_id = "heir-room-2"
    router = bridge.router
    row = {"objective": "fix the other bug", "projects": ["vicus"], "branch": "task/y",
           "title": "the title task name", "test_green": False, "test_line": "red"}
    _wire_handover_happy_path(bridge.module, router, cid=cid, parent_tags={}, branch=row["branch"], heir_id=heir_id)
    bridge.module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": heir_id})

    bridge.module.save_goal(cid, row)

    heir = bridge.module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="finished")
    assert heir == heir_id
    heir_row = bridge.module.recall_goal(heir_id)
    assert heir_row["inherit_of"] == cid
    assert heir_row["project"] == "vicus"           # fallback: the room's own first project
    assert heir_row["task"] == "the title task name"  # fallback: the parent's own title


def test_handover_skips_a_room_that_already_handed_over(bridge):
    cid = "parent-room-3"
    bridge.module.save_goal(cid, {"objective": "x", "handed_over": "someone-else", "projects": ["kontrl"]})
    assert bridge.module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="finished") is None


def test_handover_skips_a_merged_room(bridge):
    cid = "parent-room-4"
    bridge.module.save_goal(cid, {"objective": "x", "merged": True, "projects": ["kontrl"]})
    assert bridge.module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="finished") is None
