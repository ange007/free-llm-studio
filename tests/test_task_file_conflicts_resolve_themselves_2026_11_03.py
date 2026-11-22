"""A conflict that is only task files is not a conflict anybody resolves; a moved base is a new failure (task lifecycle plan, step A, 2026-11-03).

Measured on CT 109: of 24 conflict entries on the goal records, 8 conflicted only on `docs/TASKS/<task>.md` (the rig and the room both edited the task
file), 3 named `docs/TASKS/done/<task>.md` (the task was done on the base already). They all went to reconcile rounds, and the `base` source's "same
failure" was a hash of the file list alone, so a base moving twice on one hot file parked the task `red_gate_same`.

Now (`rigcore.common.taskconflict`, setting `lifecycle.task_file_conflicts`): the gate's landing tree, the squash and the refresh of a room's branch take
the BASE's copy of conflicting task files and go on (real git below); such an entry on a record is no open conflict; a conflict on the task's own done/
file, confirmed done on the base, is marked `task_done` (no round, no resolver - the task-done sweep closes the room); the `base` signature is the
conflicting files plus the base head; three reconcile rounds and the base moved again: one owner card `base_moves`.
"""
import importlib
import os
import subprocess

import pytest

import conftest
import rigcore.common.cause as cause
import rigcore.common.mergecode as mergecode
import rigcore.common.taskconflict as taskconflict
from test_red_gate_fix_round import _red_row, _wire

TASK = "pie-js-x-s1-thing"
TASK_FILE = "docs/TASKS/%s.md" % TASK


@pytest.fixture(autouse=True)
def _rule_on(monkeypatch):
    monkeypatch.setattr(taskconflict, "on", lambda: True)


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


def bash(command):
    return subprocess.run(conftest.bash_argv(command), capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    """canon on `future` with the task file; a room tree on task/x that edited its own code AND the task file; then the base edited the task file."""
    canon, room = tmp_path / "pie-js", tmp_path / "trees" / "413ca6a2-7c5d" / "pie-js"
    canon.mkdir()
    git(canon, "init", "-q", "-b", "future")
    put(canon, "src/a.ts", "export const a = 1;\n", "base: the code")
    put(canon, TASK_FILE, "---\nid: x\n---\n\n# the task\n", "base: the task")
    git(canon, "worktree", "add", "-q", "-b", "task/x", str(room))
    put(room, "src/a.ts", "export const a = 2;\n", "room: its work")
    put(room, TASK_FILE, "---\nid: x\n---\n\n# the task\n\nroom notes\n", "room: its notes in the task file")
    put(canon, TASK_FILE, "---\nid: x\nlane: strong\n---\n\n# the task\n\n## Plan\nthe rig's plan\n", "base: route and plan")
    return canon, room


# ------------------------------------------------------------------------------------------------ the rule

def test_the_rule_names_task_files_only_and_the_tasks_own_done_file():
    assert taskconflict.kind([TASK_FILE], TASK) == taskconflict.TASK_FILES
    assert taskconflict.kind([TASK_FILE, "docs/TASKS/other.md"], TASK) == taskconflict.TASK_FILES
    assert taskconflict.kind([TASK_FILE, "src/a.ts"], TASK) == "", "a source file is a real conflict"
    assert taskconflict.kind(["docs/TASKS/done/%s.md" % TASK, "src/a.ts"], TASK) == taskconflict.DONE
    assert taskconflict.kind(["docs/TASKS/done/%s.md" % TASK], "") == "", "no task named: a done/ path is the careful no"
    assert taskconflict.kind([TASK_FILE], TASK, enabled=False) == "", "the switch off: every conflict is a conflict again"
    assert taskconflict.mechanical({"files": ["src/a.ts"], "state": taskconflict.TASK_DONE_STATE}, TASK)


# ------------------------------------------------------------------------------------------------ real git: landing, refresh, squash

def test_the_gate_lands_a_branch_whose_only_conflict_is_the_task_file_with_the_targets_copy(repo, tmp_path):
    canon, _room = repo
    land = importlib.import_module("rigcore.gate.landing")
    tree = str(tmp_path / "trees" / "_413ca6a" / "pie-js")
    got = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree, TASK)))
    assert got["state"] == "made" and got["taskfiles"] == [TASK_FILE], got
    assert "the rig's plan" in open(os.path.join(tree, *TASK_FILE.split("/"))).read(), "the target's copy of the task file"
    assert open(os.path.join(tree, "src", "a.ts")).read() == "export const a = 2;\n", "the room's own work"
    git(canon, "worktree", "remove", "--force", tree)
    off = land.read_landing(bash(land.landing_script(str(canon), "task/x", tree, TASK).replace(taskconflict.shell(TASK, True), taskconflict.shell(TASK, False))))
    assert off["state"] == "conflict" and off["files"] == [TASK_FILE], "the switch off: the old conflict"


def test_a_conflict_on_a_source_file_is_still_a_conflict(repo, tmp_path):
    canon, room = repo
    land = importlib.import_module("rigcore.gate.landing")
    put(canon, "src/a.ts", "export const a = 3;\n", "base: the room's file too")
    got = land.read_landing(bash(land.landing_script(str(canon), "task/x", str(tmp_path / "t" / "pie-js"), TASK)))
    assert got["state"] == "conflict" and sorted(got["files"]) == sorted([TASK_FILE, "src/a.ts"])


def test_a_refresh_of_the_rooms_branch_takes_the_bases_task_file_and_commits_the_merge(repo):
    canon, room = repo
    refresh = importlib.import_module("rigcore.gate.refresh")
    base_head = git(canon, "rev-parse", "future")
    state, detail, files = refresh.read_verdict(bash(refresh.refresh_script(str(room), "task/x", base_head, keep=True, task=TASK)))
    assert state == "merged" and files == [], (state, detail)
    assert git(room, "rev-parse", "HEAD") == detail and git(room, "status", "--porcelain") == ""
    assert len(git(room, "log", "-1", "--format=%P").split()) == 2, "a merge commit of the base"
    assert "the rig's plan" in open(os.path.join(str(room), *TASK_FILE.split("/"))).read()
    assert open(os.path.join(str(room), "src", "a.ts")).read() == "export const a = 2;\n"


def test_the_merge_lands_a_task_file_conflict_with_the_bases_copy(tmp_path, monkeypatch):
    squashed = importlib.import_module("test_merge_is_one_squashed_commit_2026_10_31")
    base = importlib.import_module("test_git_finish_branch_safe_merge")
    scratch, module, router, a, b = squashed._setup(tmp_path)
    squashed._wire_both(module, router, scratch, a, b)
    # the merge's tree lease is a file under the projects root (`/mnt/mega/.rig-leases` by default): the scratch root is the test's, never the host's
    # (rig/local-test has no /mnt/mega; CT 109 wrote the lease into the real one)
    monkeypatch.setenv("PROJECTS_ROOT", base._p(scratch["projects_root"]))
    root = scratch["project_root"]
    task_file = "docs/TASKS/%s.md" % a["slug"]
    base._write(a["room_path"] / "docs" / "TASKS" / (a["slug"] + ".md"), "---\nid: %s\n---\n\nthe room's notes\n" % a["slug"])
    base._git(a["room_path"], "commit", "-q", "-am", "room: notes in the task file")
    base._write(root / "docs" / "TASKS" / (a["slug"] + ".md"), "---\nid: %s\nlane: strong\n---\n\nthe rig's plan\n" % a["slug"])
    base._git(root, "commit", "-q", "-am", "base: the route and the plan")

    results = module.git_finish_branch("cid-aaaa-0001", [scratch["project"]], a["branch"], "demo task a")

    assert [s for _p, s, _d in results] == [mergecode.MERGED], results
    done = base._git(root, "show", "master:docs/TASKS/done/%s.md" % a["slug"])
    assert "the rig's plan" in done and "the room's notes" not in done, "the base's copy, moved to done/"
    assert base._git(root, "show", "master:a.txt").startswith("a one"), "the room's work landed"
    assert not ((module.recall_goal("cid-aaaa-0001") or {}).get("conflicts") or {}), "no conflict was recorded"
    assert task_file not in base._git(root, "ls-tree", "-r", "--name-only", "master").split()


# ------------------------------------------------------------------------------------------------ the records: no round, a new failure, one card

HEAD = "220a48d1e5061424123b448ecd0469c63c2e400f"


def _conflicted(files, key="220a48d:b658c27", state="unstarted", **extra):
    return dict({"review_verdict": "ok", "check_cmd": "npx vitest run x.test.ts", "check_green": True, "check_head": HEAD, "test_head": HEAD,
                 "validate_ok": True, "branch": "task/x", "task": TASK,
                 "conflicts": {"components/pie-js": {"key": key, "files": list(files), "state": state}}}, **extra)


def test_a_task_file_conflict_on_the_record_is_no_open_conflict_and_gets_no_round():
    assert cause.open_merge_conflicts(_conflicted([TASK_FILE])) == []
    assert cause.red_gate_reason(_conflicted([TASK_FILE])) == []
    assert cause.red_gate_reason(_conflicted(["src/a.ts"], state=taskconflict.TASK_DONE_STATE)) == [], "done on the base: nobody's"
    reasons = cause.red_gate_reason(_conflicted([TASK_FILE, "src/a.ts"]))
    assert [r[0] for r in reasons] == ["base"] and reasons[0][3] == cause.conflict_key([TASK_FILE, "src/a.ts"], "b658c27")


def test_the_base_signature_is_the_files_and_the_base_head_so_a_moved_base_is_a_new_failure():
    redgate = importlib.import_module("rigcore.review.redgate")
    one = redgate.red_gate_signature(cause.red_gate_reason(_conflicted(["src/a.ts"], key="220a48d:b658c27")))
    same = redgate.red_gate_signature(cause.red_gate_reason(_conflicted(["src/a.ts"], key="220a48d:b658c27")))
    moved = redgate.red_gate_signature(cause.red_gate_reason(_conflicted(["src/a.ts"], key="220a48d:c0ffee1")))
    assert one == same and one != moved and one.startswith("base:k:")


def test_three_reconcile_rounds_then_one_owner_card_the_base_moves_faster_than_the_branch(bridge, monkeypatch):
    cid = "moving-base"
    redgate = importlib.import_module("rigcore.review.redgate")
    monkeypatch.setattr(redgate._refresh, "reconcile_branch", lambda c, row: {"state": "marked"})
    monkeypatch.setattr(redgate._refresh, "before_round", lambda c, row: "")
    row = _red_row(validate_ok=True, check_cmd="npm test", check_green=True, check_head=HEAD, test_head=HEAD,
                   conflicts={"demo-proj": {"key": "220a48d:b000001", "files": ["src/a.ts"], "state": "unstarted"}})
    bridge.module.save_goal(cid, row)
    sent = _wire(bridge, monkeypatch, cid)
    for n in range(2, 5):
        assert bridge.module.sweep_stale_changes_verdicts() == 1, "round %d against a base that moved" % (n - 1)
        fresh = bridge.module.recall_goal(cid)
        fresh.update(check_fix_rounds=0, conflicts={"demo-proj": {"key": "220a48d:b00000%d" % n, "files": ["src/a.ts"], "state": "unstarted"}})
        bridge.module.save_goal(cid, fresh)
    assert len(sent) == 3 and bridge.module.recall_goal(cid)["reconcile_rounds"]["count"] == 3
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and len(sent) == 3, "no fourth round"
    blocked = bridge.module.recall_goal(cid)
    assert blocked["task_parked"] == cause.PARK_BASE_MOVES and "base moves faster than the branch" in blocked["outcome_note"]
    parks = importlib.import_module("rigcore.common.parked").read_parks(bridge.module.SNAP_DIR)
    assert [p["kind"] for p in parks.values()] == [cause.PARK_BASE_MOVES], "one owner card"
    assert bridge.module.sweep_stale_changes_verdicts() == 0, "blocked once, not a card per round"


def test_a_conflict_on_the_tasks_own_done_file_is_closed_as_done_without_a_round(bridge, monkeypatch):
    cid = "done-on-base"
    landing = importlib.import_module("rigcore.gate.landing")
    monkeypatch.setattr(landing._git, "task_done_check", lambda project, task, branch="", root="": ("done", "in done/"))
    done_file = "docs/TASKS/done/fix-thing.md"
    row = _red_row(validate_ok=True, check_cmd="npm test", check_green=True, check_head=HEAD, test_head=HEAD,
                   conflicts={"demo-proj": {"key": "220a48d:b000001", "files": [done_file, "src/a.ts"], "state": "unstarted"}})
    bridge.module.save_goal(cid, row)
    sent = _wire(bridge, monkeypatch, cid)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and sent == []
    fresh = bridge.module.recall_goal(cid)
    assert fresh["conflicts"]["demo-proj"]["state"] == taskconflict.TASK_DONE_STATE and not fresh.get("task_parked")
    monkeypatch.setattr(landing._git, "task_done_check", lambda project, task, branch="", root="": ("open", ""))
    assert landing.conflict_state({"task": "fix-thing"}, "demo-proj", [done_file, "src/a.ts"]) == "unstarted", "not done on the base: a real conflict"
