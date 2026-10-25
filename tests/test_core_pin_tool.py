"""rig/core-pin: it writes core/ and core.pin from a core checkout, idempotently, and refuses what the design says it refuses.

Everything happens in temporary repositories (a bare origin, a core checkout, a rig repo); no host, no network. The tree it writes is
checked three ways: git's own `HEAD:core`, the tree of the core commit, and the plain-Python hash of the files on disk
(tests/coretree.py, the one tests/test_core_pin.py uses).
"""
import os
import re
import shutil
import stat
import subprocess

import pytest

import conftest
from coretree import tree_hash

TOOL = os.path.join(conftest.REPO_ROOT, "rig", "core-pin")
pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None or os.name == "nt",
                                reason="needs git, bash and a POSIX file system")


class World:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")
        self.env.pop("CORE_PIN_REPO", None)
        self.origin, self.core, self.rig = (str(tmp_path / n) for n in ("origin.git", "core", "rig"))
        self.git(".", "init", "-q", "--bare", "-b", "main", self.origin)
        self.git(".", "init", "-q", "-b", "main", self.core)
        self.git(self.core, "remote", "add", "origin", self.origin)
        self.git(".", "init", "-q", "-b", "main", self.rig)
        self.write(self.rig, "a.txt", "rig\n")
        self.commit(self.rig, "rig first")
        self.write(self.core, "litellm/tool", "#!/bin/sh\necho one\n", mode=0o755)
        self.write(self.core, "lib/a.py", "A = 1\n")
        self.write(self.core, "README.md", "core\n")
        self.first = self.commit(self.core, "core first")
        self.write(self.core, "README.md", "core two\n")
        os.remove(os.path.join(self.core, "lib", "a.py"))
        self.write(self.core, "docs/x.md", "doc\n")
        self.second = self.commit(self.core, "core second: drop lib/a.py")
        self.git(self.core, "push", "-q", "origin", "main")

    def git(self, cwd, *args):
        done = subprocess.run(["git", "-C", cwd] + list(args), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert done.returncode == 0, done.stdout.decode()
        return done.stdout.decode().strip()

    @staticmethod
    def write(repo, rel, text, mode=0o644):
        path = os.path.join(repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(path, mode)

    def commit(self, repo, message):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", message)
        return self.git(repo, "rev-parse", "HEAD")

    def pin(self, *args, extra_env=None):
        env = dict(self.env, CORE_PIN_REPO=self.core, **(extra_env or {}))
        done = subprocess.run(["bash", TOOL] + list(args), cwd=self.rig, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return done.returncode, done.stdout.decode()

    def head(self):
        return self.git(self.rig, "rev-parse", "HEAD")

    def pin_file(self):
        with open(os.path.join(self.rig, "core.pin"), encoding="utf-8") as fh:
            return dict(line.split(" ", 1) for line in fh.read().splitlines())


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_pinning_writes_core_and_core_pin_and_commits_them(world):
    rc, out = world.pin(world.first)
    assert rc == 0, out
    pin = world.pin_file()
    assert pin["commit"] == world.first and pin["subject"] == "core first"
    assert pin["tree"] == world.git(world.core, "rev-parse", world.first + "^{tree}") == world.git(world.rig, "rev-parse", "HEAD:core")
    assert tree_hash(os.path.join(world.rig, "core")) == pin["tree"]              # the plain-Python hash agrees with git's
    assert world.git(world.rig, "log", "-1", "--format=%s") == "core: pin %s" % world.first[:8]
    assert world.git(world.rig, "status", "--porcelain") == ""
    assert os.stat(os.path.join(world.rig, "core", "litellm", "tool")).st_mode & stat.S_IXUSR
    assert re.fullmatch(r"commit [0-9a-f]{40}\ntree [0-9a-f]{40}\nsubject .*\n", open(os.path.join(world.rig, "core.pin"), encoding="utf-8").read())


def test_pinning_the_same_commit_again_changes_nothing(world):
    world.pin(world.first)
    head = world.head()
    rc, out = world.pin(world.first)
    assert rc == 0 and "already pinned" in out and world.head() == head
    rc, out = world.pin("main")                        # a branch name resolves to the same commit it names
    assert rc == 0 and world.head() != head
    rc, out = world.pin(world.second)
    assert rc == 0 and "already pinned" in world.pin(world.second)[1]


def test_a_re_pin_replaces_core_and_lists_the_core_commits_since_the_last_pin(world):
    world.pin(world.first)
    assert os.path.exists(os.path.join(world.rig, "core", "lib", "a.py"))
    rc, out = world.pin(world.second)
    assert rc == 0, out
    assert not os.path.exists(os.path.join(world.rig, "core", "lib"))                # a file the core dropped is gone
    assert open(os.path.join(world.rig, "core", "README.md"), encoding="utf-8").read() == "core two\n"
    assert tree_hash(os.path.join(world.rig, "core")) == world.pin_file()["tree"] == world.git(world.rig, "rev-parse", "HEAD:core")
    body = world.git(world.rig, "log", "-1", "--format=%B")
    assert "core: pin %s" % world.second[:8] in body and "core second: drop lib/a.py" in body and "core first" not in body
    assert world.git(world.rig, "status", "--porcelain") == ""


def test_stray_files_in_core_are_replaced_not_kept(world):
    world.pin(world.first)
    world.write(world.rig, "core/stray.txt", "left over\n")
    os.makedirs(os.path.join(world.rig, "core", "__pycache__"))
    rc, out = world.pin(world.second)
    assert rc == 0 and not os.path.exists(os.path.join(world.rig, "core", "stray.txt")), out
    assert tree_hash(os.path.join(world.rig, "core")) == world.pin_file()["tree"]


def test_a_commit_that_is_not_on_core_main_is_refused_unless_allowed(world):
    world.git(world.core, "checkout", "-q", "-b", "dev")
    world.write(world.core, "litellm/new-tool", "x\n")
    dev = world.commit(world.core, "core dev: not merged")
    head = world.head()
    rc, out = world.pin(dev)
    assert rc == 1 and "not on origin/main" in out and world.head() == head and not os.path.exists(os.path.join(world.rig, "core"))
    rc, out = world.pin("dev")
    assert rc == 1 and world.head() == head
    rc, out = world.pin(dev, "--allow-unmerged")
    assert rc == 0, out
    assert os.path.exists(os.path.join(world.rig, "core", "litellm", "new-tool")) and world.pin_file()["commit"] == dev


def test_an_unknown_ref_and_a_missing_core_checkout_are_refused(world):
    rc, out = world.pin("no-such-branch")
    assert rc == 1 and "not a commit" in out
    rc, out = world.pin(world.first, "--core", str(world.tmp / "nowhere"))
    assert rc == 1 and "no core checkout" in out
    assert world.pin()[0] == 2 and world.pin("a", "b")[0] == 2


def test_uncommitted_changes_in_the_rig_checkout_stop_a_pin(world):
    world.write(world.rig, "a.txt", "edited\n")
    head = world.head()
    rc, out = world.pin(world.first)
    assert rc == 1 and "uncommitted" in out and world.head() == head and not os.path.exists(os.path.join(world.rig, "core"))


def test_a_dry_run_says_what_would_change_and_writes_nothing(world):
    head = world.head()
    rc, out = world.pin(world.first, "--dry-run")
    assert rc == 0 and world.first in out and "core first" in out and "file" in out
    assert world.head() == head and not os.path.exists(os.path.join(world.rig, "core")) and not os.path.exists(os.path.join(world.rig, "core.pin"))
    world.pin(world.first)
    rc, out = world.pin(world.second, "--dry-run")
    assert rc == 0 and "core second: drop lib/a.py" in out and world.pin_file()["commit"] == world.first


def test_a_rehearsal_builds_a_dangling_commit_and_hands_it_to_rig_ship_without_touching_anything(world):
    stub = world.tmp / "rig-ship-stub"
    stub.write_text('#!/bin/sh\necho "STUB $2 $3 $4"\ngit -C "$PWD" cat-file -e "$1:core/litellm/tool" || exit 9\n'
                    'git -C "$PWD" show "$1:core.pin" | head -n 1\ngit -C "$PWD" cat-file -e "$1:a.txt" || exit 8\nexit 7\n', encoding="utf-8")
    stub.chmod(0o755)
    head, branches = world.head(), world.git(world.rig, "branch", "--list")
    rc, out = world.pin(world.first, "--rehearse", "--from", "main", extra_env={"CORE_PIN_RIG_SHIP": str(stub)})
    assert rc == 7, out                                                                    # rig-ship's own exit code comes through
    assert "STUB --from main --dry-run" in out and "commit %s" % world.first in out
    assert world.head() == head and world.git(world.rig, "branch", "--list") == branches
    assert world.git(world.rig, "status", "--porcelain") == "" and not os.path.exists(os.path.join(world.rig, "core"))


def _with_goldens(world, exit_code):
    """The rig repo holds the golden test (so core-pin checks it) and a stub slot-test that logs its arguments and exits `exit_code`."""
    world.write(world.rig, "tests/test_model_plan_golden.py", "# the golden test\n")
    world.commit(world.rig, "rig: the golden test")
    log = world.tmp / "slot-test.log"
    stub = world.tmp / "slot-test-stub"
    stub.write_text('#!/bin/sh\necho "$@" >> "%s"\necho "narrow run: 1s, exit %d"\necho "FAILED tests/test_model_plan_golden.py::x"\nexit %d\n' % (log, exit_code, exit_code),
                    encoding="utf-8")
    stub.chmod(0o755)
    return {"CORE_PIN_SLOT_TEST": str(stub)}, log


def test_a_pin_whose_goldens_are_red_is_refused_and_rolled_back(world):
    env, log = _with_goldens(world, 1)
    head = world.head()
    rc, out = world.pin(world.first, extra_env=env)
    assert rc == 1 and "REFUSED" in out and "re-record" in out and "--no-goldens" in out and "--golden-update" in out, out
    assert world.head() == head and world.git(world.rig, "status", "--porcelain") == "" and not os.path.exists(os.path.join(world.rig, "core"))
    assert not os.path.exists(os.path.join(world.rig, "core.pin"))
    assert "tests/test_model_plan_golden.py -k planner_says_and_writes" in log.read_text()


def test_a_pin_whose_goldens_are_green_is_made(world):
    env, log = _with_goldens(world, 0)
    rc, out = world.pin(world.first, extra_env=env)
    assert rc == 0 and "goldens are green" in out and world.pin_file()["commit"] == world.first, out
    assert log.read_text().count("\n") == 1


def test_no_goldens_pins_without_the_check_and_says_so(world):
    env, log = _with_goldens(world, 1)
    rc, out = world.pin(world.first, "--no-goldens", extra_env=env)
    assert rc == 0 and "NOT checked" in out and world.pin_file()["commit"] == world.first, out
    assert not log.exists()


def test_a_rig_without_the_golden_test_is_pinned_without_a_check(world):
    stub = world.tmp / "never-run"
    stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    stub.chmod(0o755)
    rc, out = world.pin(world.first, extra_env={"CORE_PIN_SLOT_TEST": str(stub)})
    assert rc == 0 and "goldens" not in out, out
