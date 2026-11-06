"""A project whose canonical tree stands on a branch other than its declared base gets no new room.

2026-11-06: an agent checked out `spike/fabric-objects-agent` in pie-js's canonical tree for ~30 minutes. No project declared its base
(`.freellm/branch`), so the base rule followed the checkout, and every reader of the tree's files read the spike's.
"""
import subprocess

import conftest  # noqa: F401


def _git(repo, *args):
    got = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout


def _project(tmp_path, declared="future"):
    root = tmp_path / "projects"
    canon = root / "components" / "pie-js"
    canon.mkdir(parents=True)
    _git(canon, "init", "-q", "-b", "future")
    if declared:
        (canon / ".freellm").mkdir()
        (canon / ".freellm" / "branch").write_text(declared + "\n")
    (canon / "a.txt").write_text("a\n")
    _git(canon, "add", "-A")
    _git(canon, "commit", "-q", "-m", "init")
    return root, canon


def test_a_tree_on_another_branch_is_held_and_released_when_the_base_is_back(autodispatch, tmp_path):
    root, canon = _project(tmp_path)
    autodispatch.PROJECTS_ROOT = str(root)
    assert autodispatch.canon_off_base_hold("components/pie-js") == ""
    _git(canon, "checkout", "-q", "-b", "spike/fabric-objects-agent")
    why = autodispatch.canon_off_base_hold("components/pie-js")
    assert "on branch spike/fabric-objects-agent, not on its base future" in why
    assert autodispatch.hold_code(why) == "canon_off_base"
    usable, said, category = autodispatch.project_usable("components/pie-js", {}, {}, {}, {"components/pie-js": {"level": "auto-merge"}})
    assert usable is False and category == "held" and said == why
    _git(canon, "checkout", "-q", "future")
    assert autodispatch.canon_off_base_hold("components/pie-js") == ""


def test_a_project_that_declares_no_base_is_not_held_here(autodispatch, tmp_path):
    root, canon = _project(tmp_path, declared="")
    autodispatch.PROJECTS_ROOT = str(root)
    _git(canon, "checkout", "-q", "-b", "elsewhere")
    assert autodispatch.canon_off_base_hold("components/pie-js") == ""


def test_the_panel_says_which_branch_and_which_base():
    import rigcore.panel.holds as holds
    why = ("its canonical tree is on branch spike/x, not on its base future: no room is opened until a person checks the base out again "
           "(other branches belong in their own worktree)")
    line = holds.line("canon_off_base", why)
    assert "spike/x" in line and "future" in line
    assert holds.UNBLOCK["canon_off_base"]


def test_back_to_base_switches_a_clean_tree_and_keeps_the_other_branch(tmp_path):
    import rigcore.common.basebranch as basebranch
    _root, canon = _project(tmp_path)
    _git(canon, "checkout", "-q", "-b", "spike/x")
    (canon / "b.txt").write_text("spike\n")
    _git(canon, "add", "-A")
    _git(canon, "commit", "-q", "-m", "spike work")
    done, words = basebranch.back_to_base(str(canon))
    assert done is True and "switched from spike/x to future" in words
    assert _git(canon, "branch", "--show-current").strip() == "future"
    assert "spike work" in _git(canon, "log", "--oneline", "-1", "spike/x"), "the other branch keeps its commits"
    assert basebranch.back_to_base(str(canon)) == (True, "already on future")


def test_back_to_base_refuses_uncommitted_work_and_names_it(tmp_path):
    import rigcore.common.basebranch as basebranch
    _root, canon = _project(tmp_path)
    _git(canon, "checkout", "-q", "-b", "spike/x")
    (canon / "a.txt").write_text("edited on the spike\n")
    done, words = basebranch.back_to_base(str(canon))
    assert done is False and "a.txt" in words and "nothing was switched" in words
    assert _git(canon, "branch", "--show-current").strip() == "spike/x"
    assert (canon / "a.txt").read_text() == "edited on the spike\n", "the edit is never touched"


def test_back_to_base_without_a_declared_base_does_nothing(tmp_path):
    import rigcore.common.basebranch as basebranch
    _root, canon = _project(tmp_path, declared="")
    _git(canon, "checkout", "-q", "-b", "spike/x")
    done, words = basebranch.back_to_base(str(canon))
    assert done is False and ".freellm/branch" in words
    assert _git(canon, "branch", "--show-current").strip() == "spike/x"
