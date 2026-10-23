"""rig-apphost-2026-10-23-a-merge-into-a-canonical-tree-reaches-its-mirror.

`devtools-stacks/app-host-scripts/mirror-sync` on a scratch tree + mirror pair (real git, the real hook it installs): a commit, a
fast-forward merge, a reset, a rebase and plain update-ref plumbing all reach the mirror; a reset keeps the overwritten tip; a tree
without a mirror gets one; a move no hook saw (made with hooks off, or on another host) is caught by the next plain run; the
mirror-only refs and a foreign reference-transaction hook are left alone.
"""
import os
import subprocess

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "mirror-sync")
SHIPPED_CONF = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "mirror-sync.conf")


class Rig:
    def __init__(self, tmp):
        self.root, self.mirrors = str(tmp / "Domains"), str(tmp / "srv-git")
        self.conf = str(tmp / "mirror-sync.conf")
        self.env = dict(os.environ, MIRROR_SYNC_ROOT=self.root, MIRROR_SYNC_MIRRORS=self.mirrors, MIRROR_SYNC_CONF=self.conf,
                        MIRROR_SYNC_BIN=SCRIPT, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.tree = os.path.join(self.root, "apps", "shop")
        os.makedirs(self.tree)
        with open(self.conf, "w") as fh:
            fh.write("# data\napps/shop  shop\n")
        self.git("init", "-q", "-b", "master")
        self.commit("one")

    def git(self, *args, tree=None, hooks=True, check=True):
        cmd = ["git", "-c", "safe.directory=*"] + ([] if hooks else ["-c", "core.hooksPath=/dev/null"]) + list(args)
        out = subprocess.run(cmd, cwd=tree or self.tree, env=self.env, capture_output=True, text=True)
        assert not check or out.returncode == 0, (args, out.stdout, out.stderr)
        return out.stdout.strip()

    def commit(self, name, **kw):
        with open(os.path.join(self.tree, name), "w") as fh:
            fh.write(name)
        self.git("add", name, **kw)
        self.git("commit", "-q", "-m", name, **kw)
        return self.git("rev-parse", "HEAD")

    def sync(self, *args):
        out = subprocess.run(["python3", SCRIPT] + list(args), env=self.env, capture_output=True, text=True)
        return out.returncode, out.stdout

    def mirror_ref(self, ref="refs/heads/master"):
        out = subprocess.run(["git", "-C", os.path.join(self.mirrors, "shop.git"), "rev-parse", "-q", "--verify", ref],
                             env=self.env, capture_output=True, text=True)
        return out.stdout.strip()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    code, out = r.sync()                                   # the first run: the mirror, its remote, the hook
    assert code == 0, out
    return r


def test_the_first_run_makes_the_mirror_its_remote_and_the_hook_and_replaces_the_old_post_commit(tmp_path):
    r = Rig(tmp_path)
    hooks = os.path.join(r.tree, ".git", "hooks")
    os.makedirs(hooks, exist_ok=True)
    with open(os.path.join(hooks, "post-commit"), "w") as fh:
        fh.write("#!/bin/bash\ngit push --quiet mirror --all 2>/dev/null || true\n")
    code, out = r.sync()
    assert code == 0 and "created the mirror" in out, out
    assert r.mirror_ref() == r.git("rev-parse", "master")
    assert r.git("config", "--get", "remote.mirror.url") == os.path.join(r.mirrors, "shop.git")
    assert os.access(os.path.join(hooks, "reference-transaction"), os.X_OK)
    assert not os.path.exists(os.path.join(hooks, "post-commit"))
    assert r.sync() == (0, "")                              # a second run has nothing to say


def test_a_commit_reaches_the_mirror(rig):
    sha = rig.commit("two")
    assert rig.mirror_ref() == sha


def test_a_fast_forward_merge_reaches_the_mirror(rig):
    rig.git("checkout", "-q", "-b", "op/x")
    sha = rig.commit("feature")
    rig.git("checkout", "-q", "master")
    assert rig.mirror_ref() != sha
    rig.git("merge", "--ff-only", "op/x")
    assert rig.mirror_ref() == sha == rig.git("rev-parse", "master")
    assert rig.mirror_ref("refs/heads/op/x") == sha         # the branch itself followed when it was made


def test_a_reset_reaches_the_mirror_and_the_overwritten_tip_is_kept(rig):
    first = rig.git("rev-parse", "HEAD")
    second = rig.commit("two")
    assert rig.mirror_ref() == second
    rig.git("reset", "-q", "--hard", first)
    assert rig.mirror_ref() == first
    kept = rig.git("for-each-ref", "--format=%(objectname)", "refs/overwritten", tree=os.path.join(rig.mirrors, "shop.git"))
    assert kept == second


def test_a_rebase_reaches_the_mirror(rig):
    rig.git("checkout", "-q", "-b", "op/y")
    rig.commit("side")
    rig.git("checkout", "-q", "master")
    rig.commit("main2")
    rig.git("checkout", "-q", "op/y")
    rig.git("rebase", "-q", "master")
    assert rig.mirror_ref("refs/heads/op/y") == rig.git("rev-parse", "op/y")


def test_plumbing_that_skips_the_porcelain_still_reaches_the_mirror(rig):
    """What a scratch worktree + update-ref (a panel commit) does: no commit hook in sight, only a ref moving."""
    tree = rig.git("rev-parse", "HEAD^{tree}")
    sha = rig.git("commit-tree", tree, "-p", "HEAD", "-m", "plumbing")
    rig.git("update-ref", "refs/heads/master", sha)
    assert rig.mirror_ref() == sha


def test_a_move_no_hook_saw_is_caught_by_the_next_plain_run(rig):
    """CT 109 over NFS (no /srv/git, no tool): hooks off here stands for it. `check` names it, the timer's run fixes it."""
    sha = rig.commit("blind", hooks=False)
    assert rig.mirror_ref() != sha
    code, out = rig.sync("check")
    assert code == 1 and "BEHIND heads/master" in out, out
    code, out = rig.sync()
    assert code == 0 and rig.mirror_ref() == sha
    assert rig.sync("check") == (0, "mirrors: all in step\n")


def test_a_tree_without_a_mirror_is_named_by_check_and_gets_one(tmp_path):
    r = Rig(tmp_path)
    code, out = r.sync("check")
    assert code == 1 and "NO MIRROR" in out, out
    assert r.sync()[0] == 0 and r.mirror_ref() == r.git("rev-parse", "master")


def test_refs_only_the_mirror_has_stay_and_a_foreign_hook_is_left_alone(tmp_path):
    r = Rig(tmp_path)
    hooks = os.path.join(r.tree, ".git", "hooks")
    os.makedirs(hooks, exist_ok=True)
    foreign = os.path.join(hooks, "reference-transaction")
    with open(foreign, "w") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod(foreign, 0o755)
    code, out = r.sync()
    assert code == 0 and "not ours" in out, out
    with open(foreign) as fh:
        assert fh.read() == "#!/bin/sh\nexit 0\n"
    sha = r.git("rev-parse", "HEAD")
    subprocess.run(["git", "-C", os.path.join(r.mirrors, "shop.git"), "update-ref", "refs/heads/operator-only", sha], check=True)
    r.commit("two", hooks=False)
    assert r.sync()[0] == 0
    assert r.mirror_ref("refs/heads/operator-only") == sha


def test_the_shipped_list_names_each_tree_once_with_its_own_mirror():
    rows = [line.split() for line in open(SHIPPED_CONF) if line.split("#")[0].strip() and not line.startswith("@carry")]
    assert "refs/rig/tasks" in open(SHIPPED_CONF).read(), "the timer carries the task store"
    assert all(len(row) == 2 for row in rows)
    assert len({r[0] for r in rows}) == len(rows) and len({r[1] for r in rows}) == len(rows)
    assert {"libs/@foundation", "components/vue-edit-form-inputs"} <= {r[0] for r in rows}


# ------------------------------------------------------------------------------------------------ the rig's own refs (bookkeeping design, step 2)


def _store_ref(rig, ref="refs/rig/tasks"):
    tree = rig.git("rev-parse", "HEAD^{tree}")
    sha = rig.git("commit-tree", tree, "-m", "store")
    rig.git("update-ref", ref, sha)
    return sha


def test_the_timer_carries_the_task_store_and_the_best_pins_but_the_hook_does_not(rig):
    store = _store_ref(rig)
    best = _store_ref(rig, "refs/rig/best/abc12345")
    assert rig.mirror_ref("refs/rig/tasks") == "" and rig.mirror_ref("refs/rig/best/abc12345") == "", "a store write pushed nothing"
    git_dir = os.path.join(rig.tree, ".git")
    assert rig.sync("--git-dir", git_dir)[0] == 0
    assert rig.mirror_ref("refs/rig/tasks") == "", "the hook's call is for branches and tags only"
    code, out = rig.sync("check")
    assert code == 1 and "BEHIND rig/tasks" in out, out
    assert rig.sync()[0] == 0
    assert rig.mirror_ref("refs/rig/tasks") == store and rig.mirror_ref("refs/rig/best/abc12345") == best
    assert rig.sync("check") == (0, "mirrors: all in step\n")


def test_a_store_write_does_not_wait_for_a_push(tmp_path):
    """The hook is limited to branches and tags: updating `refs/rig/tasks` returns at once even when a push would take seconds."""
    slow = tmp_path / "slow-mirror-sync"
    marker = tmp_path / "called"
    slow.write_text("#!/bin/sh\ntouch %s\nsleep 8\n" % marker)
    slow.chmod(0o755)
    r = Rig(tmp_path)
    r.env["MIRROR_SYNC_BIN"] = str(slow)
    assert r.sync()[0] == 0                                  # installs the hook that calls `slow`
    started = __import__("time").time()
    _store_ref(r)
    assert __import__("time").time() - started < 4
    assert not marker.exists(), "the hook ignored a refs/rig/ update"


def test_the_list_of_carried_refs_is_data(tmp_path):
    r = Rig(tmp_path)
    with open(r.conf, "a") as fh:
        fh.write("@carry refs/rig/tasks\n")
    assert r.sync()[0] == 0
    store, best = _store_ref(r), _store_ref(r, "refs/rig/best/x")
    assert r.sync()[0] == 0
    assert r.mirror_ref("refs/rig/tasks") == store and r.mirror_ref("refs/rig/best/x") == ""
    assert best


def test_a_rewritten_store_overwrites_the_mirror_and_keeps_the_old_tip(rig):
    first = _store_ref(rig)
    assert rig.sync()[0] == 0 and rig.mirror_ref("refs/rig/tasks") == first
    tree = rig.git("rev-parse", "HEAD^{tree}")
    second = rig.git("commit-tree", tree, "-m", "other root")
    rig.git("update-ref", "refs/rig/tasks", second)
    assert rig.sync()[0] == 0 and rig.mirror_ref("refs/rig/tasks") == second
    kept = rig.git("for-each-ref", "--format=%(objectname)", "refs/overwritten", tree=os.path.join(rig.mirrors, "shop.git"))
    assert kept == first
