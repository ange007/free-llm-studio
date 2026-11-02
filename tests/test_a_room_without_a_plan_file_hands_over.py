"""A room whose objective names no PLAN*.md is handed over at the context ceiling (2026-10-03).

`open_plan_items` answers None for "no plan file named". `maybe_auto_handover` read that None as "every item closed"
(`not left`), so a plan-less room with an unmeasured or green run was never handed over however large its history -
context-exhausted is the top failure class (21 of 71 failed rooms since 09-16). None is unknown; only a counted 0 is
closed. A plan-less room past the ceiling hands over when it has work to carry (dirty tree or a non-empty branch);
with an empty branch and a clean tree there is nothing to hand over.
"""
import conftest  # noqa: F401



import test_handover as th


def _setup(bridge, monkeypatch, *, cid, dirty, branch_empty, heir_id="heir-pl"):
    branch = "task/planless-abcd1234"
    th._wire_handover_happy_path(bridge.module, bridge.router, cid=cid, parent_tags={"project": "kontrl"},
                                 branch=branch, heir_id=heir_id)

    def _bash(body):
        command = str(body.get("command") or "")
        if "rev-parse --abbrev-ref HEAD" in command or "branch --show-current" in command:
            return {"stdout": branch}
        if "status --porcelain" in command:
            return {"stdout": str(dirty)}
        return {"stdout": "0"}
    bridge.router.routes["oh_post:/bash/execute_bash_command"] = _bash
    bridge.module.branch_is_empty = lambda cid, projects=None, branch=None, **k: branch_empty
    # the shared wiring stubs open_plan_items to 0 (a closed plan); a plan-less room is the real "None" answer
    bridge.module.open_plan_items = lambda projects, names: None if not names else 0
    bridge.module.start_conversation = (
        lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False,
               needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
               inherit_from=None, **kw: {"id": heir_id})
    # no PLAN file named anywhere in the objective, run unmeasured (test_green absent)
    bridge.module.save_goal(cid, {"objective": "make the export faster", "projects": ["kontrl"],
                                  "branch": branch, "title": "export"})


def test_a_planless_room_with_a_dirty_tree_is_handed_over(bridge, monkeypatch):
    _setup(bridge, monkeypatch, cid="planless-1", dirty=7, branch_empty=True)
    heir = bridge.module.maybe_auto_handover(key="", cid="planless-1", chat_id=None, thread=None,
                                             status="finished")
    assert heir == "heir-pl"


def test_a_planless_room_with_commits_on_a_clean_tree_is_handed_over(bridge, monkeypatch):
    _setup(bridge, monkeypatch, cid="planless-2", dirty=0, branch_empty=False)
    heir = bridge.module.maybe_auto_handover(key="", cid="planless-2", chat_id=None, thread=None,
                                             status="finished")
    assert heir == "heir-pl"


def test_a_planless_room_with_an_empty_branch_and_a_clean_tree_is_not_handed_over(bridge, monkeypatch):
    _setup(bridge, monkeypatch, cid="planless-3", dirty=0, branch_empty=True)
    heir = bridge.module.maybe_auto_handover(key="", cid="planless-3", chat_id=None, thread=None,
                                             status="finished")
    assert heir is None


def test_a_room_with_a_counted_closed_plan_is_still_not_handed_over(bridge, monkeypatch):
    _setup(bridge, monkeypatch, cid="planless-4", dirty=7, branch_empty=False)

    bridge.module.open_plan_items = lambda projects, names: 0
    heir = bridge.module.maybe_auto_handover(key="", cid="planless-4", chat_id=None, thread=None,
                                             status="finished")
    assert heir is None
