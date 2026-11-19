"""The rig's own base branch is `future` (the development line, branch model 2026-11-19; before that `installed`), so the merge gate
compares a rig branch with the line it lands on and not with the stale `main`.

`rigcore.git.base_branch_cmd` picks a project's base from `.freellm/branch` in its main tree, else the branch that tree has checked out,
else master/main. This repository had no `.freellm/branch`, its checkout is detached or on `main`, and `main` is far behind the line:
the gate diffed a rig branch against `main`, so a branch that edited the pinned `core/` looked like one that also added it, and the
core.pin guard never refused. The file holds the branch name on its first line, as every other project's does.
"""
import os
import shutil
import subprocess

import pytest

import conftest
from rigcore import git as _git
from rigcore.merge import policy

pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None or os.name == "nt",
                                reason="needs git, bash and a POSIX file system")
FILE = os.path.join(conftest.REPO_ROOT, ".freellm", "branch")


def test_the_repository_names_future_as_its_base_branch():
    with open(FILE, "rb") as fh:
        raw = fh.read()
    assert raw == b"future\n", "one line, the branch name, LF: what base_branch_cmd reads with head -n1"


class Rig:
    """A repo like the rig's: `main` is behind `future`; `future` pins core/; task/x edits core/ and leaves core.pin alone."""

    def __init__(self, tmp_path):
        self.root = tmp_path / "projects"
        self.path = str(self.root / "rig")
        os.makedirs(self.path)
        self.env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")
        self.git("init", "-q", "-b", "main")
        self.commit("notes.md", "old\n")
        self.git("checkout", "-q", "-b", "future")
        self.commit("core/a.py", "A = 1\n")
        self.commit("core.pin", "commit %s\ntree %s\nsubject pin\n" % ("1" * 40, "2" * 40))
        self.git("checkout", "-q", "-b", "task/x")
        self.commit("core/a.py", "A = 2\n")
        self.git("checkout", "-q", "main")

    def git(self, *args):
        done = subprocess.run(["git", "-C", self.path] + list(args), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert done.returncode == 0, done.stdout.decode()
        return done.stdout.decode().strip()

    def commit(self, name, text):
        full = os.path.join(self.path, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", name)

    def pin_the_base(self):
        os.makedirs(os.path.join(self.path, ".freellm"), exist_ok=True)
        shutil.copyfile(FILE, os.path.join(self.path, ".freellm", "branch"))        # the very file this repository carries

    def base(self):
        out = subprocess.run(["bash", "-c", _git.base_branch_cmd(self.path) + 'echo "BASE:$BASE"'], env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()
        return [line.split(":", 1)[1] for line in out.splitlines() if line.startswith("BASE:")][0]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def test_without_the_file_the_base_is_the_stale_main_and_with_it_future(rig):
    assert rig.base() == "main"
    rig.git("checkout", "-q", "--detach", "future")                              # CT 109's checkout is detached
    assert rig.base() == "main"
    rig.pin_the_base()
    assert rig.base() == "future"
    rig.git("checkout", "-q", "main")
    assert rig.base() == "future"                                                # whatever the main tree has checked out


def test_the_gate_judges_a_rig_branch_against_future_and_so_refuses_core_edited_without_the_pin(rig, monkeypatch):
    monkeypatch.setattr(policy._config, "CANVAS_PROJECT_ROOT", str(rig.root))

    def post(path, body):
        got = subprocess.run(["bash", "-c", body["command"]], env=rig.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return {"stdout": got.stdout.decode(), "exit_code": got.returncode}

    monkeypatch.setattr(policy._canvas, "oh_post", post)
    # against main the branch adds core/ and core.pin together (the first pin): the diff half of the guard has nothing to refuse
    assert _git.base_branch_name("rig") == "main"
    assert policy.core_pin_problem([("A", "core/a.py"), ("A", "core.pin")], False) == ""
    rig.pin_the_base()
    assert _git.base_branch_name("rig") == "future"            # what the gate's own probe resolves for the rig now
    ok, why = policy.core_pin_gate(["rig"], "task/x")
    assert ok is False and why == "rig: " + policy._i18n.t("merge.core_pin_unpinned", files="core/a.py")
