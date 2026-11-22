"""Review findings for 98e2b98a (an heir stands on its predecessor's branch or is not made): the tests of the three fixes, real git and real bash.

1. A room's own tree is not "another tree" when git lists it under another path spelling (`/workspace/.worktrees/...` against CANON_ROOT):
   `git.restore_tree_script` and `handover.other_holder` compare by identity.
2. A branch hold and a `BRANCH_HELD` wait have an exit: the hold lapses (`handover_hold.BRANCH_HOLD_SECONDS`), a free branch clears it, a holder whose
   directory is gone (or git marks prunable) is not a holder, and the third `BRANCH_HELD` delay in a row is said to the owner once.
3. After a failed hand-over the dropped heir's tree is released (verified) before the predecessor is put back.
"""
import shutil
import subprocess

import conftest
import pytest
from rigcore.common import handover_hold as hold
from test_an_heir_stands_on_the_branch_2026_11_22 import BRANCH, NOW, _drive, _handover, _second_room_holds_the_branch
from test_ceiling_handover_keeps_one_branch import _base_row, _env, _git, _p, _real_bash, _scratch, _wire_common


# ------------------------------------------------------------------ 1. identity, not spelling

@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@local"), ("config", "user.name", "t"), ("config", "commit.gpgsign", "false")):
        _git(root, *args)
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "branch", "task/x")
    return root


def _restore(repo, path):
    import rigcore.git as G
    got = subprocess.run(conftest.bash_argv(G.restore_tree_script(str(repo), str(path), "task/x")), capture_output=True, text=True, timeout=60)
    marks = [line for line in got.stdout.splitlines() if line.startswith("RIG_TREE:")]
    assert marks, got.stdout + got.stderr
    return marks[-1][len("RIG_TREE:"):]


def test_the_restore_does_not_refuse_the_rooms_own_registration_in_another_spelling(repo, tmp_path):
    """git lists the room's tree as `<canvas spelling>/.worktrees/<id>/proj`; the restore is asked for `<canon spelling>/.worktrees/<id>/proj`."""
    canvas = tmp_path / "canvas" / ".worktrees" / "room1" / "proj"
    canon = tmp_path / "canon" / ".worktrees" / "room1" / "proj"
    _git(repo, "worktree", "add", "-q", str(canvas), "task/x")
    shutil.rmtree(str(canvas))                                             # the directory is gone, the registration stays (the released path)
    said = _restore(repo, canon)
    assert said == "restored", said


def test_the_restore_still_refuses_another_rooms_tree_under_the_same_leaf(repo, tmp_path):
    other = tmp_path / "canvas" / ".worktrees" / "room2" / "proj"
    mine = tmp_path / "canon" / ".worktrees" / "room1" / "proj"
    _git(repo, "worktree", "add", "-q", str(other), "task/x")
    said = _restore(repo, mine)
    assert said.startswith("refused:") and "held by another tree" in said and str(other) in said, said


def test_the_restore_does_not_count_a_holder_whose_directory_is_gone(repo, tmp_path):
    ghost = tmp_path / "elsewhere" / "ghost" / "proj"
    mine = tmp_path / "trees" / "room1" / "proj"
    _git(repo, "worktree", "add", "-q", str(ghost), "task/x")
    shutil.rmtree(str(ghost))
    assert _restore(repo, mine) == "restored"


def _holder_setup(tmp_path, cid="predecessor-a03a0ba6"):
    """The predecessor's tree is registered in the canvas spelling (`<CANVAS_PROJECT_ROOT>/.worktrees/<cid>/<project>`); its record names the root."""
    scratch = _scratch(tmp_path)
    _git(scratch["project_root"], "worktree", "remove", "--force", str(scratch["predecessor_path"]))
    alias = scratch["canvas_root"] / ".worktrees" / cid / scratch["project"]
    _git(scratch["project_root"], "worktree", "add", str(alias), scratch["branch"])
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, "heir-x")
    row = dict(_base_row(scratch), worktree=_p(scratch["canvas_root"] / ".worktrees" / cid))
    module.save_goal(cid, row)
    return module, scratch, alias, cid, row


def test_other_holder_does_not_see_the_rooms_own_tree_registered_in_the_canvas_spelling(tmp_path):
    module, scratch, alias, cid, row = _holder_setup(tmp_path)
    assert _handover(module)["other_holder"](cid, row, [scratch["project"]], scratch["branch"]) == ("", "")


def test_other_holder_still_names_a_second_rooms_tree(tmp_path):
    module, scratch, alias, cid, row = _holder_setup(tmp_path)
    _git(scratch["project_root"], "worktree", "remove", "--force", str(alias))
    other = tmp_path / "second-room-root" / scratch["project"]
    _git(scratch["project_root"], "worktree", "add", str(other), scratch["branch"])
    assert _handover(module)["other_holder"](cid, row, [scratch["project"]], scratch["branch"]) == (scratch["project"], _p(other))


# ------------------------------------------------------------------ 2. the hold and the wait have an exit

def test_a_branch_hold_lapses_after_its_ttl():
    row = {"branch": BRANCH}
    rec = {"handover_hold": {"kind": "handover_release_failed", "branch": BRANCH, "why": "x", "since": NOW, "n": 2}}
    assert hold.ready(row, NOW + hold.BRANCH_HOLD_SECONDS - 1, shared=rec) == (False, "held")
    assert hold.ready(row, NOW + hold.BRANCH_HOLD_SECONDS + 1, shared=rec) == (True, "")
    own = {"branch": BRANCH, "handover_hold": rec["handover_hold"]}
    assert hold.ready(own, NOW + hold.BRANCH_HOLD_SECONDS - 1) == (False, "held")
    assert hold.ready(own, NOW + hold.BRANCH_HOLD_SECONDS + 1) == (True, "")


def test_a_lapsed_hold_is_set_again_by_the_next_failure_and_is_not_a_hold_for_ever(tmp_path):
    snaps = str(tmp_path)
    kind = "handover_release_failed"
    for at in (NOW, NOW + 700):
        hold.branch_update(snaps, BRANCH, lambda rec, at=at: hold.failed({}, kind, BRANCH, "x", at, shared=rec))
    assert hold.branch_record(snaps, BRANCH)["handover_hold"]["since"] == NOW + 700
    later = NOW + 700 + hold.BRANCH_HOLD_SECONDS + 10
    assert hold.ready({"branch": BRANCH}, later, shared=hold.branch_record(snaps, BRANCH)) == (True, "")
    got = []
    hold.branch_update(snaps, BRANCH, lambda rec: got.append(hold.failed({}, kind, BRANCH, "x", later, shared=rec)))
    assert got == [True] and hold.branch_record(snaps, BRANCH)["handover_hold"]["since"] == later, "a new trial that fails holds again, from now"


def test_the_branch_held_delays_in_a_row_are_counted():
    rec = {}
    for i in range(hold.BRANCH_HELD_NOTICE_AFTER):
        assert hold.held_streak(rec, BRANCH) == i
        hold.failed({}, hold.BRANCH_HELD, BRANCH, "held", NOW + i, shared=rec)
    assert hold.held_streak(rec, BRANCH) == hold.BRANCH_HELD_NOTICE_AFTER
    hold.failed({}, "handover_switch_failed", BRANCH, "x", NOW + 9, shared=rec)
    assert hold.held_streak(rec, BRANCH) == 0, "another kind of failure breaks the streak"


def test_a_dead_holder_is_not_a_holder_and_clears_the_branch(tmp_path, monkeypatch):
    scratch = _scratch(tmp_path)
    other = _second_room_holds_the_branch(tmp_path, scratch)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    cid = "predecessor-a03a0ba6"
    _wire_common(module, router, scratch, cid, "heir-x")
    module.save_goal(cid, _base_row(scratch))
    handover = _handover(module)
    monkeypatch.setattr(module.time, "time", lambda: NOW)
    row = module.recall_goal(cid)
    assert handover["_held_by_another_room"](cid, row, [scratch["project"]], scratch["branch"]) is True
    assert hold.branch_record(module.SNAP_DIR, scratch["branch"])["handover_fails"]
    shutil.rmtree(str(other))                                              # the holder's directory is gone: git still lists it, as prunable
    assert handover["other_holder"](cid, row, [scratch["project"]], scratch["branch"]) == ("", "")
    assert handover["_held_by_another_room"](cid, row, [scratch["project"]], scratch["branch"]) is False
    assert hold.branch_record(module.SNAP_DIR, scratch["branch"]) == {}, "a free branch has no wait and no hold left on it"


def test_a_free_branch_clears_a_lapsed_hold_and_its_leftovers(tmp_path):
    """Reached only once the hold has lapsed (`hold_ready` is ready): a LIVE hold about a holder is lifted by `hold_ready` itself (test_heir_followup_2026_11_22),
    any other live hold is TTL-only."""
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    cid = "predecessor-a03a0ba6"
    _wire_common(module, router, scratch, cid, "heir-x")
    module.save_goal(cid, _base_row(scratch))
    branch = scratch["branch"]
    hold.branch_update(module.SNAP_DIR, branch, lambda rec: rec.update(handover_hold={"kind": "handover_release_failed", "branch": branch, "why": "x", "since": NOW - hold.BRANCH_HOLD_SECONDS - 1, "n": 2}))
    assert _handover(module)["hold_ready"](module.recall_goal(cid), NOW, cid=cid) == (True, ""), "lapsed"
    assert _handover(module)["_held_by_another_room"](cid, module.recall_goal(cid), [scratch["project"]], branch) is False
    assert hold.branch_record(module.SNAP_DIR, branch) == {}


def test_a_branch_held_for_a_while_is_said_to_the_owner_once(tmp_path, monkeypatch):
    cid = "pred-held-a03a0ba6"
    module, scratch, other, started, results = _drive(tmp_path, monkeypatch, [cid], passes=0)
    glob = _handover(module)
    said = []
    notice = glob["_notify"].room_notice
    monkeypatch.setattr(glob["_notify"], "room_notice", lambda who, text, outcome, detail: said.append((who, outcome)) or notice(who, text, outcome, detail))
    clock = [NOW]
    monkeypatch.setattr(module.time, "time", lambda: clock[0])
    for _ in range(8):
        assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
        clock[0] += 3600
    assert started == []
    assert [o for who, o in said if o == hold.BRANCH_HELD] == [hold.BRANCH_HELD], said
    assert hold.held_streak(hold.branch_record(module.SNAP_DIR, scratch["branch"]), scratch["branch"]) >= hold.BRANCH_HELD_NOTICE_AFTER
    assert "handover_fails" not in module.recall_goal(cid), "the notice does not charge the predecessor"


# ------------------------------------------------------------------ 3. a dropped heir's tree is released before the predecessor comes back

def test_a_read_back_timeout_drops_the_heir_with_its_tree_and_puts_the_predecessor_back(tmp_path, monkeypatch):
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-a03a0ba6", "heir-1"
    # the predecessor stands where the rig puts a room's tree: <CANON_ROOT>/.worktrees/<id>/<leaf> (`git._tree_of` only restores such a tree)
    _git(scratch["project_root"], "worktree", "remove", "--force", str(scratch["predecessor_path"]))
    scratch["predecessor_root"] = scratch["projects_root"] / ".worktrees" / cid
    scratch["predecessor_path"] = scratch["predecessor_root"] / scratch["project"]
    _git(scratch["project_root"], "worktree", "add", str(scratch["predecessor_path"]), scratch["branch"])
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    heir_home = _p(scratch["heir_native_path"])

    def bash(body):
        if "branch --show-current" in body["command"] and heir_home in body["command"]:
            raise TimeoutError("read-back timed out")                      # the checkout landed, the read-back did not
        return _real_bash(body)

    router.routes["oh_post:/bash/execute_bash_command"] = bash
    deleted = []
    monkeypatch.setattr(module.requests, "delete", lambda url, **kw: deleted.append(url))
    module.start_conversation = lambda *a, **kw: {"id": heir_id}
    module.resume_or_push = lambda c, restore=False: True
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert any(heir_id in u for u in deleted), "the heir is deleted"
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert heir_home not in listing, "the dropped heir's tree is not left registered on the branch"
    assert _git(scratch["predecessor_path"], "branch", "--show-current").strip() == scratch["branch"], "the predecessor has its tree back"
