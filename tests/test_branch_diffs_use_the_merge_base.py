"""rig-review-2026-10-04-review-diffs-are-two-dot-against-a-moved-base.

A two-dot `git diff base..branch` compares trees, so everything the base gained since the fork reads as a deletion by
the branch (pie-js-13: 28 files two-dot, 6 three-dot; the reviewer then reported "reverts the merged pie-js-04 work").
Every diff that judges a branch against its base now takes its range from ONE helper, `rigcore.git.diff_range`
(`base...branch`). Proved three ways: no two-dot base diff is left in the sources, the helper's range on a fixture whose
base has moved shows only the branch's own files, and the real callers (hygiene, static review) report no deletion the
branch never made.
"""
import os
import re
import subprocess

import conftest

REPO = conftest.REPO_ROOT
SOURCES = [os.path.join(REPO, "devtools-stacks", "studio-bridge", "bridge.py"),
           os.path.join(REPO, "devtools-stacks", "studio-bridge", "goal-watch.py")]
for _dir, _dirs, _files in os.walk(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore")):
    SOURCES += [os.path.join(_dir, f) for f in _files if f.endswith(".py")]

# a `git diff` whose range is `<base>..<branch>`: "$BASE".. / "$BASE"..., a base NAME followed by two dots and a
# branch. `$BASECOMMIT` (the merge-base itself, conflicts.py) and `rev-list`/`log` ranges are not diffs of this kind.
TWO_DOT_DIFF = re.compile(r'\bdiff(?:\s+--?[\w=-]+)*\s+\\?"?(?:\$BASE|%\(base\)s|@BASE@|base_name)\\?"?\.\.(?!\.)')


def test_no_two_dot_base_diff_is_left_in_the_sources():
    found = []
    for path in SOURCES:
        with open(path, encoding="utf-8") as fh:
            for number, line in enumerate(fh, 1):
                if TWO_DOT_DIFF.search(line):
                    found.append("%s:%d: %s" % (os.path.relpath(path, REPO), number, line.strip()[:120]))
    assert not found, "two-dot base diffs (use rigcore.git.diff_range):\n" + "\n".join(found)


def test_every_site_builds_its_range_with_the_helper_and_not_by_hand():
    """The three-dot form is the helper's alone: no `"$BASE"...` literal is written by hand anywhere."""
    inline = []
    for path in SOURCES:
        with open(path, encoding="utf-8") as fh:
            for number, line in enumerate(fh, 1):
                if re.search(r'\$BASE\\?"?\.\.\.', line):
                    inline.append("%s:%d" % (os.path.relpath(path, REPO), number))
    assert inline == [], inline


def test_diff_range_is_the_merge_base_form_with_a_default_and_an_explicit_base(bridge):
    import rigcore.git as G
    assert G.diff_range("task/x") == '"$BASE"..."task/x"'
    assert G.diff_range("task/x", "main") == '"main"..."task/x"'
    assert bridge.module.diff_range("t") == '"$BASE"..."t"', "goal-watch reaches it as b.diff_range"


def _git(repo, *args):
    got = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout


def _bash(command, timeout=None):
    got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True, timeout=timeout or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _moved_base(tmp_path):
    """master forked into task/x (adds B.txt), then master moves on: C.txt and another task's file land on it."""
    root = tmp_path / "projects"
    repo = root / "proj"
    repo.mkdir(parents=True)
    repo = str(repo)
    _git(repo, "init", "-q", "-b", "master")
    for key, value in (("user.email", "t@local"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    def commit(rel, text, message):
        path = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", message)
    commit("src/a.py", "a = 1\n", "base")
    _git(repo, "branch", "task/x")
    _git(repo, "checkout", "-q", "task/x")
    commit("src/b.py", "b = 1\n", "the branch's own work")
    _git(repo, "checkout", "-q", "master")
    commit("src/c.py", "c = 1\n", "another task merged")
    commit("docs/TASKS/pie-js-04-other.md", "other\n", "another task's file merged")
    for number in range(25):                                      # enough for a two-dot diff to read as a mass deletion
        commit("legacy/f%02d.txt" % number, "x\n", "another task's file %d merged" % number)
    module, _router = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(root),
                                                          "RIG_GOAL_DIR": str(tmp_path / "snap")})
    module.oh_post = lambda path, body: _bash(body.get("command", ""), body.get("timeout"))
    return module, repo


def test_the_helpers_range_on_a_moved_base_lists_only_the_branchs_own_files(tmp_path):
    module, repo = _moved_base(tmp_path)
    import rigcore.git as G
    two_dot = _git(repo, "diff", "--name-only", "master..task/x").split()
    assert "src/c.py" in two_dot and "docs/TASKS/pie-js-04-other.md" in two_dot, "the fixture must reproduce the bug"
    out = _bash(module.base_branch_cmd(repo) + "git -C %s diff --name-only %s" % (repo, G.diff_range("task/x")))
    assert out["stdout"].split() == ["src/b.py"] == _git(repo, "diff", "--name-only", "master...task/x").split()


def test_hygiene_reports_nothing_for_files_the_base_gained_after_the_fork(tmp_path):
    module, _repo = _moved_base(tmp_path)
    findings, err = module.hygiene_scan_project(None, "proj", "task/x")
    assert err is None
    assert findings == [], "the base's later merges are not the branch's deletions: %s" % findings


def test_static_review_reads_only_the_branchs_own_diff_on_a_moved_base(tmp_path):
    module, _repo = _moved_base(tmp_path)
    import rigcore.review.static as S
    diff, touched = S._branch_diff_and_files("cid", "proj", "task/x")
    assert touched == ["src/b.py"]
    assert "src/c.py" not in diff and "pie-js-04" not in diff and "deleted file mode" not in diff


def test_the_smell_scan_and_the_changed_file_list_ignore_what_the_base_gained(tmp_path):
    module, _repo = _moved_base(tmp_path)
    import rigcore.review.static as S
    import rigcore.gate.validate as V
    assert S.diff_smells(["proj"], "task/x") == []
    assert V.changed_file_paths("proj", "task/x") == ["src/b.py"]
