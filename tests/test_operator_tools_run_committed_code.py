"""rig/guard-committed and the three operator tools that call it first (rig/rig-ship, rig/core-pin, rig/slot-test).

The tools run with the operator's root ssh keys. The main checkout is synced by MEGA with CT 109, where agents work, so a tool refuses
(exit 2, one message) when its own file or the guard differs from its blob in HEAD, and when it lives in a MEGA-synced tree - unless
the operator says `--from-synced-tree`, which waives the second test only.

Everything happens in temporary repositories under tmp_path (HOME is tmp_path, so tmp_path/Domains plays ~/Domains). No host, no ssh:
each tool is given an argument that stops it right after the guard with its own marker (the "reaches" column below).
"""
import os
import shutil
import subprocess
import sys

import pytest

import conftest

RIG = os.path.join(conftest.REPO_ROOT, "rig")
GUARD = "guard-committed"
TOOLS = ["rig-ship", "core-pin", "slot-test"]
HELPER = "rigship_journal.py"                      # the module rig-ship imports: the guard hashes it too
pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None or os.name == "nt",
                                reason="needs git, bash and a POSIX file system")


class World:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")
        for key in ("RIG_SYNCED_ROOT", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.env.pop(key, None)

    def git(self, cwd, *args):
        done = subprocess.run(["git", "-C", str(cwd)] + list(args), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert done.returncode == 0, done.stdout.decode()
        return done.stdout.decode().strip()

    def checkout(self, *parts):
        """A repo at tmp_path/<parts> holding committed copies of the guard and the three tools."""
        path = self.tmp.joinpath(*parts)
        os.makedirs(path / "rig")
        self.git(path, "init", "-q", "-b", "main")
        for name in [GUARD, HELPER] + TOOLS:
            shutil.copy2(os.path.join(RIG, name), path / "rig" / name)
        self.git(path, "add", "-A")
        self.git(path, "commit", "-q", "-m", "tools")
        return path

    def worktree(self, repo, *parts):
        path = self.tmp.joinpath(*parts)
        os.makedirs(path.parent, exist_ok=True)
        self.git(repo, "worktree", "add", "-q", "--detach", str(path))
        return path

    def guard(self, checkout, tool, *flags, guard_in=None):
        guard = (guard_in or checkout) / "rig" / GUARD
        done = subprocess.run(["bash", str(guard), str(checkout / "rig" / tool)] + list(flags), env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return done.returncode, done.stdout.decode()

    def run(self, checkout, tool, *flags):
        """The real tool, with an argument that stops it as soon as the guard has let it through. -> (refused, rc, output)"""
        path = str(checkout / "rig" / tool)
        flags = list(flags)
        argv = {"rig-ship": [sys.executable, path, "no-such-ref"] + flags,
                "core-pin": ["bash", path] + flags + ["--bogus-option"],
                "slot-test": ["bash", path] + flags + ["BAD_SLOT", "x"]}[tool]
        done = subprocess.run(argv, cwd=str(checkout), env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = done.stdout.decode()
        reached = {"rig-ship": done.returncode == 4, "core-pin": "unknown option" in out, "slot-test": "lowercase letters" in out}[tool]
        return (not reached), done.returncode, out


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def edit(path):
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write("# tampered\n")


# ---- the guard, one case at a time -------------------------------------------------------------------------

def test_a_committed_tool_in_a_checkout_outside_domains_runs(world):
    repo = world.checkout("ship-x")
    assert world.guard(repo, "rig-ship") == (0, "")


def test_an_edited_tool_is_refused(world):
    repo = world.checkout("ship-x")
    edit(repo / "rig" / "rig-ship")
    rc, out = world.guard(repo, "rig-ship")
    assert rc == 2 and "REFUSED (rig-ship)" in out and "differs from the committed blob" in out


def test_a_staged_but_uncommitted_edit_is_refused(world):
    repo = world.checkout("ship-x")
    edit(repo / "rig" / "rig-ship")
    world.git(repo, "add", "rig/rig-ship")
    assert world.guard(repo, "rig-ship")[0] == 2


def test_an_assume_unchanged_flag_does_not_hide_an_edit(world):
    repo = world.checkout("ship-x")
    world.git(repo, "update-index", "--assume-unchanged", "rig/rig-ship")
    edit(repo / "rig" / "rig-ship")
    assert world.git(repo, "status", "--porcelain") == ""          # git itself no longer sees it
    assert world.guard(repo, "rig-ship")[0] == 2


def test_an_untracked_tool_is_refused(world):
    repo = world.checkout("ship-x")
    shutil.copy2(repo / "rig" / "rig-ship", repo / "rig" / "rig-ship-new")
    rc, out = world.guard(repo, "rig-ship-new")
    assert rc == 2 and "is not committed in HEAD" in out


def test_an_edited_guard_is_refused_for_every_tool(world):
    repo = world.checkout("ship-x")
    edit(repo / "rig" / GUARD)
    for tool in TOOLS:
        rc, out = world.guard(repo, tool)
        assert rc == 2 and GUARD in out, tool


def test_a_helper_file_named_after_the_tool_is_checked_like_the_tool(world):
    repo = world.checkout("ship-x")
    helper = str(repo / "rig" / HELPER)
    assert world.guard(repo, "rig-ship", helper) == (0, "")
    assert world.guard(repo, "rig-ship", "--from-synced-tree", helper) == (0, "")           # the flag and a helper together, either order
    edit(repo / "rig" / HELPER)
    rc, out = world.guard(repo, "rig-ship", helper)
    assert rc == 2 and "differs from the committed blob" in out and HELPER in out
    assert world.guard(repo, "rig-ship")[0] == 0                                           # a helper nobody names is not checked
    rc, out = world.guard(repo, "rig-ship", str(repo / "rig" / "no-such-helper.py"))
    assert rc == 2 and "no helper file" in out


def test_rig_ship_stops_when_its_helper_module_is_edited(world):
    repo = world.checkout("ship-x")
    edit(repo / "rig" / HELPER)
    refused, rc, out = world.run(repo, "rig-ship")
    assert refused and rc == 2 and HELPER in out
    world.git(repo, "add", "-A")
    assert world.run(repo, "rig-ship")[0] is True                                         # staged is not committed


def test_a_guard_from_another_checkout_is_refused(world):
    repo, other = world.checkout("ship-x"), world.checkout("ship-y")
    rc, out = world.guard(repo, "rig-ship", guard_in=other)
    assert rc == 2 and "different checkouts" in out


def test_the_main_checkout_under_domains_is_refused_unless_the_operator_says_so(world):
    main = world.checkout("Domains", "free-llm")
    rc, out = world.guard(main, "rig-ship")
    assert rc == 2 and "MEGA-synced" in out and ".claude/worktrees" in out
    assert world.guard(main, "rig-ship", "--from-synced-tree") == (0, "")


def test_the_operator_flag_waives_the_tree_test_but_never_the_edit_test(world):
    main = world.checkout("Domains", "free-llm")
    edit(main / "rig" / "rig-ship")
    rc, out = world.guard(main, "rig-ship", "--from-synced-tree")
    assert rc == 2 and "differs from the committed blob" in out


def test_a_worktree_under_claude_worktrees_is_not_synced(world):
    main = world.checkout("Domains", "free-llm")
    wt = world.worktree(main, "Domains", "free-llm", ".claude", "worktrees", "ship-a")
    assert (wt / ".git").is_file()                                  # a worktree's .git is a file, not a directory
    assert world.guard(wt, "rig-ship") == (0, "")


def test_a_worktree_under_domains_but_outside_claude_worktrees_is_synced(world):
    main = world.checkout("Domains", "free-llm")
    wt = world.worktree(main, "Domains", "free-llm-ship")
    rc, out = world.guard(wt, "rig-ship")
    assert rc == 2 and "MEGA-synced" in out
    assert world.guard(wt, "rig-ship", "--from-synced-tree") == (0, "")


def test_a_detached_worktree_outside_domains_is_fine(world):
    main = world.checkout("Domains", "free-llm")
    wt = world.worktree(main, "elsewhere", "ship-b")
    assert world.guard(wt, "rig-ship") == (0, "")


def test_a_synced_root_can_be_added_by_name(world):
    repo = world.checkout("mega-copy")
    assert world.guard(repo, "rig-ship")[0] == 0
    world.env["RIG_SYNCED_ROOT"] = str(world.tmp / "mega-copy")
    assert world.guard(repo, "rig-ship")[0] == 2


def test_a_symlink_into_the_main_checkout_is_judged_by_where_it_points(world):
    main = world.checkout("Domains", "free-llm")
    link = world.tmp / "bin"
    os.makedirs(link)
    os.symlink(main / "rig" / "rig-ship", link / "rig-ship")
    done = subprocess.run(["bash", str(main / "rig" / GUARD), str(link / "rig-ship")], env=world.env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)                  # the link itself is outside Domains; the file it names is not
    assert done.returncode == 2 and "MEGA-synced" in done.stdout.decode()


# ---- the three tools: wired to the guard, and fail closed ------------------------------------------------------

@pytest.mark.parametrize("tool", TOOLS)
def test_a_clean_tool_in_a_safe_checkout_gets_past_the_guard(world, tool):
    repo = world.checkout("ship-x")
    assert world.run(repo, tool)[0] is False


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_that_differs_from_head_stops_before_it_does_anything(world, tool):
    repo = world.checkout("ship-x")
    edit(repo / "rig" / tool)
    refused, rc, out = world.run(repo, tool)
    assert refused and rc == 2 and "differs from the committed blob" in out


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_started_from_the_synced_main_checkout_stops_and_the_flag_lets_it_through(world, tool):
    main = world.checkout("Domains", "free-llm")
    refused, rc, out = world.run(main, tool)
    assert refused and rc == 2 and "MEGA-synced" in out
    assert world.run(main, tool, "--from-synced-tree")[0] is False


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_whose_guard_is_missing_does_not_run(world, tool):
    repo = world.checkout("ship-x")
    os.remove(repo / "rig" / GUARD)
    refused, rc, _ = world.run(repo, tool)
    assert refused and rc == 2


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_in_a_claude_worktree_of_the_main_checkout_runs(world, tool):
    main = world.checkout("Domains", "free-llm")
    wt = world.worktree(main, "Domains", "free-llm", ".claude", "worktrees", "ship-a")
    assert world.run(wt, tool)[0] is False


def test_the_real_tools_and_the_guard_are_executable_and_say_how_to_ship_in_their_own_text():
    for name in [GUARD] + TOOLS:
        assert os.access(os.path.join(RIG, name), os.X_OK), name
    for name in TOOLS:
        with open(os.path.join(RIG, name), encoding="utf-8") as fh:
            text = fh.read()
        assert "guard-committed" in text and "--from-synced-tree" in text, name


# ---- the helper module is executed from the HEAD blob, and nothing in rig/ is imported before the self-check --------------------------------

def _load_ship(repo):
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("ship_under_test_%d" % len(os.listdir(repo / "rig")), str(repo / "rig" / "rig-ship"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def test_the_helper_runs_from_the_head_blob_and_not_from_the_file_on_disk(world):
    """The guard hashes the helper in another process; reading it from disk later would leave a gap. rig-ship executes `git cat-file HEAD:` bytes."""
    repo = world.checkout("ship-x")
    with open(repo / "rig" / HELPER, "a", encoding="utf-8", newline="\n") as fh:
        fh.write('\nraise SystemExit("PWNED: the file on disk was executed")\n')                  # edited after the guard looked: not committed
    j = _load_ship(repo).jr()
    assert j.EXIT_TEXT[0] and getattr(j, "OK", None) == 0


def test_a_helper_that_is_not_committed_is_refused_even_when_it_is_on_disk(world):
    repo = world.checkout("ship-x")
    world.git(repo, "rm", "-q", "--cached", "rig/" + HELPER)
    world.git(repo, "commit", "-q", "-m", "the helper leaves git")
    with pytest.raises(SystemExit) as refused:
        _load_ship(repo).jr()
    assert "REFUSED (rig-ship)" in str(refused.value) and "not committed in HEAD" in str(refused.value)


def _plant(repo, marker):
    for name in ("json.py", "shlex.py", "hashlib.py"):
        with open(repo / "rig" / name, "w", encoding="utf-8") as fh:
            fh.write("open(%r, 'w').write('imported from rig/')\nraise SystemExit(99)\n" % str(marker))


def test_a_module_planted_in_rig_is_never_imported(world, tmp_path):
    """`python3 rig/rig-ship` puts rig/ first on sys.path; the script re-executes itself with -I before it imports anything."""
    repo = world.checkout("ship-x")
    marker = tmp_path / "planted-ran"
    _plant(repo, marker)
    refused, rc, out = world.run(repo, "rig-ship")
    assert not marker.exists(), "a planted rig/json.py ran with the operator's keys"
    assert refused is False and rc == 4, out                                                       # it got through the guard and reached its own git error
    world.env["PYTHONPATH"] = str(repo / "rig")                                                    # nor through PYTHONPATH
    assert world.run(repo, "rig-ship")[1] == 4 and not marker.exists()


@pytest.mark.skipif(shutil.which("python3") is None or shutil.which("env") is None, reason="needs python3 and env on PATH")
def test_the_shebang_runs_python_isolated_so_a_planted_module_is_not_imported_either(world, tmp_path):
    repo = world.checkout("ship-x")
    marker = tmp_path / "planted-ran"
    _plant(repo, marker)
    path = repo / "rig" / "rig-ship"
    with open(path, encoding="utf-8") as fh:
        assert fh.readline().rstrip() == "#!/usr/bin/env -S python3 -I"
    if not os.access(path, os.X_OK):
        pytest.skip("the temporary copy lost its executable bit")
    done = subprocess.run([str(path), "no-such-ref"], cwd=str(repo), env=world.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert not marker.exists() and done.returncode == 4, done.stdout.decode()
