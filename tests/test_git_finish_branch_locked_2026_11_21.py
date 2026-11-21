"""rig-merge-2026-11-21-git-finish-branch-locked-*: `_git_finish_branch_locked` (294 lines on origin/future) is cut into a function for the body of its
project loop and then into phases. This is the CHARACTERIZATION test written first, on the base: it drives the real `git_finish_branch` against real
scratch repositories (the harness of `test_git_finish_branch_safe_merge.py`: `oh_post("/bash/execute_bash_command")` runs through a real bash) and pins
the return value and the final state of the base branch, the branches and the worktrees for a clean merge, a missing branch, a conflict and a call
over two projects - so the cuts that follow are proved by the same assertions passing before and after."""
import ast
import os

import conftest
import rigcore.common.mergecode as mergecode
from test_git_finish_branch_safe_merge import _base_row, _env, _git, _init_repo, _p, _scratch, _wire, _write


FINISH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "merge", "finish.py")


def _functions():
    tree = ast.parse(open(FINISH, encoding="utf-8").read())
    return {node.name: node.end_lineno - node.lineno + 1 for node in tree.body if isinstance(node, ast.FunctionDef)}


def _world(tmp_path, cid):
    scratch = _scratch(tmp_path)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire(module, router, scratch, cid)
    module.save_goal(cid, _base_row(scratch))
    return scratch, module


def _no_scratch_worktree_left(root):
    return "_merge-" not in _git(root, "worktree", "list", "--porcelain")


def _second_project(scratch, with_branch):
    """A second project of the same room: a repository standing on master, and (with_branch) the room's own checkout of it on the same branch name
    with one ready-to-merge commit."""
    name = "other-proj"
    root = scratch["projects_root"] / name
    _init_repo(root)
    if with_branch:
        room_path = scratch["room_root"] / name
        _git(root, "worktree", "add", "-b", scratch["branch"], str(room_path), "master")
        _write(room_path / "README.md", "hi, changed by the room\n")
        _git(room_path, "add", "README.md")
        _git(room_path, "commit", "-q", "-m", "room work in the second project")
    return name, root


def test_a_clean_branch_is_merged_recorded_and_its_branch_and_tree_removed(tmp_path):
    scratch, module = _world(tmp_path, "locked-clean")
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    master_before = _git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch("locked-clean", [project], branch, "demo fix")

    assert len(results) == 1 and results[0][:2] == (project, mergecode.MERGED)
    master_after = _git(root, "rev-parse", "master").strip()
    assert master_after != master_before and results[0][2] == master_after[:12], "the detail of a landed project is the short sha of the commit it made"
    assert _git(root, "show", "master:shared.txt").startswith("shared ONE CHANGED")
    assert _git(root, "rev-list", "--count", "%s..master" % master_before).strip() == "1", "the task lands as ONE commit"
    row = module.recall_goal("locked-clean")
    assert row["merged"] is True and row["merged_commit"] == master_after[:12] and row["merged_commits"] == {project: master_after[:12]}
    assert row["merged_head"] and "merge_missing" not in row
    assert branch not in _git(root, "branch", "--list", "task/*")
    assert _p(scratch["room_path"]) not in _git(root, "worktree", "list", "--porcelain")
    assert not os.path.exists(str(scratch["room_path"])) and _no_scratch_worktree_left(root)
    assert _git(root, "status", "--porcelain").strip() == ""


def test_a_merge_the_gate_refused_or_that_is_already_done_answers_without_touching_a_tree(tmp_path):
    scratch, module = _world(tmp_path, "locked-gate")
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    master_before = _git(root, "rev-parse", "master").strip()
    module.merge_allowed = lambda cid: (False, "the review is not green")
    assert module.git_finish_branch("locked-gate", [project], branch, "demo fix") == [(project, mergecode.NO_GREEN, "the review is not green")]
    assert _git(root, "rev-parse", "master").strip() == master_before
    module.merge_allowed = lambda cid: (True, "green (test-forced)")
    first = module.git_finish_branch("locked-gate", [project], branch, "demo fix")
    assert first[0][1] == mergecode.MERGED
    master_after = _git(root, "rev-parse", "master").strip()
    again = module.git_finish_branch("locked-gate", [project], branch, "demo fix")
    assert [(p, c) for p, c, _d in again] == [(project, mergecode.ALREADY)] and again[0][2] == master_after[:12]
    assert _git(root, "rev-parse", "master").strip() == master_after


def test_a_branch_that_does_not_exist_is_missing_not_merged_and_the_owner_is_told(tmp_path):
    scratch, module = _world(tmp_path, "locked-missing")
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    _git(root, "worktree", "remove", "--force", str(scratch["room_path"]))
    _git(root, "branch", "-D", branch)
    master_before = _git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch("locked-missing", [project], branch, "demo fix")

    assert results == [(project, mergecode.MISSING, branch)]
    row = module.recall_goal("locked-missing")
    assert row["merge_missing"] == branch and not row.get("merged")
    assert _git(root, "rev-parse", "master").strip() == master_before and _git(root, "status", "--porcelain").strip() == ""


def test_a_conflicting_branch_is_aborted_and_leaves_the_base_the_branch_and_the_tree_alone(tmp_path):
    scratch, module = _world(tmp_path, "locked-conflict")
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    _write(root / "shared.txt", "shared ONE CHANGED A DIFFERENT WAY BY THE OWNER\nshared two\nshared three\n")
    _git(root, "add", "shared.txt")
    _git(root, "commit", "-q", "-m", "owner's own conflicting change on master")
    master_before = _git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch("locked-conflict", [project], branch, "demo fix")

    assert len(results) == 1 and results[0][:2] == (project, mergecode.CONFLICT) and "shared.txt" in results[0][2]
    assert _git(root, "rev-parse", "master").strip() == master_before
    assert branch in _git(root, "branch", "--list", "task/*") and _p(scratch["room_path"]) in _git(root, "worktree", "list", "--porcelain")
    assert _git(root, "status", "--porcelain").strip() == "" and _no_scratch_worktree_left(root)
    row = module.recall_goal("locked-conflict")
    assert not row.get("merged") and row["conflicts"][project]["rcid"] == "resolver-conv-1"


def test_two_projects_where_the_second_fails_keep_the_first_projects_result_and_its_record(tmp_path):
    scratch, module = _world(tmp_path, "locked-two-fail")
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    other, other_root = _second_project(scratch, with_branch=False)
    module.save_goal("locked-two-fail", dict(_base_row(scratch), projects=[project, other]))
    other_master = _git(other_root, "rev-parse", "master").strip()

    results = module.git_finish_branch("locked-two-fail", [project, other], branch, "demo fix")

    master_after = _git(root, "rev-parse", "master").strip()
    assert results == [(project, mergecode.MERGED, master_after[:12]), (other, mergecode.MISSING, branch)]
    row = module.recall_goal("locked-two-fail")
    assert row["merged_commits"] == {project: master_after[:12]} and row["merge_missing"] == branch
    assert branch not in _git(root, "branch", "--list", "task/*")
    assert _git(other_root, "rev-parse", "master").strip() == other_master


def test_two_projects_that_both_merge_stop_the_room_once_and_take_both_trees_away(tmp_path, monkeypatch):
    scratch, module = _world(tmp_path, "locked-two-ok")
    import rigcore.merge.finish as finish           # after `load_bridge`: it reloads the rigcore modules
    root, project, branch = scratch["project_root"], scratch["project"], scratch["branch"]
    other, other_root = _second_project(scratch, with_branch=True)
    module.save_goal("locked-two-ok", dict(_base_row(scratch), projects=[project, other]))
    stops = []
    monkeypatch.setattr(finish._canvas, "stop_before_removal", lambda cid, who="": stops.append((cid, who)) or True)

    results = module.git_finish_branch("locked-two-ok", [project, other], branch, "demo fix")

    assert [(p, c) for p, c, _d in results] == [(project, mergecode.MERGED), (other, mergecode.MERGED)]
    assert stops == [("locked-two-ok", "merge")], "one stop per room per merge, however many projects it has"
    row = module.recall_goal("locked-two-ok")
    assert row["merged_commits"] == {project: _git(root, "rev-parse", "master").strip()[:12], other: _git(other_root, "rev-parse", "master").strip()[:12]}
    for repo, name in ((root, project), (other_root, other)):
        assert branch not in _git(repo, "branch", "--list", "task/*") and not os.path.exists(str(scratch["room_root"] / name))
    assert _git(other_root, "show", "master:README.md") == "hi, changed by the room\n"


def test_the_loop_body_is_its_own_function_and_the_locked_merge_is_short():
    lines = _functions()
    assert "_finish_one_project" in lines
    assert lines["_git_finish_branch_locked"] <= 60, "it was 294 lines; the body of its project loop left it"


def test_no_function_of_the_finish_cut_is_above_a_hundred_lines():
    lines = _functions()
    for name in ("_read_tree", "_land_project", "_record_and_remove", "_finish_one_project", "_git_finish_branch_locked"):
        assert name in lines and lines[name] <= 100, (name, lines.get(name))
