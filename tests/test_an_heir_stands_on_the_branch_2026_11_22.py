"""An heir cannot stand on a branch that a second room of the task holds (docs/TASKS/done rig-rooms-2026-11-22-an-heir-cannot-stand-on-a-branch-that-a-second-room-of-the-task-holds).

Measured 2026-11-21, task pie-js-87: six rooms on one branch. Two live rooms of the task stood on it at once; when either was cut, the
hand-over made an heir first, git refused it the checkout (`fatal: '<branch>' is already used by worktree at ...`), the heir was deleted, and
`handover_hold` - which counted per PREDECESSOR - let the second predecessor burn its own pair: four dead heirs for one refusal.

Where the second room came from: `git.restore_tree_script` re-added a released tree with `git worktree add -f -f`, which skips git's own
"already used by worktree" check. A room whose tree the dispatcher had released for the task's next room (the stale-paused rule: "A re-dispatch
of their task continues their branch") was resumed later, its tree came back on the SAME branch, and two rooms were live on it.

The fakes are those of `test_ceiling_handover_keeps_one_branch` (a real scratch repository, real bash, real worktrees).
"""
import json
import os
import subprocess

import conftest
import pytest
from rigcore.common import handover_hold as hold
from test_ceiling_handover_keeps_one_branch import _base_row, _env, _git, _p, _real_bash, _scratch, _wire_common

NOW = 1791120000.0


def _handover(module):
    """The `rigcore.handover` namespace behind the bridge's public names (its private helpers are not exported)."""
    return module.maybe_auto_handover.__globals__
BRANCH = "task/components-pie-js-pie-js-87-in-the-narrow-layo-a03a0ba6"


def _second_room_holds_the_branch(tmp_path, scratch):
    """The predecessor's tree is released (as the dispatcher does for a stale paused room) and the task's second room stands on the branch."""
    _git(scratch["project_root"], "worktree", "remove", "--force", str(scratch["predecessor_path"]))
    other = tmp_path / "second-room-root" / scratch["project"]
    _git(scratch["project_root"], "worktree", "add", str(other), scratch["branch"])
    return other


def _drive(tmp_path, monkeypatch, cids, passes=1, second_room=True):
    scratch = _scratch(tmp_path)
    other = _second_room_holds_the_branch(tmp_path, scratch) if second_room else None
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    started = []
    for cid in cids:
        _wire_common(module, router, scratch, cid, "heir-x")
        module.save_goal(cid, _base_row(scratch))
    module.start_conversation = lambda *a, **kw: started.append(1) or {"id": "heir-x"}
    module.resume_or_push = lambda c, restore=False: True
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    clock = [NOW]
    monkeypatch.setattr(module.time, "time", lambda: clock[0])
    results = []
    for _ in range(passes):
        for cid in cids:
            results.append(module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running"))
        clock[0] += 3600
    return module, scratch, other, started, results


# ------------------------------------------------------------------ 2. the heir and the branch

def test_an_heir_whose_branch_is_held_by_its_predecessor_gets_the_branch(tmp_path):
    """Only the predecessor's own tree holds it: it is released first (the predecessor is ending anyway), then the heir stands on the branch."""
    scratch = _scratch(tmp_path)
    cid = "predecessor-a03a0ba6"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, "heir-1")
    module.start_conversation = lambda *a, **kw: {"id": "heir-1"}
    module.resume_or_push = lambda c, restore=False: True
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == "heir-1"
    assert _git(scratch["heir_native_path"], "branch", "--show-current").strip() == scratch["branch"]
    assert "handover_hold" not in module.recall_goal(cid) and hold.branch_record(module.SNAP_DIR, scratch["branch"]) == {}


def test_a_branch_held_by_a_second_live_room_means_no_heir_and_one_line_naming_the_holder(tmp_path, monkeypatch, capsys):
    module, scratch, other, started, results = _drive(tmp_path, monkeypatch, ["predecessor-a03a0ba6"])
    assert results == [None] and started == [], "no heir is created"
    said = [line for line in capsys.readouterr().out.splitlines() if "is held by the tree of another room" in line]
    assert len(said) == 1 and scratch["branch"] in said[0] and _p(other) in said[0], said
    assert "the heir is not made" in said[0]
    # nothing was stopped or touched: the holder's tree and the branch stand as they were
    assert _p(other) in _git(scratch["project_root"], "worktree", "list", "--porcelain")
    # the failure is on the BRANCH: a delay, never a hold (nothing is burned, nothing to wait out for good)
    rec = hold.branch_record(module.SNAP_DIR, scratch["branch"])
    assert [f["kind"] for f in rec["handover_fails"]] == [hold.BRANCH_HELD] and "handover_hold" not in rec
    assert "handover_fails" not in module.recall_goal("predecessor-a03a0ba6"), "the predecessor's own record is not charged"


def test_two_predecessors_on_one_branch_create_no_heir_in_hours_of_passes(tmp_path, monkeypatch):
    """The 2026-11-21 shape: two rooms of one task, each cut. Before: 2 x 2 dead heirs. Now: 0 (the check comes before the heir exists)."""
    module, scratch, other, started, results = _drive(tmp_path, monkeypatch, ["pred-a03a0ba6", "pred-c14f7ea6"], passes=6)
    assert started == [] and set(results) == {None}


def test_the_branch_is_asked_again_after_the_retry_delay_not_every_pass(tmp_path, monkeypatch, capsys):
    module, scratch, other, started, results = _drive(tmp_path, monkeypatch, ["pred-a03a0ba6", "pred-c14f7ea6"], passes=1)
    first = capsys.readouterr().out.count("is held by the tree of another room")
    assert first == 1, "the second predecessor is held by the first one's record on the branch, it does not ask git again"
    row = module.recall_goal("pred-c14f7ea6")
    ready = _handover(module)["hold_ready"]
    assert ready(row, NOW + 60) == (False, "wait") and ready(row, NOW + hold.RETRY_SECONDS + 1) == (True, "")


# ------------------------------------------------------------------ 3. the hold counts per branch (per task)

def test_the_hold_counts_failures_of_every_predecessor_on_the_branch_together(tmp_path):
    snaps = str(tmp_path)
    first, second, third = {"branch": BRANCH}, {"branch": BRANCH}, {"branch": BRANCH}
    kind = "handover_switch_failed"
    got = []
    hold.branch_update(snaps, BRANCH, lambda rec: got.append(hold.failed(first, kind, BRANCH, "already used by worktree", NOW, shared=rec)))
    assert got == [False] and "handover_hold" not in first
    assert hold.ready(second, NOW + 1, shared=hold.branch_record(snaps, BRANCH)) == (False, "wait"), "the first one's failure is the second one's delay too"
    hold.branch_update(snaps, BRANCH, lambda rec: got.append(hold.failed(second, kind, BRANCH, "already used by worktree", NOW + 700, shared=rec)))
    assert got == [False, True], "the SECOND predecessor's first failure is the branch's second: held"
    assert second["handover_hold"]["branch"] == BRANCH
    assert hold.ready(third, NOW + 3600, shared=hold.branch_record(snaps, BRANCH)) == (False, "held"), "a third predecessor never opens an heir"
    assert hold.ready({"branch": "task/another"}, NOW + 3600, shared=hold.branch_record(snaps, BRANCH)) == (True, ""), "another branch is not held"
    hold.branch_update(snaps, BRANCH, lambda rec: hold.cleared(first, rec))                  # a handover succeeded on the branch
    assert hold.branch_record(snaps, BRANCH) == {}


def test_the_pure_rule_without_a_branch_record_is_what_it_was():
    row = {"branch": BRANCH}
    assert hold.ready(row, NOW) == (True, "")
    assert hold.failed(row, "handover_switch_failed", BRANCH, "x", NOW) is False
    assert hold.failed(row, "handover_switch_failed", BRANCH, "y", NOW + 3600) is True
    assert hold.ready(row, NOW + 7200) == (False, "held")


def test_the_branch_store_keeps_the_newest_branches_and_survives_garbage(tmp_path):
    snaps = str(tmp_path)
    for i in range(hold.BRANCHES_KEPT + 5):
        name = "task/b%d" % i
        hold.branch_update(snaps, name, lambda rec, n=name, i=i: hold.failed({}, "handover_switch_failed", n, "x", NOW + i, shared=rec))
    assert hold.branch_record(snaps, "task/b0") == {} and hold.branch_record(snaps, "task/b%d" % (hold.BRANCHES_KEPT + 4))
    with open(os.path.join(snaps, hold.BRANCH_FILE), "w", encoding="utf-8") as handle:
        handle.write("not json")
    assert hold.branch_record(snaps, BRANCH) == {}, "a store that cannot be read is no hold"
    assert hold.branch_update(snaps, "", lambda rec: 1) is None


def test_a_failed_handover_is_written_on_the_branch_and_holds_the_next_predecessor(tmp_path, monkeypatch):
    """Through the real `_handover_warn`: two predecessors, one branch, one refusal each - the second one's failure sets the hold on both."""
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    for cid in ("pred-a", "pred-b", "pred-c"):
        module.save_goal(cid, _base_row(scratch))
    handover = _handover(module)
    monkeypatch.setattr(module.time, "time", lambda: NOW)
    handover["_handover_warn"]("pred-a", "handover_switch_failed", "x", "already used by worktree", scratch["branch"])
    handover["_handover_warn"]("pred-b", "handover_switch_failed", "x", "already used by worktree", scratch["branch"])
    assert module.recall_goal("pred-b")["handover_hold"]["branch"] == scratch["branch"]
    assert handover["hold_ready"](module.recall_goal("pred-c"), NOW + 3600)[1] == "held"


# ------------------------------------------------------------------ 1. a released tree does not come back onto a held branch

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


def test_a_released_room_is_not_put_back_on_a_branch_the_next_room_holds(repo, tmp_path):
    """The stale-paused room's tree was released for the task's next room; resuming the old room must not re-add its tree on the same branch."""
    old, new = tmp_path / "trees" / "old" / "proj", tmp_path / "trees" / "new" / "proj"
    _git(repo, "worktree", "add", "-q", str(old), "task/x")
    subprocess.run(["rm", "-rf", str(old)], check=True)
    _git(repo, "worktree", "remove", "--force", str(old))                  # released, as `continue_task_branch` does
    _git(repo, "worktree", "add", "-q", str(new), "task/x")                # the next room of the task stands on the branch
    said = _restore(repo, old)
    assert said.startswith("refused:") and "held by another tree" in said and str(new) in said
    assert not os.path.exists(str(old)), "nothing was created or moved"
    assert _git(new, "symbolic-ref", "HEAD").strip() == "refs/heads/task/x"


def test_a_released_room_is_put_back_when_nothing_else_holds_the_branch(repo, tmp_path):
    old = tmp_path / "trees" / "old" / "proj"
    _git(repo, "worktree", "add", "-q", str(old), "task/x")
    subprocess.run(["rm", "-rf", str(old)], check=True)                    # the directory is gone, git still lists it: the holder is the path itself
    assert _restore(repo, old) == "restored"


def test_the_refusal_is_said_in_the_journal_and_the_room_is_not_resumed(repo, tmp_path, monkeypatch, capsys):
    import rigcore.git as G
    old, new = tmp_path / "trees" / "old" / "proj", tmp_path / "trees" / "new" / "proj"
    _git(repo, "worktree", "add", "-q", str(new), "task/x")
    monkeypatch.setattr(G, "_tree_of", lambda home: (str(old), "proj"))
    monkeypatch.setattr(G._records, "project_on_host", lambda p: str(repo))
    monkeypatch.setattr(G._canvas, "oh_post", lambda path, body, **kw: {"stdout": subprocess.run(
        conftest.bash_argv(body["command"]), capture_output=True, text=True, timeout=60).stdout})
    ok, why = G.ensure_task_tree("/x/.worktrees/old/proj", ["proj"], "task/x")
    assert ok is False and "held by another tree" in why
    assert [l for l in capsys.readouterr().out.splitlines() if "is held by another tree" in l and "task/x" in l]
