"""One rule for "which branch is this project's base" (audit 2026-10-22, F6 step 1).

`rigcore.common.basebranch` owns it: `.freellm/branch`, then the branch the main tree stands on (unless it is a room's), then master, then main, then
what is checked out. It has a shell form (`RULE_SH`, `git.BASE_RULE_SH`) and a Python twin (`working_base`); the app host's shell scripts source the
shell form from `sk-run-base.sh`. Eight readers once held their own copy, in different orders; the state model's input checked `main` before `master`
and never read `.freellm/branch`, so a project worked on `future` was measured against a branch nobody uses. These tests run the Python twin, the
canvas-shell text and the app-host function against the same real repositories, then the readers that used to differ.
"""
import os
import subprocess

import pytest

import conftest

import rigcore.common.basebranch as bb

ROOT = conftest.REPO_ROOT
APP_HOST = os.path.join(ROOT, "devtools-stacks", "app-host-scripts")
BASE_LIB = os.path.join(APP_HOST, "sk-run-base.sh")


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "-c", "commit.gpgsign=false"] + list(args),
                          capture_output=True, text=True)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def _repo(tmp_path, name, first, branches=(), checkout=None, declared=None):
    """A repository whose first branch is `first`, with `branches` cut from it, `checkout` stood on, and a `.freellm/branch` when `declared`."""
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", first)
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "first")
    for branch in branches:
        _git(repo, "branch", branch)
    if checkout:
        _git(repo, "checkout", "-q", checkout)
    if declared is not None:
        (repo / ".freellm").mkdir()
        (repo / ".freellm" / "branch").write_bytes(declared.encode())
    return repo


# (name, first branch, other branches, stands on, the declaration, the base every form must give)
SCENARIOS = (
    ("future beside master and main", "master", ("main", "future"), "future", None, "future"),
    ("the declaration wins over where the tree stands", "master", ("dev", "future"), "future", "dev\n", "dev"),
    ("a declaration with blanks and a carriage return", "master", ("dev", "future"), "future", "  dev \r\n", "dev"),
    ("a declaration naming no branch is ignored", "master", ("future",), "future", "ghost\n", "future"),
    ("on a room's own branch, master wins", "master", ("main", "task/x-1"), "task/x-1", None, "master"),
    ("on a room's own branch, only main", "main", ("task/x-1",), "task/x-1", None, "main"),
    ("on an openhands branch, main", "main", ("openhands/room",), "openhands/room", None, "main"),
    ("a project with neither name stands on its own branch", "trunk", (), None, None, "trunk"),
    ("master only", "master", (), None, None, "master"),
    ("main checked out beside master: where the tree stands first", "master", ("main",), "main", None, "main"),
)


def _python(repo):
    return bb.working_base(bb.subprocess_runner(str(repo)))


def _canvas_shell(repo):
    script = bb.RULE_SH.replace("@R@", str(repo)) + 'echo "$BASE"'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.strip()


def _app_host(repo):
    return subprocess.run(["bash", "-c", '. "$1"; freellm_base_branch "$2"', "x", BASE_LIB, str(repo)], capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("name,first,others,stands,declared,expected", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_the_python_twin_the_canvas_shell_and_the_app_host_function_give_the_same_base(tmp_path, name, first, others, stands, declared, expected):
    repo = _repo(tmp_path, "p", first, others, stands, declared)
    assert (_python(repo), _canvas_shell(repo), _app_host(repo)) == (expected, expected, expected)


def test_asked_from_a_rooms_worktree_the_answer_is_the_main_trees(tmp_path):
    repo = _repo(tmp_path, "p", "master", ("main", "future"), "future")
    room = tmp_path / "room"
    _git(repo, "worktree", "add", "-q", "-b", "task/y-2", str(room), "master")
    assert (_python(room), _canvas_shell(room), _app_host(room)) == ("future", "future", "future")


def test_a_directory_that_is_no_repository_has_no_base(tmp_path):
    (tmp_path / "plain").mkdir()
    assert (_python(tmp_path / "plain"), _app_host(tmp_path / "plain")) == ("", "")


def test_the_one_shell_text_is_the_canvas_shells_and_the_app_hosts(tmp_path):
    import rigcore.git as git
    assert git.BASE_RULE_SH == bb.RULE_SH and git.base_branch_cmd("/x/y") == bb.RULE_SH.replace("@R@", "/x/y")
    body = bb.RULE_SH.replace("@R@", "$1").strip()
    assert body in open(BASE_LIB, encoding="utf-8").read()                   # the app host's function IS the rule, pasted: change it in basebranch.py


def test_a_python_runner_with_no_answers_says_nothing_rather_than_guessing():
    assert bb.working_base(lambda args: (None, "")) == "" and bb.working_base(lambda args: (1, "")) == ""


# ------------------------------------------------------------------------------------------------ the readers that differed

def test_the_state_models_input_asks_the_rule_so_a_project_worked_on_future_is_measured_against_future(tmp_path):
    from test_state_inputs import Canvas, PROJECT, env_for, items
    import rigcore.state.inputs as inputs
    env = env_for(tmp_path, Canvas(items()))
    repo = os.path.join(env.root, PROJECT)
    _git(repo, "branch", "future")
    _git(repo, "checkout", "-q", "future")
    entry = inputs.gather_inputs(env)["projects"][PROJECT]["git"]
    assert entry["readable"] and entry["name"] == "future" and entry["on_base"]
    os.makedirs(os.path.join(repo, ".freellm"), exist_ok=True)
    with open(os.path.join(repo, ".freellm", "branch"), "w") as handle:       # the project's own declaration beats where it stands
        handle.write("main\n")
    again = inputs.gather_inputs(env)["projects"][PROJECT]["git"]
    assert again["name"] == "main" and not again["on_base"]


def test_the_state_models_base_name_is_remembered_for_a_minute_and_then_asked_again(tmp_path, monkeypatch):
    from test_state_inputs import Canvas, PROJECT, env_for, items
    import rigcore.state.inputs as inputs
    env = env_for(tmp_path, Canvas(items()))
    repo = os.path.join(env.root, PROJECT)
    cache, clock = {}, [1000.0]
    monkeypatch.setattr(inputs.time, "time", lambda: clock[0])
    assert inputs._base_name(env, cache, repo, PROJECT) == "main"
    _git(repo, "branch", "future")
    _git(repo, "checkout", "-q", "future")
    assert inputs._base_name(env, cache, repo, PROJECT) == "main"           # remembered
    clock[0] += inputs.BASE_NAME_TTL + 1
    assert inputs._base_name(env, cache, repo, PROJECT) == "future"         # asked again


def test_the_dispatchers_and_the_audits_readers_use_it_too(tmp_path):
    import rigcore.audit.taskfacts as facts
    import rigcore.common.endfacts as endfacts
    import rigcore.dispatcher.branches as branches
    repo = _repo(tmp_path, "p", "master", ("main", "future"), "future", None)
    assert branches._working_base(str(repo)) == "future"
    assert endfacts.base_of(str(repo)) == "future"
    _git(repo, "checkout", "-q", "-b", "task/x-1")
    (repo / "b.txt").write_text("b\n")
    _git(repo, "add", "b.txt")
    _git(repo, "commit", "-q", "-m", "work")
    _git(repo, "checkout", "-q", "future")
    assert branches._working_base(str(repo)) == "future"
    assert facts._base_of(lambda args: subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True)) == "future"


def test_review_server_and_room_failures_and_the_panel_keep_no_rule_of_their_own():
    for rel in ("host-scripts/review-server", "host-scripts/room-failures", "rig-core/rigcore/panel/worktrees.py",
                "rig-core/rigcore/dispatcher/branches.py", "rig-core/rigcore/common/endfacts.py", "rig-core/rigcore/audit/taskfacts.py",
                "rig-core/rigcore/state/inputs.py"):
        text = open(os.path.join(ROOT, "devtools-stacks", *rel.split("/")), encoding="utf-8").read()
        assert "basebranch" in text, rel
        assert '("master", "main")' not in text and '("main", "master")' not in text and '"master", "main"' not in text, rel


def test_sk_run_deps_no_longer_picks_master_before_the_branch_the_tree_stands_on(tmp_path):
    import test_a_merge_that_adds_a_dependency_refreshes_the_canonical_vendor as refresh
    tree = refresh._tree(tmp_path)                                          # a library on master
    _git(tree, "checkout", "-q", "-b", "future")                            # the owner works on future; master is still there
    got = refresh._refresh(tmp_path, tree)
    assert got.returncode == 0, got.stderr                                  # it used to be denied: "stands on 'future', not on its base branch 'master'"
    assert len(refresh._calls(tmp_path)) == 1
    other = tmp_path / "second"
    other.mkdir()
    again = refresh._tree(other)
    (again / ".freellm").mkdir()
    (again / ".freellm" / "branch").write_text("master\n")
    _git(again, "checkout", "-q", "-b", "future")
    denied = refresh._refresh(other, again)
    assert denied.returncode == 2 and "not on its base branch 'master'" in denied.stderr    # the project's own declaration still binds


def test_the_gc_of_the_app_host_judges_a_tree_against_the_working_branch(tmp_path):
    repo = _repo(tmp_path, "p", "master", ("future",), "future")
    script = "source '%s' '' >/dev/null 2>&1; default_branch '%s'" % (os.path.join(APP_HOST, "sk-worktree"), repo)
    out = subprocess.run(conftest.bash_argv(script), capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == "future", out.stdout + out.stderr


def test_the_test_runners_without_a_branch_use_the_rule_and_do_not_name_a_projects_branch(tmp_path):
    for name, bad in (("proj-test", 'branch or "future"'), ("rig-test-env", 'branch or "main"')):
        text = open(os.path.join(APP_HOST, name), encoding="utf-8").read()
        assert "slotenv.working_branch(" in text and bad not in text, name
    import slotenv
    assert slotenv.working_branch(str(tmp_path / "nowhere")) == ""           # no repository: no answer, never a guessed name
    repo = _repo(tmp_path, "p", "master", ("future",), "future")
    old = os.environ.get("SK_LIB")
    os.environ["SK_LIB"] = APP_HOST                                          # the checkout's own sk-run-base.sh stands for /usr/local/lib
    try:
        assert slotenv.working_branch(str(repo)) == "future"
    finally:
        if old is None:
            os.environ.pop("SK_LIB", None)
        else:
            os.environ["SK_LIB"] = old


def test_the_library_is_installed_beside_sk_run_and_on_the_test_host():
    ship = open(os.path.join(ROOT, "rig", "rig-ship"), encoding="utf-8").read()
    assert "sk-run-base.sh sk-run-deps.sh" in ship and '"109": "rig-test-env sk-run-base.sh slotenv.py"' in ship
    sk_run = open(os.path.join(APP_HOST, "sk-run"), encoding="utf-8").read()
    assert "for sk_part in base tools deps" in sk_run
