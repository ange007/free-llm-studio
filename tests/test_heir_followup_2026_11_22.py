"""Re-review findings for 98e2b98a / 2e3f0e4f: real git, real bash.

3. `release_heir_tree` removes the dropped heir's tree in the spelling git lists it, with the repository spelling that goes with it (CT 109 has both
   `/opt/data/projects/.worktrees/...` and `/workspace/.worktrees/...`; git 2.34 on a bind mount refuses any other pairing). `_drop_heir` says whether it
   succeeded, and the predecessor is put back only then.
4. A LIVE hold that was set because another tree held the branch ends when the branch is free (`hold_ready`, one git call, only for such holds);
   any other hold is TTL-only; a `git worktree list` that cannot be read is not "free".
7. A branch delay that cannot be written to `handover-branches.json` is kept in this process.

The bind mount is modelled by a `git` shim first on PATH that applies the rule measured on CT 109 to `worktree remove` and execs the real git otherwise:
the repository given with `-C` and the path to remove must stand under the same root (`<root>/<project>` and `<root>/.worktrees/...`). A plain symlink does not
reproduce it (git resolves symlinks), a bind mount does.
"""
import os
import stat
import subprocess

import conftest
import pytest
from rigcore.common import handover_hold as hold
from test_an_heir_stands_on_the_branch_2026_11_22 import NOW, _handover, _second_room_holds_the_branch
from test_ceiling_handover_keeps_one_branch import _base_row, _env, _git, _init_project, _p, _real_bash, _scratch, _wire_common

SHIM = """#!/usr/bin/env python3
import os, sys
argv = sys.argv[1:]
if "worktree" in argv and "remove" in argv and "-C" in argv:
    repo = argv[argv.index("-C") + 1].rstrip("/")
    path = argv[-1].rstrip("/")
    if "/.worktrees/" in path and os.path.dirname(repo) != path.split("/.worktrees/")[0]:
        sys.stderr.write("fatal: validation failed, cannot remove working tree: '%s' does not point back to '%s'\\n" % (path, repo))
        sys.exit(128)
os.execv("/usr/bin/git", ["git"] + argv)
"""


def _bind_like_bash(tmp_path):
    """The canvas bash stand-in whose `git` follows the bind-mount rule above."""
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "git").write_text(SHIM, encoding="utf-8")
    (shim / "git").chmod((shim / "git").stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, PATH=str(shim) + os.pathsep + os.environ["PATH"])

    def bash(body):
        got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True, timeout=body.get("timeout") or 60, env=env)
        return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}
    return bash


def _two_spellings(tmp_path):
    """CANON_ROOT (`projects`) holds the repository; CANVAS_PROJECT_ROOT (`canvas`, the `/workspace` of the canvas) holds the same repository under its own name."""
    project = "demo-proj"
    repo = _init_project(tmp_path / "projects", project)
    (tmp_path / "canvas").mkdir()
    os.symlink(str(repo), str(tmp_path / "canvas" / project))
    _git(repo, "branch", "task/held")
    return project, repo


def _heir_tree(tmp_path, project, spelling):
    home = tmp_path / spelling / ".worktrees" / "heir-1" / project
    _git(tmp_path / spelling / project, "worktree", "add", "-q", "-b", "openhands/heir-1", str(home), "task/held")
    return home


def _bridge(tmp_path):
    module, router = conftest.load_bridge(tmp_path, env={"CANON_ROOT": _p(tmp_path / "projects"), "CANVAS_PROJECT_ROOT": _p(tmp_path / "canvas")})
    router.routes["oh_post:/bash/execute_bash_command"] = _bind_like_bash(tmp_path)
    return module, router


@pytest.mark.parametrize("spelling", ["canvas", "projects"])
def test_the_heirs_tree_is_released_in_the_spelling_git_lists_it(tmp_path, spelling):
    project, repo = _two_spellings(tmp_path)
    home = _heir_tree(tmp_path, project, spelling)
    module, _router = _bridge(tmp_path)
    assert str(home) in _git(repo, "worktree", "list", "--porcelain")
    assert _handover(module)["release_heir_tree"](_p(home), [project]) is True
    assert str(home) not in _git(repo, "worktree", "list", "--porcelain"), "the heir's registration is gone from git's own list"
    _git(repo, "worktree", "add", "-q", str(tmp_path / "back" / project), "task/held")      # and the branch is free for the predecessor again


def test_a_tree_that_cannot_be_removed_is_not_reported_released(tmp_path):
    project, repo = _two_spellings(tmp_path)
    home = _heir_tree(tmp_path, project, "canvas")
    module, router = _bridge(tmp_path)
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: _real_bash(dict(body, command=body["command"].replace("worktree remove", "worktree list")))
    assert _handover(module)["release_heir_tree"](_p(home), [project]) is False, "still registered: not released"
    assert str(home) in _git(repo, "worktree", "list", "--porcelain")


def test_an_unreadable_listing_is_not_a_release(tmp_path):
    project, _repo = _two_spellings(tmp_path)
    module, router = _bridge(tmp_path)

    def down(body):
        raise TimeoutError("canvas down")
    router.routes["oh_post:/bash/execute_bash_command"] = down
    assert _handover(module)["release_heir_tree"](_p(tmp_path / "canvas" / ".worktrees" / "heir-1" / project), [project]) is False


def _read_back_times_out(tmp_path, monkeypatch, released):
    """The switch-failed path (the checkout landed, the read-back timed out), with the heir's tree release answering `released`."""
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-a03a0ba6", "heir-1"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, heir_id)
    heir_home = _p(scratch["heir_native_path"])

    def bash(body):
        if "branch --show-current" in body["command"] and heir_home in body["command"]:
            raise TimeoutError("read-back timed out")
        return _real_bash(body)

    router.routes["oh_post:/bash/execute_bash_command"] = bash
    glob = _handover(module)
    calls, logged = [], []
    monkeypatch.setitem(glob, "release_heir_tree", lambda home, projects: calls.append("release") or released)
    monkeypatch.setitem(glob, "_put_back", lambda *a: calls.append("put_back") or True)
    monkeypatch.setattr(glob["_common"], "log", lambda *a: logged.append(" ".join(str(x) for x in a)))
    monkeypatch.setattr(module.requests, "delete", lambda url, **kw: None)
    module.start_conversation = lambda *a, **kw: {"id": heir_id}
    module.resume_or_push = lambda c, restore=False: True
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    module.save_goal(cid, _base_row(scratch))
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    return calls, logged


def test_the_predecessor_is_put_back_once_the_heirs_tree_is_released(tmp_path, monkeypatch):
    calls, _logged = _read_back_times_out(tmp_path, monkeypatch, True)
    assert calls == ["release", "put_back"]


def test_the_predecessor_is_not_put_back_over_a_branch_the_heirs_tree_still_holds(tmp_path, monkeypatch):
    calls, logged = _read_back_times_out(tmp_path, monkeypatch, False)
    assert calls == ["release"], "the put-back would be refused 'held by another tree': it is not tried"
    assert len([line for line in logged if "still holds" in line]) == 1, logged


# ------------------------------------------------------------------ 4. the holder-hold has an exit

BRANCH_WHY = "лишилась на openhands/x: fatal: 'task/demo-proj-fix-thing-aaaa1111' is already used by worktree at '/x/second-room-root/demo-proj'"


def _live_hold(module, scratch, kind, why):
    branch = scratch["branch"]
    hold.branch_update(module.SNAP_DIR, branch, lambda rec: rec.update(
        handover_hold={"kind": kind, "branch": branch, "why": why, "since": NOW, "n": 2},
        handover_fails=[{"at": NOW, "kind": kind, "branch": branch, "why": why}] * 2))
    return branch


def _predecessor(tmp_path, second_room):
    scratch = _scratch(tmp_path)
    if second_room:
        _second_room_holds_the_branch(tmp_path, scratch)
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    cid = "predecessor-a03a0ba6"
    _wire_common(module, router, scratch, cid, "heir-x")
    module.save_goal(cid, _base_row(scratch))
    return module, router, scratch, cid


def test_a_live_hold_about_a_holder_ends_when_the_branch_is_free(tmp_path):
    module, _router, scratch, cid = _predecessor(tmp_path, second_room=False)
    branch = _live_hold(module, scratch, "handover_switch_failed", BRANCH_WHY)
    assert _handover(module)["hold_ready"](module.recall_goal(cid), NOW + 60, cid=cid)[1] != "held"
    assert "handover_hold" not in hold.branch_record(module.SNAP_DIR, branch)


def test_a_live_hold_about_a_holder_stays_while_the_holder_is_there(tmp_path):
    module, _router, scratch, cid = _predecessor(tmp_path, second_room=True)
    branch = _live_hold(module, scratch, "handover_switch_failed", BRANCH_WHY)
    assert _handover(module)["hold_ready"](module.recall_goal(cid), NOW + 60, cid=cid) == (False, "held")
    assert hold.branch_record(module.SNAP_DIR, branch)["handover_hold"]


def test_a_release_failed_hold_is_ttl_only_even_when_the_branch_is_free(tmp_path):
    module, router, scratch, cid = _predecessor(tmp_path, second_room=False)
    branch = _live_hold(module, scratch, "handover_release_failed", "task/x")
    asked = []
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: asked.append(body["command"]) or _real_bash(body)
    assert _handover(module)["hold_ready"](module.recall_goal(cid), NOW + 60, cid=cid) == (False, "held")
    assert not [c for c in asked if "worktree list" in c], "no git call for a hold that is not about a holder"
    assert hold.branch_record(module.SNAP_DIR, branch)["handover_hold"]
    assert _handover(module)["hold_ready"](module.recall_goal(cid), NOW + hold.BRANCH_HOLD_SECONDS + 1, cid=cid)[0] is True


def test_an_unreadable_worktree_list_is_not_a_free_branch(tmp_path, monkeypatch):
    module, router, scratch, cid = _predecessor(tmp_path, second_room=True)
    branch = scratch["branch"]
    monkeypatch.setattr(module.time, "time", lambda: NOW)
    glob = _handover(module)
    row = module.recall_goal(cid)
    for _ in range(2):
        assert glob["_held_by_another_room"](cid, row, [scratch["project"]], branch) is True
    before = hold.held_streak(hold.branch_record(module.SNAP_DIR, branch), branch)
    assert before == 2

    def down(body):
        raise TimeoutError("canvas down")
    router.routes["oh_post:/bash/execute_bash_command"] = down
    assert glob["_held_by_another_room"](cid, row, [scratch["project"]], branch) is False
    assert hold.held_streak(hold.branch_record(module.SNAP_DIR, branch), branch) == before, "the streak is not reset by an unreadable list"
    assert glob["_branch_holder"](cid, row, [scratch["project"]], branch)[2] is False
    hold.branch_update(module.SNAP_DIR, branch, lambda rec: rec.update(
        handover_hold={"kind": "handover_switch_failed", "branch": branch, "why": BRANCH_WHY, "since": NOW, "n": 2}))
    assert glob["hold_ready"](row, NOW + 60, cid=cid) == (False, "held"), "an unreadable list lifts no hold"


# ------------------------------------------------------------------ 7. a delay that cannot be written is kept here

def test_a_delay_the_store_cannot_keep_is_kept_in_this_process(tmp_path, monkeypatch):
    module, _router, scratch, cid = _predecessor(tmp_path, second_room=True)
    os.makedirs(os.path.join(str(module.SNAP_DIR), hold.BRANCH_FILE), exist_ok=True)      # the store is a directory: it cannot be written
    glob = _handover(module)
    glob["_HELD_LOCAL"].clear()
    said = []
    monkeypatch.setitem(glob, "_handover_warn", lambda *a, **kw: said.append(a[1]))
    row = module.recall_goal(cid)
    branch = scratch["branch"]
    assert glob["_held_by_another_room"](cid, row, [scratch["project"]], branch) is True
    assert hold.branch_record(module.SNAP_DIR, branch) == {}, "nothing could be written"
    at = glob["_HELD_LOCAL"][branch][0]
    assert glob["hold_ready"](row, at + 30, cid=cid) == (False, "wait"), "no retry (canvas call, journal line) on the next pass"
    assert glob["hold_ready"](row, at + hold.RETRY_SECONDS + 1, cid=cid)[0] is True
    for _ in range(hold.BRANCH_HELD_NOTICE_AFTER + 2):
        glob["_held_by_another_room"](cid, row, [scratch["project"]], branch)
    assert said == [hold.BRANCH_HELD], "the third delay is said once, from the local streak"
