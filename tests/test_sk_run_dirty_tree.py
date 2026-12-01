"""rig-apphost-2026-10-23-sk-run-tests-warns-on-a-dirty-canonical-tree.

The vicus review of 2026-10-23: `sk-run tests vicus` ran the canonical tree with another session's uncommitted edits in it (routes,
a middleware, a test, a scratch file); five failures came from those, and the result did not say so. A suite now names what it tested:
`tree_report_head` / `tree_report_foot` of sk-run-tools.sh, sourced into bash on a scratch repo, and the place where `run` calls them.
"""
import os
import re
import subprocess
import sys

import pytest

import skrun_src

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs the sk-run helpers under bash on Linux")

TOOLS = os.path.join(skrun_src.APP_HOST, "sk-run-tools.sh")


def sh(body):
    script = 'set -u\ndeny() { echo "DENIED: $1" >&2; exit 2; }\n. %s\n%s\n' % (TOOLS, body)
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr


def repo(tmp_path):
    tree = str(tmp_path / "vicus")
    os.makedirs(tree)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    for args in (["init", "-q", "-b", "master"], ["config", "core.hooksPath", "/dev/null"]):
        subprocess.run(["git", "-C", tree] + args, check=True, env=env)
    for name in ("a.php", "b.php", ".gitignore"):
        with open(os.path.join(tree, name), "w") as fh:
            fh.write("vendor/\n" if name == ".gitignore" else name)
    subprocess.run(["git", "-C", tree, "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", tree, "commit", "-q", "-m", "one"], check=True, env=env)
    return tree


def test_a_clean_tree_is_named_by_its_commit_and_says_nothing_more(tmp_path):
    tree = repo(tmp_path)
    code, out, _ = sh('tree_report_head %s "canonical tree"; tree_report_foot' % tree)
    assert code == 0
    assert out.splitlines()[0].startswith("tested: canonical tree %s at commit " % tree) and out.splitlines()[0].endswith(", clean"), out
    assert "dirty" not in out.replace("clean", "")


@pytest.mark.parametrize("change", ["", "echo edited > a.php", "git commit --allow-empty -qm second"])
def test_room_runner_attests_full_head_only_when_still_clean_and_unchanged(tmp_path, change):
    tree = repo(tmp_path)
    head = subprocess.check_output(["git", "-C", tree, "rev-parse", "HEAD"], text=True).strip()
    code, out, err = sh(
        'cd "%s"; export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t; '
        'tree_report_head . "room tree"; %s; tree_report_foot' % (tree, change or ":"))
    assert code == 0 and not err
    assert out.splitlines()[-1] == "---TESTED-HEAD:%s---" % ("unverified" if change else head)


def test_a_dirty_tree_lists_its_uncommitted_paths_at_the_top_and_marks_the_result_at_the_end(tmp_path):
    tree = repo(tmp_path)
    with open(os.path.join(tree, "a.php"), "w") as fh:
        fh.write("edited")                                    # modified
    os.remove(os.path.join(tree, "b.php"))                    # deleted
    with open(os.path.join(tree, "NewMiddleware.php"), "w") as fh:
        fh.write("new")                                       # untracked
    os.makedirs(os.path.join(tree, "vendor"))
    with open(os.path.join(tree, "vendor", "x.php"), "w") as fh:
        fh.write("ignored")                                   # ignored: not dirt
    code, out, _ = sh('tree_report_head %s "canonical tree"; echo "...suite output..."; tree_report_foot' % tree)
    assert code == 0
    lines = out.splitlines()
    assert lines[0].startswith("NOTE: tested a dirty tree - the canonical tree %s is at commit " % tree) and "plus 3 uncommitted path(s)" in lines[0]
    listed = "\n".join(lines[1:4])
    assert "M a.php" in listed and "D b.php" in listed and "?? NewMiddleware.php" in listed and "vendor" not in listed
    assert lines[4] == "...suite output..."
    assert lines[5].startswith("NOTE: tested a dirty tree - this result is of commit ") and "plus 3 uncommitted path(s)" in lines[5]


def test_a_long_list_is_cut_and_counted(tmp_path):
    tree = repo(tmp_path)
    for n in range(15):
        with open(os.path.join(tree, "new%02d.php" % n), "w") as fh:
            fh.write("x")
    out = sh('tree_report_head %s "canonical tree"' % tree)[1]
    assert "plus 15 uncommitted" in out and "... and 3 more" in out and out.count("?? new") == 12


def test_a_directory_that_is_not_a_git_tree_is_unverified_and_does_not_fail(tmp_path):
    os.makedirs(str(tmp_path / "plain"))
    assert sh('tree_report_head %s "canonical tree"; tree_report_foot; echo end' % (tmp_path / "plain")) == (
        0, "\n---TESTED-HEAD:unverified---\nend\n", "")


def test_run_reports_before_the_suite_and_again_right_before_the_exit_marker_for_the_test_verbs_only():
    text = skrun_src.script()
    body = text[text.index("\nrun() {"):text.index("\ncase \"$verb\" in\n  tree-rm)")]
    head, foot, exit_marker = body.index("tree_report_head"), body.index("tree_report_foot"), body.index('echo "---EXIT:$rc---"')
    assert body.index('timeout "$MAX_SECONDS"') > head and foot < exit_marker and foot > body.index('timeout "$MAX_SECONDS"')
    assert re.search(r"case \"\$verb\" in\n\s+tests\|phpunit\|unit\|e2e\|suite\|npm\)", body), "only the verbs that run a check report a tree"
    assert 'WT_DIR' in body and 'app_source "$app"' in body, "a room's tree or the canonical one: the tree the verb really runs"
