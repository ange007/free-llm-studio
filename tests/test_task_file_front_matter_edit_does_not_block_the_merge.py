"""An uncommitted edit of ONLY the front matter of the room's own task file does not block its merge (kontrl-e2e-61 s3: the owner added `cleared_on:`
and the merge was refused "the merge touches files with an uncommitted change"). The rig commits that edit on the base before it builds the merge, so
nothing is discarded; any other uncommitted change of the same file - or of any other file - still blocks.

Real throwaway git repositories and a real `bash`, driven through `git_finish_branch` and `owner_merge_overlap` as `test_dirty_tree_attribution.py` does.
"""
import conftest  # noqa: F401
import rigcore.common.mergecode as mergecode
from test_dirty_tree_attribution import _setup
from test_git_finish_branch_safe_merge import _git, _write

TASK = "fix-the-thing"
REL = "docs/TASKS/%s.md" % TASK
BODY = "\n# Fix the thing\n\n## Steps\n\n1. change shared.txt\n"
COMMITTED = "---\nid: %s\nproject: demo-proj\nseverity: major\nacceptance: \"shared.txt changes\"\n---\n%s" % (TASK, BODY)
FRONT_ONLY = COMMITTED.replace("severity: major\n", "severity: major\ncleared_on: 2026-11-18\n")
BODY_TOUCHED = COMMITTED.replace("1. change shared.txt", "1. change shared.txt and also the other thing")


def _with_task_file(tmp_path, cid):
    scratch, module, dirt = _setup(tmp_path, cid)
    root = scratch["project_root"]
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    _write(root / "docs" / "TASKS" / (TASK + ".md"), COMMITTED)
    _git(root, "add", REL)
    _git(root, "commit", "-q", "-m", "the task file")
    return scratch, module, dirt, root


def test_a_front_matter_only_edit_of_the_rooms_own_task_file_is_committed_and_the_merge_lands(tmp_path):
    cid = "fm-front-only"
    scratch, module, dirt, root = _with_task_file(tmp_path, cid)
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    assert REL in _git(root, "status", "--porcelain")

    ok, why = module.owner_merge_overlap([scratch["project"]], scratch["branch"])
    assert ok is True, why                                       # the advisory check lets it through too

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MERGED)], results
    log = _git(root, "log", "master", "--format=%H %s")
    kept = [line.split(" ", 1)[0] for line in log.splitlines() if "front matter" in line]
    assert len(kept) == 1, log                                   # the edit is history, not discarded
    assert "cleared_on: 2026-11-18" in _git(root, "show", "%s:%s" % (kept[0], REL))
    assert _git(root, "status", "--porcelain").strip() == ""


def test_an_edit_that_also_touches_the_body_still_blocks_and_nothing_is_committed(tmp_path):
    cid = "fm-body-too"
    scratch, module, _dirt, root = _with_task_file(tmp_path, cid)
    _write(root / "docs" / "TASKS" / (TASK + ".md"), BODY_TOUCHED.replace("severity: major\n", "severity: major\ncleared_on: 2026-11-18\n"))
    master_before = _git(root, "rev-parse", "master").strip()

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    (_project, state, detail), = results
    assert state == mergecode.OVERLAP and REL in detail
    assert _git(root, "rev-parse", "master").strip() == master_before
    assert "also the other thing" in (root / "docs" / "TASKS" / (TASK + ".md")).read_text(encoding="utf-8")


def test_a_front_matter_edit_of_another_tasks_file_is_not_the_rooms_own_and_is_not_committed(tmp_path):
    cid = "fm-other-task"
    scratch, module, dirt, root = _with_task_file(tmp_path, cid)
    other = "docs/TASKS/some-other-task.md"
    _write(root / "docs" / "TASKS" / "some-other-task.md", COMMITTED.replace(TASK, "some-other-task"))
    _git(root, "add", other)
    _git(root, "commit", "-q", "-m", "another task file")
    _write(root / "docs" / "TASKS" / "some-other-task.md", COMMITTED.replace(TASK, "some-other-task").replace("severity: major\n", "severity: major\ncleared_on: x\n"))

    assert dirt.front_matter_only_edit(str(root).replace("\\", "/"), other, cid, " M") is False


def test_the_front_matter_rule_reads_the_text_not_the_line_endings_or_a_staged_new_file(tmp_path):
    cid = "fm-rule"
    scratch, _module, dirt, root = _with_task_file(tmp_path, cid)
    path = str(root).replace("\\", "/")
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    assert dirt.front_matter_only_edit(path, REL, cid, " M") is True
    assert dirt.front_matter_only_edit(path, REL, cid, "??") is False                   # untracked is not an edit of a committed file
    _write(root / "docs" / "TASKS" / (TASK + ".md"), BODY_TOUCHED)
    assert dirt.front_matter_only_edit(path, REL, cid, " M") is False
