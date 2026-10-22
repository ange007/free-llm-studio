"""F1 step 1 of docs/research/2026-10-22-decisions-without-one-owner-audit.md: a branch the canvas view does not show is NOT merged.

`git_finish_branch` used to log "branch missing - taking it as merged" and answer "already merged" when `rev-parse` found no branch in the
canvas view. A force-delete, a wrong project-root spelling or a mount the sandbox does not see all look the same from there; the record
was then stamped merged for good, its branch dropped, and every sibling attempt of the task superseded.

Now `common.mergetruth` is the one owner: "already merged" only when the base proves it (the branch or a measured head is in it, or the
rig's own merge commit is). Everything else is `MISSING`: the record stays, the siblings stay, the owner is told why. These drive the real
`git_finish_branch` against a real, throwaway repository, as `test_git_finish_branch_safe_merge.py` does.
"""
from datetime import datetime, timedelta

import conftest
import pytest
import rigcore.common.mergecode as mergecode
from test_git_finish_branch_safe_merge import _base_row, _env, _git, _p, _scratch, _wire

TASK = "fix-thing"


def _row(scratch, **more):
    row = _base_row(scratch)
    row.update(task=TASK, created=(datetime.utcnow() - timedelta(hours=1)).isoformat())
    row.update(more)
    return row


def _setup(tmp_path, cid):
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.card_record_outcome = lambda *a, **kw: None          # the supersede step's card note and stop are not under test
    module.agent_control = lambda cid_, action: None
    return scratch, module, router


def _sibling(module, router, scratch, sib="sibling-room-aaaa"):
    router.routes["oh_get:/conversations/%s" % sib] = {"execution_status": "finished"}
    module.save_goal(sib, {"task": TASK, "projects": [scratch["project"]], "branch": "task/%s-sibling-0001" % scratch["project"]})
    return sib


def _delete_branch(scratch):
    """What a force-delete leaves: the room's tree and its branch are gone, the base never received the work."""
    _git(scratch["project_root"], "worktree", "remove", "--force", _p(scratch["room_path"]))
    _git(scratch["project_root"], "branch", "-D", scratch["branch"])


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_a_force_deleted_branch_is_missing_not_merged_and_the_siblings_stay(tmp_path, lang):
    cid = "missing-branch-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.STATE["lang"] = lang                                   # the answer is a code: the language changes nothing
    tip = _git(scratch["project_root"], "rev-parse", scratch["branch"]).strip()
    module.save_goal(cid, _row(scratch, review_head=tip))
    sib = _sibling(module, router, scratch)
    _delete_branch(scratch)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert results == [(scratch["project"], mergecode.MISSING, scratch["branch"])], results
    assert not mergecode.landed(results[0][1])
    row = module.recall_goal(cid)
    assert not row.get("merged") and row.get("branch") == scratch["branch"], "the record is kept as it was"
    sibling = module.recall_goal(sib)
    assert not sibling.get("superseded_by") and sibling.get("branch"), "no sibling attempt is superseded by a branch nobody proved merged"
    text = module.merge_failure_text(results, scratch["branch"])
    assert scratch["branch"] in text and "{" not in text
    assert scratch["branch"] in module.merge_unblock(scratch["project"], results[0][1], results[0][2]), "the owner is told which branch"


def test_a_branch_that_never_committed_and_was_deleted_is_not_merged(tmp_path):
    """The base's own old tip is a head that "is in the base": it says nothing about a room that never committed."""
    cid = "never-committed-room"
    scratch, module, router = _setup(tmp_path, cid)
    base_tip = _git(scratch["project_root"], "rev-parse", "master").strip()
    branch = "task/%s-never-committed-0002" % scratch["project"]
    _git(scratch["project_root"], "branch", branch, "master")
    _git(scratch["project_root"], "branch", "-D", branch)
    began = (datetime.utcnow() + timedelta(minutes=10)).isoformat()      # the room began after the base's tip was written: the head is older than the room
    module.save_goal(cid, _row(scratch, branch=branch, review_head=base_tip, test_head=base_tip, created=began))

    results = module.git_finish_branch(cid, [scratch["project"]], branch, "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MISSING)], results
    assert not module.recall_goal(cid).get("merged")


def test_a_branch_merged_by_hand_and_deleted_is_proven_by_ancestry_and_the_siblings_are_superseded(tmp_path):
    cid = "merged-by-hand-room"
    scratch, module, router = _setup(tmp_path, cid)
    tip = _git(scratch["project_root"], "rev-parse", scratch["branch"]).strip()
    module.save_goal(cid, _row(scratch, review_head=tip))
    sib = _sibling(module, router, scratch)
    _git(scratch["project_root"], "merge", "--no-ff", "-q", "-m", "merged by hand", scratch["branch"])
    _delete_branch(scratch)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.ALREADY)], results
    assert mergecode.landed(results[0][1])
    assert module.recall_goal(sib).get("superseded_by") == cid[:8], "a merge the base proves does settle the task's other attempts"


def test_the_rigs_own_merge_commit_proves_a_second_press_after_the_branch_is_gone(tmp_path):
    cid = "own-merge-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch))

    first = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    assert [(p, s) for p, s, _d in first] == [(scratch["project"], mergecode.MERGED)], first
    assert scratch["branch"] not in _git(scratch["project_root"], "branch", "--list", "task/*")

    second = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    assert [(p, s) for p, s, _d in second] == [(scratch["project"], mergecode.ALREADY)], second


def test_a_record_naming_a_merge_commit_the_base_does_not_hold_proves_nothing(tmp_path):
    cid = "wrong-commit-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch, merged_commit="deadbeef0000", merged_commits={scratch["project"]: "deadbeef0000"}))
    _delete_branch(scratch)

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MISSING)], results


def test_a_project_root_that_hides_the_repository_is_missing_not_merged(tmp_path):
    """A wrong root spelling (the canvas view points at a directory with no repository): git cannot be asked, and what cannot be shown
    is not assumed."""
    cid = "wrong-root-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch))
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: {"stdout": "", "stderr": "", "exit_code": 0}

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MISSING)], results
    assert not module.recall_goal(cid).get("merged")
