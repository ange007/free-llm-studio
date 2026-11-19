"""The rig's commit of an uncommitted front-matter edit of the room's own task file is safe: the text is compared exactly, only the owner's or an unnamed
writer's edit is committed (a room's or a tool's is that machine's leftover), only on the base branch, only if the file is still what was checked, with an honest
message, and never by the conflict resolver (its scratch index is already built on the base head).
"""
import importlib
import inspect

import conftest  # noqa: F401
from test_git_finish_branch_safe_merge import _git, _write
from test_task_file_front_matter_edit_does_not_block_the_merge import BODY_TOUCHED, FRONT_ONLY, REL, TASK, _with_task_file


def _path(root):
    return str(root).replace("\\", "/")


def test_a_blank_line_or_a_crlf_switch_is_a_body_change_not_a_front_matter_edit(tmp_path):
    _scratch, _module, dirt, root = _with_task_file(tmp_path, "fm-exact")
    f = root / "docs" / "TASKS" / (TASK + ".md")
    _write(f, FRONT_ONLY + "\n\n")
    assert dirt.front_matter_only_edit(_path(root), REL, "fm-exact", " M") is False
    f.write_bytes(FRONT_ONLY.replace("\n", "\r\n").encode("utf-8"))
    assert dirt.front_matter_only_edit(_path(root), REL, "fm-exact", " M") is False
    _write(f, FRONT_ONLY)
    assert dirt.front_matter_only_edit(_path(root), REL, "fm-exact", " M") is True


def test_only_the_owners_or_an_unnamed_writers_edit_is_committed_not_a_rooms_or_a_tools(tmp_path):
    scratch, _module, dirt, root = _with_task_file(tmp_path, "fm-writer")
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    args = (scratch["project"], _path(root), "fm-writer", REL, " M")
    assert dirt.settles_by_commit(*args, writer={"kind": "person"}) is True
    assert dirt.settles_by_commit(*args, writer={"kind": "unknown"}) is True
    assert dirt.settles_by_commit(*args, writer={"kind": "room"}) is False
    assert dirt.settles_by_commit(*args, writer={"kind": "tool"}) is False


def test_off_the_base_branch_nothing_is_settled_by_commit(tmp_path):
    scratch, _module, dirt, root = _with_task_file(tmp_path, "fm-offbase")
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    (root / ".freellm").mkdir()
    _write(root / ".freellm" / "branch", "master\n")      # the project pins its base; the checkout then stands on somebody else's branch
    _git(root, "checkout", "-q", "-b", "somebodys-side-branch")
    assert dirt.front_matter_only_edit(_path(root), REL, "fm-offbase", " M") is True
    assert dirt.settles_by_commit(scratch["project"], _path(root), "fm-offbase", REL, " M", {"kind": "unknown"}) is False
    assert dirt.commit_task_file_edit(scratch["project"], _path(root), "fm-offbase", REL) is False


def test_a_body_edit_made_after_the_check_is_never_committed(tmp_path):
    scratch, _module, dirt, root = _with_task_file(tmp_path, "fm-race")
    f = root / "docs" / "TASKS" / (TASK + ".md")
    _write(f, FRONT_ONLY)
    real = dirt._front_matter_read
    seen = real(_path(root), REL, "fm-race", " M")
    assert seen[0]
    _write(f, BODY_TOUCHED)                                     # the owner edits the body between the check and the commit
    dirt._front_matter_read = lambda *a, **k: seen
    try:
        assert dirt.commit_task_file_edit(scratch["project"], _path(root), "fm-race", REL) is False
    finally:
        dirt._front_matter_read = real
    assert "also the other thing" in f.read_text(encoding="utf-8") and "front matter" not in _git(root, "log", "--format=%s")


def test_the_commit_says_what_it_is_and_the_resolver_flag_commits_nothing(tmp_path):
    scratch, _module, dirt, root = _with_task_file(tmp_path, "fm-msg")
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    writers, codes = {REL: {"kind": "unknown"}}, {REL: " M"}
    freed, why = dirt.free_agent_leftovers(scratch["project"], _path(root), "fm-msg", scratch["branch"], [REL], writers, codes, commit_front_matter=False)
    assert freed == [] and REL in why and REL in _git(root, "status", "--porcelain")
    freed, _why = dirt.free_agent_leftovers(scratch["project"], _path(root), "fm-msg", scratch["branch"], [REL], writers, codes)
    assert freed == [REL]
    subject = _git(root, "log", "-1", "--format=%s|%an").strip()
    assert "uncommitted edit" in subject and "owner" not in subject and subject.endswith("|agent")


def test_the_conflict_resolver_does_not_commit_before_its_scratch_index():
    source = inspect.getsource(importlib.import_module("rigcore.merge.conflicts"))
    assert "commit_front_matter=False" in source
