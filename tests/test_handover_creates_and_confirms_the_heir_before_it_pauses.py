"""A handover continues the task's own branch, never mints a fresh one, and never leaves a room the
canvas does not know (2026-09-29 13:21 UTC: room 8d7a5ef7, vicus-prod-47-no-checkout, 2228 events, handed
over to a11062a2 on a NEW branch `task/vicus-prod-47-no-checkout-a11062a2` instead of
`task/vicus-vicus-prod-47-no-checkout-decbf9ea`; the canvas never knew a11062a2 - "канва не знає цю
розмову" three passes running - and vicus stayed held by two paused rooms for ~6 h.)

Root cause, read from the code: `maybe_auto_handover` stopped and paused the predecessor FIRST, then
created the heir, then trusted whatever `start_conversation` returned. `start_conversation` names the
heir's tree branch `task/<slug>-<cid8>` itself (a fresh task branch) before the switch back onto the
task's own branch is even attempted, and nothing asked the canvas whether the new conversation actually
exists. A heir the canvas does not know, or one that could not stand on the branch, left the predecessor
paused and a fresh-branch record behind.

Rules pinned here: the heir is created WITHOUT a task branch of its own (`keep_native_branch=True`) and
confirmed by the canvas API before the predecessor is paused; a creation or confirmation failure leaves the
predecessor live, with one warn notice, and does not retry every pass; the branch is found even when the
goal record lost it.
"""
import io
import json

import conftest
from test_ceiling_handover_keeps_one_branch import (
    _base_row, _env, _git, _p, _real_bash, _scratch, _wire_common)


def _notice_outcomes(module):
    try:
        lines = io.open(module.GATE_NOTICES, encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return []
    return [json.loads(line).get("telegram") for line in lines if line.strip()]


def _paused(router, cid):
    return [k for (k, _a, _kw) in router.calls
            if k in ("oh_post:/conversations/%s/pause" % cid, "oh_post:/conversations/%s/goal/stop" % cid)]


def _stub_start(module, heir_id, started):
    def fake(text, title=None, projects=None, tools_profile=None, tier=None, force=False,
             needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
             inherit_from=None, **kw):
        started.append(dict(kw, force=force, inherit_from=inherit_from))
        return {"id": heir_id}
    module.start_conversation = fake


def _no_network(monkeypatch, module):
    monkeypatch.setattr(module.requests, "delete", lambda *a, **kw: None)


def test_a_heir_the_canvas_does_not_know_leaves_the_predecessor_live(tmp_path, monkeypatch):
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-a", "heir-a"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    _no_network(monkeypatch, module)

    def canvas_404(**kw):
        raise RuntimeError("GET /conversations/%s -> 404 Not Found" % heir_id)
    router.routes["oh_get:/conversations/%s" % heir_id] = canvas_404
    started = []
    _stub_start(module, heir_id, started)
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))

    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert len(started) == 1
    assert _paused(router, cid) == [], "the predecessor was paused before the heir was confirmed"
    assert not module.recall_goal(cid).get("handed_over")
    # the predecessor's worktree and branch stand exactly as they did
    assert _p(scratch["predecessor_path"]) in _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert _notice_outcomes(module).count("handover_heir_missing") == 1

    # and the next pass does not create another room straight away
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert len(started) == 1
    assert _notice_outcomes(module).count("handover_heir_missing") == 1


def test_a_failed_creation_leaves_the_predecessor_live_with_one_warning(tmp_path, monkeypatch):
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-b", "heir-b"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    _no_network(monkeypatch, module)

    def boom(*a, **kw):
        raise RuntimeError("POST /conversations -> 500")
    module.start_conversation = boom
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))

    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert _paused(router, cid) == []
    assert not module.recall_goal(cid).get("handed_over")
    assert _notice_outcomes(module).count("handover_create_failed") == 1


def test_the_heir_is_created_without_a_task_branch_of_its_own(tmp_path, monkeypatch):
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-c", "heir-c"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    _no_network(monkeypatch, module)
    started = []
    _stub_start(module, heir_id, started)
    module.resume_or_push = lambda cid, restore=False: True
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))

    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == heir_id
    assert started[0].get("keep_native_branch") is True
    assert not started[0].get("force") and started[0].get("inherit_from") == cid, "the heir goes through the gate, which counts it as its predecessor's replacement"
    assert _git(scratch["heir_native_path"], "branch", "--show-current").strip() == scratch["branch"]


def test_the_branch_is_found_when_the_goal_record_lost_it(tmp_path, monkeypatch):
    """The predecessor's record has no `branch` (as after a crash-truncated write) - its own tree still
    stands on the task branch, and the heir must continue that one."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-d", "heir-d"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    _no_network(monkeypatch, module)
    started = []
    _stub_start(module, heir_id, started)
    module.resume_or_push = lambda cid, restore=False: True
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")
    row = _base_row(scratch)
    row.pop("branch")
    module.save_goal(cid, row)

    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == heir_id
    assert started[0].get("keep_native_branch") is True
    assert _git(scratch["heir_native_path"], "branch", "--show-current").strip() == scratch["branch"]
    task_branches = [b.strip().lstrip("*+ ") for b in
                     _git(scratch["project_root"], "branch", "--list", "task/*").splitlines() if b.strip()]
    assert task_branches == [scratch["branch"]]
    assert module.recall_goal(heir_id)["branch"] == scratch["branch"]


def test_a_locked_predecessor_stops_the_handover_and_removes_the_heir(tmp_path, monkeypatch):
    """The release fails (locked worktree): the heir, which now exists by then, is removed, the
    predecessor is resumed, and one notice is raised."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-e", "heir-e"
    _git(scratch["project_root"], "worktree", "lock", str(scratch["predecessor_path"]),
         "--reason", "still running")
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    deleted = []
    monkeypatch.setattr(module.requests, "delete", lambda url, **kw: deleted.append(url))
    started = []
    _stub_start(module, heir_id, started)
    resumed = []
    module.resume_or_push = lambda c, restore=False: resumed.append(c) or True
    module.second_ceiling_reached = lambda cid, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))

    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert len(started) == 1
    assert any(heir_id in u for u in deleted), "the heir was left behind"
    assert cid in resumed, "the predecessor was not resumed"
    assert not module.recall_goal(cid).get("handed_over")
    assert _notice_outcomes(module).count("handover_release_failed") == 1
