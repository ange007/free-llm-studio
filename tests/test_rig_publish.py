"""`rig-publish` (devtools-stacks/app-host-scripts): GitHub gets the base branch and nothing else (bookkeeping design 2026-10-23, C9 / step 2).

A bare `git push origin` sends only the base once `setup` has set `remote.origin.push`; the rig's own refs (`refs/rig/tasks`) and the room
branches stay home; `rig-publish <project>` prints what it would send until `--yes`, and refuses `--mirror`, `--all`, `--tags` and a rig ref.
"""
import os
import subprocess

import pytest

import conftest

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
SCRIPT = os.path.join(APP_HOST, "rig-publish")


class Pub:
    def __init__(self, tmp):
        self.root = str(tmp / "Domains")
        self.tree = os.path.join(self.root, "apps", "shop")
        self.origin = str(tmp / "origin.git")
        self.conf = str(tmp / "mirror-sync.conf")
        self.env = dict(os.environ, RIG_PUBLISH_ROOT=self.root, MIRROR_SYNC_CONF=self.conf, SK_LIB=APP_HOST,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        os.makedirs(self.tree)
        with open(self.conf, "w") as fh:
            fh.write("# data\napps/shop  shop\n@carry refs/rig/tasks\n")
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True, env=self.env)
        self.git("init", "-q", "-b", "master")
        self.git("remote", "add", "origin", self.origin)
        (open(os.path.join(self.tree, "a"), "w")).write("a")
        self.git("add", "a")
        self.git("commit", "-q", "-m", "one")
        self.git("branch", "task/room-x")
        sha = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/rig/tasks", sha)
        self.git("tag", "v1")

    def git(self, *args, tree=None):
        out = subprocess.run(["git", "-c", "safe.directory=*", "-C", tree or self.tree] + list(args), env=self.env, capture_output=True, text=True)
        assert out.returncode == 0, (args, out.stderr)
        return out.stdout.strip()

    def origin_refs(self):
        return sorted(row.split()[1] for row in self.git("for-each-ref", "--format=%(objectname) %(refname)", tree=self.origin).splitlines())

    def run(self, *args):
        out = subprocess.run(["bash", SCRIPT] + list(args), env=self.env, capture_output=True, text=True)
        return out.returncode, out.stdout + out.stderr


@pytest.fixture
def pub(tmp_path):
    return Pub(tmp_path)


def test_setup_makes_a_bare_push_send_the_base_only(pub):
    code, out = pub.run("setup")
    assert code == 0 and "refs/heads/master:refs/heads/master" in out, out
    assert pub.git("config", "--get-all", "remote.origin.push") == "refs/heads/master:refs/heads/master"
    pub.git("push", "origin")
    assert pub.origin_refs() == ["refs/heads/master"], "no room branch, no tag, no refs/rig/"
    assert pub.run("setup")[1].strip().endswith("is already refs/heads/master:refs/heads/master")


def test_check_names_a_tree_whose_push_is_not_the_base_alone(pub):
    code, out = pub.run("check")
    assert code == 1 and "NOT SET" in out, out
    pub.run("setup")
    assert pub.run("check")[0] == 0
    pub.git("config", "--replace-all", "remote.origin.push", "refs/*:refs/*")
    assert pub.run("check")[0] == 1


def test_a_tree_without_an_origin_is_left_alone(pub):
    pub.git("remote", "remove", "origin")
    code, out = pub.run("setup")
    assert code == 0 and "no origin" in out, out


def test_publish_says_what_it_would_send_and_sends_nothing_without_yes(pub):
    code, out = pub.run("apps/shop")
    assert code == 0 and "would run" in out and "refs/heads/master:refs/heads/master" in out, out
    assert pub.origin_refs() == []


def test_publish_with_yes_sends_the_base_only(pub):
    code, out = pub.run("apps/shop", "--yes")
    assert code == 0, out
    assert pub.origin_refs() == ["refs/heads/master"]


@pytest.mark.parametrize("flag", ["--mirror", "--all", "--tags", "--prune", "--delete", "--force", "refs/rig/tasks:refs/rig/tasks", "refs/*:refs/*"])
def test_publish_refuses_what_would_send_more_than_the_base(pub, flag):
    code, out = pub.run("apps/shop", "--yes", flag)
    assert code != 0, out
    assert pub.origin_refs() == []
