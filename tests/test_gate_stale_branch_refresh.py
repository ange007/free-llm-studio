"""A branch that went stale gets the base's repairs: the base is merged into it, once, only when clean, never into a room that is working.

Room 3f81a39d (kontrl-e2e-61 s0): its branch (cut 10-12) still held `tests/Unit/Tariff/BenefitsFieldTest.php` with a syntax error the base had
repaired on 10-17; the check died loading it for six days and the room may not edit a file outside its FILES (`gate.basered` tells that case from
a base that is still red: `same_on_base` False). `gate.refresh` merges the base head into the task branch in the room's own tree. The merge itself
is tested on REAL git repositories (a canonical repo, a task branch in a worktree); the gate flow around it is stubbed at the module boundary.
"""
import importlib
import os
import subprocess

import pytest

import conftest  # noqa: F401
import test_stage_check_gate as G
from test_gate_base_red_parks_the_task import ASSERT, PARSE, TASK, Wired
from rigcore.common import cause

BROKEN, FIXED = "<?php broken(\n", "<?php fixed();\n"
OUTSIDE = "tests/Unit/Tariff/BenefitsFieldTest.php"


def git(where, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where)] + list(args), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def put(where, path, text, message):
    full = os.path.join(str(where), path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as handle:
        handle.write(text)
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path):
    """canon (master) + a worktree on task/x cut early: the branch changed app/own.php, the base then repaired the outside file."""
    canon, tree = tmp_path / "vicus", tmp_path / "trees" / "vicus"
    canon.mkdir()
    git(canon, "init", "-q", "-b", "master")
    put(canon, OUTSIDE, BROKEN, "base: the broken test")
    put(canon, "app/own.php", "<?php v1;\n", "base: own")
    git(canon, "worktree", "add", "-q", "-b", "task/x", str(tree))
    put(tree, "app/own.php", "<?php v2;\n", "room: its own change")
    put(canon, OUTSIDE, FIXED, "base: repaired")
    return canon, tree


class Rig:
    """The refresh module wired to a real repository: bash runs locally, the room is idle until `status` says otherwise."""

    def __init__(self, bridge, monkeypatch, repo, cid="rf-1"):
        self.canon, self.tree = repo
        self.refresh = importlib.import_module("rigcore.gate.refresh")
        self.records = importlib.import_module("rigcore.records")
        self.cid, self.status, self.ran, self.notes = cid, "paused", [], []
        self.records.save_goal(cid, {"objective": "x", "projects": ["vicus"], "branch": "task/x", "task": TASK, "worktree": "/workspace/.worktrees/" + cid})
        monkeypatch.setattr(self.refresh._git, "branch_head", lambda c, p: git(self.canon, "rev-parse", "master" if c is None else "task/x"))
        monkeypatch.setattr(self.refresh._records, "task_root", lambda c, p: str(self.tree))
        monkeypatch.setattr(self.refresh._records, "project_on_host", lambda p: str(self.canon))
        monkeypatch.setattr(self.refresh._canvas, "conversation_status", lambda c: self.status)
        monkeypatch.setattr(self.refresh._canvas, "oh_post", self.bash)
        monkeypatch.setattr(self.refresh._notify, "card_note", lambda c, text, keyboard=None: self.notes.append(text))

    def bash(self, path, body):
        self.ran.append(body["command"])
        done = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True)
        return {"stdout": done.stdout, "stderr": done.stderr}

    @property
    def row(self):
        return self.records.recall_goal(self.cid)

    def go(self, **kw):
        return self.refresh.refresh_branch(self.cid, self.row, {"file": OUTSIDE, "line": 96}, **kw)


def test_a_clean_base_is_merged_into_the_branch_and_the_history_stays(bridge, monkeypatch, repo):
    rig = Rig(bridge, monkeypatch, repo)
    before = git(rig.tree, "rev-parse", "HEAD")
    got = rig.go()
    assert got["state"] == "merged" and got["head"] == git(rig.tree, "rev-parse", "HEAD") and got["head"] != before
    assert open(os.path.join(str(rig.tree), OUTSIDE)).read() == FIXED, "the base's repair is in the room's tree"
    assert open(os.path.join(str(rig.tree), "app/own.php")).read() == "<?php v2;\n", "the room's own work is kept"
    assert git(rig.tree, "rev-parse", before) == before and git(rig.tree, "merge-base", "--is-ancestor", before, "HEAD") == ""
    assert git(rig.tree, "status", "--porcelain") == ""
    assert rig.row["base_refresh"]["state"] == "merged" and len(rig.notes) == 1 and OUTSIDE in rig.notes[0]
    again = rig.go()
    assert again["state"] == "merged" and len(rig.ran) == 1 and len(rig.notes) == 1, "one attempt per (base head, branch head), told once"


def test_a_conflict_is_aborted_not_left_half_merged_and_names_the_files(bridge, monkeypatch, repo):
    canon, tree = repo
    put(canon, "app/own.php", "<?php v3;\n", "base: touched the room's file too")
    rig = Rig(bridge, monkeypatch, repo)
    before = git(tree, "rev-parse", "HEAD")
    got = rig.go()
    assert got["state"] == "conflict" and got["files"] == ["app/own.php"]
    assert git(tree, "rev-parse", "HEAD") == before and git(tree, "status", "--porcelain") == ""
    assert not os.path.exists(git(tree, "rev-parse", "--path-format=absolute", "--git-path", "MERGE_HEAD")), "no half-merge"
    assert open(os.path.join(str(tree), "app/own.php")).read() == "<?php v2;\n"
    assert len(rig.notes) == 1 and "app/own.php" in rig.notes[0]
    assert rig.go()["state"] == "conflict" and len(rig.ran) == 1, "asked once for the same heads"
    row = dict(rig.row, check_cmd="php artisan test x", check_green=False, check_head=before, check_line="red", check_excerpt="boom")
    reasons = cause.red_gate_reason(row)
    assert [r[0] for r in reasons] == ["check", "base"] and "app/own.php" in reasons[1][1] and reasons[1][2] == "app/own.php"
    note = importlib.import_module("rigcore.review.redgate").red_gate_note(reasons)
    assert "app/own.php" in note and "reconcile" in note
    assert [r[0] for r in cause.red_gate_reason(dict(row, check_head="other"))] == ["check"], "a head that moved on is not the one that conflicted"


def test_a_reconcile_round_starts_from_the_merge_the_rig_made_and_ends_with_a_clean_merge_tree(bridge, monkeypatch, repo):
    """rig-merge-2026-10-24: the room may not `git merge`, and editing its own side never clears a three-way conflict. The rig starts
    `git merge --no-commit` in the room's tree; the rig's commit makes the merge commit only when no marker is left."""
    canon, tree = repo
    put(canon, "app/own.php", "<?php v3;\n", "base: touched the room's file too")
    rig = Rig(bridge, monkeypatch, repo)
    git_mod = importlib.import_module("rigcore.git")
    before, base = git(tree, "rev-parse", "HEAD"), git(canon, "rev-parse", "master")
    assert subprocess.run(["git", "-C", str(canon), "merge-tree", "--write-tree", "master", "task/x"], capture_output=True).returncode == 1
    mark = rig.refresh.reconcile_branch(rig.cid, rig.row)
    assert mark["state"] == "marked" and mark["files"] == ["app/own.php"] and git(tree, "rev-parse", "HEAD") == before
    assert git(tree, "rev-parse", "MERGE_HEAD") == base, "the base head is merging into the room's tree"
    assert "<<<<<<<" in open(os.path.join(str(tree), "app/own.php")).read()
    assert rig.refresh.reconcile_branch(rig.cid, rig.row)["state"] == "marked", "asked again, the open merge is told again, not restarted"
    row = dict(rig.row, check_cmd="x", check_green=False, check_head=before)
    assert [r[0] for r in cause.red_gate_reason(row)] == ["check", "base"], "the round stays red with the files while the merge is open"

    monkeypatch.setattr(git_mod._records, "task_root", lambda c, p: str(tree))
    assert git_mod.git_commit_task(["vicus"], "t", cid=rig.cid) == [("vicus", None, None)], "a marker is left: no commit"
    assert git(tree, "rev-parse", "HEAD") == before and git(tree, "rev-parse", "MERGE_HEAD") == base

    with open(os.path.join(str(tree), "app/own.php"), "w") as handle:                    # the room resolves the hunk, keeping both intents
        handle.write("<?php v2; v3;\n")
    made = git_mod.git_commit_task(["vicus"], "t", cid=rig.cid)
    assert made[0][1] not in (None, "?")
    parents = git(tree, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    assert parents == [before, base], "a merge commit of the branch and the base"
    assert subprocess.run(["git", "-C", str(canon), "merge-tree", "--write-tree", "master", "task/x"], capture_output=True).returncode == 0, "the branch merges clean now"


def test_a_reconcile_of_a_clean_base_commits_the_merge_itself_and_a_dirty_tree_is_committed_first(bridge, monkeypatch, repo):
    canon, tree = repo
    rig = Rig(bridge, monkeypatch, repo)
    git_mod = importlib.import_module("rigcore.git")
    monkeypatch.setattr(git_mod._records, "task_root", lambda c, p: str(tree))
    with open(os.path.join(str(tree), "app/own.php"), "a") as handle:                    # the room's finished work, not committed yet
        handle.write("// more\n")
    before = git(tree, "rev-parse", "HEAD")
    mark = rig.refresh.reconcile_branch(rig.cid, rig.row)
    assert mark["state"] == "merged", "no conflict: the rig makes the merge commit, nothing is left open"
    assert git(tree, "rev-parse", "HEAD") != before and git(tree, "status", "--porcelain") == ""
    assert "// more" in open(os.path.join(str(tree), "app/own.php")).read(), "the dirty work was committed first, not lost"
    assert subprocess.run(["git", "-C", str(tree), "rev-parse", "-q", "--verify", "MERGE_HEAD"], capture_output=True).returncode != 0


def test_a_room_that_is_working_is_never_touched(bridge, monkeypatch, repo):
    rig = Rig(bridge, monkeypatch, repo)
    before = git(rig.tree, "rev-parse", "HEAD")
    for status in ("running", "waiting_for_confirmation"):
        rig.status = status
        assert rig.go()["state"] == "busy"
    assert rig.ran == [] and git(rig.tree, "rev-parse", "HEAD") == before, "git was not even asked"
    rig.status = "paused"
    row = dict(rig.row, rig_step={"merge": {"at": 1, "until": 9e12}})
    assert rig.refresh.refresh_branch(rig.cid, row)["state"] == "busy", "a merge in flight on the record holds it too"
    own = dict(rig.row, rig_step={"measurement": {"at": 1, "until": 9e12}})
    assert rig.refresh.refresh_branch(rig.cid, own, own=("measurement",))["state"] == "merged", "the caller's own measurement stamp does not"


def test_a_waiting_refresh_is_asked_again_after_the_retry_wait(bridge, monkeypatch, repo):
    rig = Rig(bridge, monkeypatch, repo)
    rig.status = "running"
    rig.go()
    assert rig.refresh.refresh_due(rig.row) is False, "just asked"
    rig.records.update_goal(rig.cid, lambda r: r["base_refresh"].update(at=1) or r)
    assert rig.refresh.refresh_due(rig.row) is True
    rig.status = "paused"
    assert rig.go()["state"] == "merged" and rig.refresh.refresh_due(rig.row) is False


def test_a_tree_with_edits_waits_and_a_branch_that_has_the_base_needs_nothing(bridge, monkeypatch, repo):
    rig = Rig(bridge, monkeypatch, repo)
    with open(os.path.join(str(rig.tree), "app/own.php"), "w") as handle:
        handle.write("<?php edited;\n")
    assert rig.go()["state"] == "dirty" and git(rig.tree, "rev-parse", "HEAD") == git(rig.canon, "rev-parse", "task/x")
    git(rig.tree, "checkout", "--", "app/own.php")
    assert rig.go()["state"] == "merged"

    def forget(row):
        row.pop("base_refresh", None)
        return row
    rig.records.update_goal(rig.cid, forget)                                  # a fresh attempt on a head that already holds the base
    assert rig.go()["state"] == "current" and "base_refresh" not in rig.row


def test_the_stale_file_is_one_outside_the_files_that_differs_on_the_base(bridge, monkeypatch):
    refresh = importlib.import_module("rigcore.gate.refresh")
    monkeypatch.setattr(refresh._git, "branch_head", lambda c, p: "b1")
    for same, want in ((False, True), (True, False), (None, False)):
        monkeypatch.setattr(refresh._basered, "same_on_base", lambda *a, **k: same)
        site = refresh.stale_site("vicus", PARSE["output"], ["tests/Feature/A.php"], "task/x")
        assert bool(site) is want and (not want or site["file"] == OUTSIDE)
    monkeypatch.setattr(refresh._basered, "same_on_base", lambda *a, **k: False)
    assert refresh.stale_site("vicus", PARSE["output"], [OUTSIDE], "task/x") is None, "a file the task may change is the room's"
    assert refresh.stale_site("vicus", ASSERT["output"], ["tests/Feature/A.php"], "task/x") is None, "a red assertion loaded fine"
    assert refresh.stale_site("vicus", PARSE["output"], [], "task/x") is None


def stale_gate(bridge, monkeypatch, cid, answers, state="merged"):
    """The check flow with a stale branch (`same_on_base` False); `refresh_branch` is stubbed and, when it merges, moves the room's head."""
    w = Wired(bridge, monkeypatch, cid, answers)
    w.same, w.refreshed = False, []

    def fake(c, row, site=None, own=()):
        w.refreshed.append((c, site["file"] if site else "", tuple(own)))
        if state == "merged":
            w.heads["room"] = "h2"
        return {"state": state}
    monkeypatch.setattr(importlib.import_module("rigcore.gate.refresh"), "refresh_branch", fake)
    return w


def test_a_stale_red_check_is_measured_again_once_on_the_refreshed_head(bridge, monkeypatch):
    w = stale_gate(bridge, monkeypatch, "rf-g", [PARSE, G.OK])
    green, _line = w.m.check_gate_run("rf-g")
    assert green is True and len(w.sk.calls) == 2, "the room's run, then the same check on the new head"
    assert w.refreshed == [("rf-g", OUTSIDE, ("measurement",))]
    row = w.row
    assert row["check_green"] is True and row["check_head"] == "h2" and "base_red" not in row and not w.parks()


def test_the_check_is_not_run_a_second_time_when_the_refreshed_head_is_still_red(bridge, monkeypatch):
    w = stale_gate(bridge, monkeypatch, "rf-r", [PARSE, PARSE])
    green, _line = w.m.check_gate_run("rf-r")
    assert green is False and len(w.sk.calls) == 2 and len(w.refreshed) == 1, "once: no merge loop"
    assert w.row["check_state"] == "red" and w.row["check_head"] == "h2"


def test_a_refresh_that_could_not_merge_leaves_the_normal_red(bridge, monkeypatch):
    for state in ("conflict", "busy", "dirty", "failed"):
        w = stale_gate(bridge, monkeypatch, "rf-%s" % state, [PARSE], state=state)
        assert w.m.check_gate_run("rf-%s" % state)[0] is False and len(w.sk.calls) == 1
        assert w.row["check_state"] == "red" and "base_red" not in w.row and w.heads["room"] == "h1"


def test_a_base_that_still_has_the_defect_is_the_owners_not_a_refresh(bridge, monkeypatch):
    w = stale_gate(bridge, monkeypatch, "rf-o", [PARSE])
    w.same = True
    w.m.check_gate_run("rf-o")
    assert w.refreshed == [] and w.row["base_red"]["file"] == OUTSIDE


def test_a_due_waiting_refresh_runs_before_the_cached_red_is_trusted(bridge, monkeypatch):
    w = stale_gate(bridge, monkeypatch, "rf-p", [PARSE])
    w.same = None                                                               # git did not answer: no refresh from this run
    w.m.check_gate_run("rf-p")
    assert w.refreshed == []
    importlib.import_module("rigcore.records").update_goal("rf-p", lambda r: r.update(base_refresh={"state": "busy", "base_head": "b1", "head": "h1", "at": 1}) or r)
    w.sk.answers = [G.OK]
    assert w.m.check_gate_run("rf-p")[0] is True and w.refreshed == [("rf-p", "", ())], "asked again, merged: the new head is measured"


def round_row(rig_row, **extra):
    return dict(rig_row, check_cmd="php artisan test x", check_green=False, check_excerpt=PARSE["output"], check_head="h1", check_line="red",
                task_facts={"files": ["tests/Feature/Panel/TariffCheckoutContractTest.php"]}, **extra)


def test_a_fix_round_or_a_resume_refreshes_a_branch_far_behind_whose_red_is_outside_the_files(bridge, monkeypatch):
    refresh = importlib.import_module("rigcore.gate.refresh")
    asked = []
    monkeypatch.setattr(refresh._git, "branch_head", lambda c, p: "b1")
    monkeypatch.setattr(refresh, "refresh_branch", lambda c, row, site=None, own=(): asked.append(site["file"]) or {"state": "merged"})
    row = round_row({"projects": ["vicus"], "branch": "task/x"})
    monkeypatch.setattr(refresh, "behind", lambda *a: 26)
    assert refresh.before_round("rf-b", row) == "merged" and asked == [OUTSIDE]
    monkeypatch.setattr(refresh, "behind", lambda *a: 25)
    assert refresh.before_round("rf-b", row) == "", "the setting (default 25) is a bound, not a trigger"
    monkeypatch.setenv("BASE_REFRESH_BEHIND", "3")
    monkeypatch.setattr(refresh, "behind", lambda *a: 4)
    assert refresh.before_round("rf-b", row) == "merged"
    monkeypatch.setattr(refresh, "behind", lambda *a: None)
    assert refresh.before_round("rf-b", row) == "", "git not answering is no reason to merge"
    monkeypatch.setattr(refresh, "behind", lambda *a: 99)
    asked.clear()
    inside = round_row({"projects": ["vicus"], "branch": "task/x"}, check_files=[OUTSIDE])
    assert refresh.before_round("rf-b", inside) == "" and asked == [], "a failure in a file the task may change is the room's"
    assert refresh.before_round("rf-b", dict(row, check_excerpt=ASSERT["output"])) == "" and asked == [], "a red assertion is the room's"
    assert refresh.before_round("rf-b", dict(row, check_green=True)) == "" and asked == []


def test_the_red_gate_round_waits_for_the_refreshed_head_and_names_a_conflict(bridge, monkeypatch):
    reviewer = importlib.import_module("rigcore.review.redgate")
    fixround = importlib.import_module("rigcore.review.fixround")
    sent = []
    monkeypatch.setattr(reviewer._room, "deliver_review", lambda c, branch, note: sent.append(note) or True)
    monkeypatch.setattr(fixround, "has_place", lambda c, row: True)
    monkeypatch.setattr(reviewer._notify, "card_note", lambda *a, **k: None)
    row = {"objective": "x", "projects": ["vicus"], "branch": "task/x", "task": TASK, "check_cmd": "php artisan test x", "check_green": False,
           "check_line": "red", "check_excerpt": "boom", "check_head": "h1"}
    importlib.import_module("rigcore.records").save_goal("rf-m", row)
    monkeypatch.setattr(reviewer._refresh, "before_round", lambda c, r: "merged")
    assert reviewer.red_gate_fix_round("rf-m") is False and sent == [], "merged: the check is measured again before any round"
    conflict = {"state": "conflict", "files": ["app/own.php"], "base_head": "b1" * 6, "head": "h1"}

    def conflicts(c, r):
        importlib.import_module("rigcore.records").update_goal(c, lambda fresh: fresh.update(base_refresh=conflict) or fresh)
        return "conflict"
    monkeypatch.setattr(reviewer._refresh, "before_round", conflicts)
    state = {"state": "busy"}
    monkeypatch.setattr(reviewer._refresh, "reconcile_branch", lambda c, r: state)
    assert reviewer.red_gate_fix_round("rf-m") is False and sent == [], "the rig could not start the merge now: no round that asks the room for it"
    state["state"] = "marked"
    assert reviewer.red_gate_fix_round("rf-m") is True
    assert len(sent) == 1 and "app/own.php" in sent[0] and "boom" in sent[0]
    assert "rig has started the merge" in sent[0] and "<<<<<<<" in sent[0]


def test_a_resume_asks_the_base_refresh_first_and_never_depends_on_it(bridge, monkeypatch):
    room, hooks = importlib.import_module("rigcore.room"), importlib.import_module("rigcore.common.hooks")
    refresh = importlib.import_module("rigcore.gate.refresh")
    assert hooks._before_resume is refresh.before_round, "registered at import, the way the room gate is"
    order = []
    monkeypatch.setattr(room._admission, "may_resume", lambda cid: (True, ""))
    monkeypatch.setattr(room._canvas, "agent_control", lambda cid, what: order.append(what))
    monkeypatch.setattr(hooks, "_before_resume", lambda cid, row: order.append("refresh") or "merged")
    room.resume_or_push("rf-x")
    assert order == ["refresh", "resume"]
    order.clear()
    room.resume_or_push("rf-x", restore=True)
    assert order == ["resume"], "taking back our own pause is not a start of work"

    def boom(cid, row):
        raise RuntimeError("git is down")
    monkeypatch.setattr(hooks, "_before_resume", boom)
    order.clear()
    room.resume_or_push("rf-x")
    assert order == ["resume"]
