"""`room-outcome-audit --migrate-causes`: the old marks (a 72 h pause each) are mapped to causes - dry-run by default (design 9, 2026-10-15).

The rooms behind old marks have no `start_head`, so the evidence is read conservatively. The five live cases of 2026-10-14 are the fixtures: the room whose work
the owner threw away is dropped as `superseded`, the one with agent commits is `committed` (the bridge's gate decides), the two that left nothing become empty #1
and are dispatchable at once, and what cannot be read stays `unknown`.
"""
import glob
import io
import json
import os
import time

import conftest  # noqa: F401
import glob
from rigcore.common import editsig, parked
from test_room_outcome_audit_by_cause import ENV, commit, git  # noqa: F401


def project(tmp_path, tasks=("t-empty", "t-edited", "t-committed", "t-superseded", "t-unknown", "t-nogoal")):
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS" / "done").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for task in tasks:
        (root / "docs" / "TASKS" / (task + ".md")).write_text("---\nid: %s\nacceptance: x\n---\n# T\n" % task, encoding="utf-8")
    start = commit(root, "owner", "README.md")
    return root, start


def goal(m, tmp_path, cid, **row):
    goals = tmp_path / "goals"
    goals.mkdir(exist_ok=True)
    m.GOAL_DIR = str(goals)
    (goals / (cid + ".goal.json")).write_text(json.dumps(row), encoding="utf-8")


def write_state(m, told, **more):
    with io.open(m.STATE, "w", encoding="utf-8") as fh:
        json.dump(dict({"told": told}, **more), fh)


def read_state(m):
    with io.open(m.STATE, encoding="utf-8") as fh:
        return json.load(fh)


def fixtures(m, tmp_path):
    root, _start = project(tmp_path)
    now = time.time()
    old = now - 5 * 86400
    clean = {"left_work_state": "clean", "left_work_at": old, "outcome_note": "updated package.json"}
    # empty #1: a clean look, an unedited file
    git(root, "branch", "task/empty")
    goal(m, tmp_path, "e1111111-0", branch="task/empty", **clean)
    # empty, but the owner edited the file after the mark
    git(root, "branch", "task/edited")
    goal(m, tmp_path, "e2222222-0", branch="task/edited", **clean)
    path = root / "docs" / "TASKS" / "t-edited.md"
    os.utime(str(path), (now, now))
    # committed: an agent commit that changes a real file
    git(root, "checkout", "-q", "-b", "task/committed")
    commit(root, "agent", "src/a.py")
    git(root, "checkout", "-q", "main")
    goal(m, tmp_path, "c3333333-0", branch="task/committed", **clean)
    # superseded: the head survives only under an attempt tag
    git(root, "checkout", "-q", "-b", "task/superseded")
    thrown = commit(root, "agent", "src/b.py")
    git(root, "tag", "attempt/t-superseded/1", thrown)
    git(root, "checkout", "-q", "main")
    git(root, "branch", "-D", "task/superseded")
    goal(m, tmp_path, "d4444444-0", branch="task/superseded", checkpoint_heads=[thrown[:7]], **clean)
    # unknown: a record, but no look at the tree (and nothing else to read it by)
    git(root, "branch", "task/unread")
    goal(m, tmp_path, "u5555555-0", branch="task/unread")
    told = {"t-empty": {"cid": "e1111111-0", "at": old, "kind": "empty"}, "t-edited": {"cid": "e2222222-0", "at": old, "kind": "empty"},
            "t-committed": {"cid": "c3333333-0", "at": old, "kind": "committed_no_writeup"},
            "t-superseded": {"cid": "d4444444-0", "at": old, "kind": "empty"},
            "t-unknown": {"cid": "u5555555-0", "at": old, "kind": "unknown"},
            "t-gone": {"cid": "g6666666-0", "at": old, "kind": "empty"},
            "t-nogoal": {"cid": "n9999999-0", "at": 0, "kind": "unknown"}}
    write_state(m, told, retried={"t-empty": {"cid": "r", "at": 1, "kind": "empty"}}, replaced={"t-x": {"cid": "z", "at": 1, "kind": None}})
    os.utime(str(root / "docs" / "TASKS" / "t-empty.md"), (old - 3600, old - 3600))
    return root


def run(m, apply=False):
    said = []
    m.say = said.append
    m.tell = lambda *a, **k: None
    assert m.migrate_causes(apply=apply) == 0
    return said


def rows_of(said):
    table = {}
    for line in said:
        parts = line.split()
        if parts and parts[0].startswith("t-"):
            table[parts[0]] = line
    return table


def test_the_dry_run_prints_the_table_and_writes_nothing(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    fixtures(m, tmp_path)
    before = open(m.STATE, "rb").read()
    said = run(m)
    table = rows_of(said)
    assert "empty #1" in table["t-empty"] and "dispatchable at once" in table["t-empty"]
    assert "drop the mark" in table["t-edited"] and "edited" in table["t-edited"]
    assert "committed" in table["t-committed"] and "bridge's gate decides" in table["t-committed"]
    assert "superseded" in table["t-superseded"] and "attempt tag" in table["t-superseded"]
    assert "unknown" in table["t-unknown"] and "re-read every pass" in table["t-unknown"]
    assert "closed" in table["t-nogoal"] and "no goal record" in table["t-nogoal"], "nothing is left to read: closed, never an unknown that holds for ever"
    assert "closed" in table["t-gone"] and "gone" in table["t-gone"]
    assert any("DRY RUN: nothing was written" in line for line in said)
    assert open(m.STATE, "rb").read() == before and not glob.glob(m.STATE + ".bak-causes-*")
    assert not os.path.exists(os.path.join(m.GOAL_DIR, editsig.SIGS_FILE)) and not os.path.exists(os.path.join(m.GOAL_DIR, editsig.CLEARED_FILE))


def test_apply_backs_the_state_up_and_maps_each_mark(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    fixtures(m, tmp_path)
    original = read_state(m)
    run(m, apply=True)
    backups = glob.glob(m.STATE + ".bak-causes-*")
    assert len(backups) == 1 and json.load(open(backups[0])) == original, "the backup is the state as it was"
    state = read_state(m)
    assert set(state["told"]) == {"t-empty", "t-unknown"}, "work, a reset, an edited file, a gone task and a room with no goal record leave no mark"
    assert state["told"]["t-unknown"]["at"] > time.time() - 600, "a real unknown starts its 24 h NOW, not at an old date"
    kept = state["told"]["t-empty"]
    assert kept["kind"] == "empty" and kept["next"] == "retry_rung" and kept["claim"] == "updated package.json"
    assert state["told"]["t-unknown"]["kind"] == "unknown"
    assert state["judged"]["t-empty"]["next"] == "retry_rung" and state["judged"]["t-committed"]["kind"] == "committed"
    assert state["judged"]["t-superseded"]["kind"] == "superseded" and state["judged"]["t-edited"]["kind"] == "wrote"
    assert state["retried"] == original["retried"] and state["replaced"] == original["replaced"], "history stays, and is no exclusion"
    entry = editsig.read_sig_store(m.GOAL_DIR)["kontrl/t-empty"]
    assert [e["cid"] for e in editsig.empties_of(entry)] == ["e1111111"] and entry["version"] == 0, "empty #1 with the file's hash as its baseline"
    assert parked.read_parks(m.GOAL_DIR) == {}


def test_an_empty_room_that_ran_on_the_top_rung_is_parked_not_retried(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = project(tmp_path, tasks=("t-top",))
    git(root, "branch", "task/top")
    goal(m, tmp_path, "a7777777-0", branch="task/top", left_work_state="clean", left_work_at=time.time() - 86400, escalated_lane="strong")
    old = time.time() - 5 * 86400
    os.utime(str(root / "docs" / "TASKS" / "t-top.md"), (old - 3600, old - 3600))
    write_state(m, {"t-top": {"cid": "a7777777-0", "at": old, "kind": "empty"}})
    run(m, apply=True)
    park = parked.read_parks(m.GOAL_DIR)["kontrl/t-top"]
    assert park["kind"] == "empty" and park["sig"] == "v0"
    assert read_state(m)["told"]["t-top"]["next"] == "owner"


def test_the_cleared_on_dates_already_in_the_files_keep_the_day_they_always_had(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = project(tmp_path, tasks=("t-old",))
    (root / "docs" / "TASKS" / "t-old.md").write_text("---\nid: t-old\ncleared_on: 2026-10-10 by me\nacceptance: x\n---\n# T\n", encoding="utf-8")
    goal(m, tmp_path, "b8888888-0")
    write_state(m, {"t-old": {"cid": "b8888888-0", "at": 1, "kind": "unknown"}})
    said = run(m)
    assert any("cleared_on dates already in task files: 1" in line and "would be seeded" in line for line in said)
    assert not os.path.exists(os.path.join(m.GOAL_DIR, editsig.CLEARED_FILE))
    run(m, apply=True)
    first_seen = editsig.cleared_used(m.GOAL_DIR, "kontrl", "t-old", "2026-10-10", now=time.time())
    assert first_seen == float(__import__("calendar").timegm((2026, 10, 10, 23, 59, 59, 0, 0, 0))), "the end of 2026-10-10, as it always was - installing the store lifts nothing new"


def test_a_second_apply_takes_its_own_backup_one_summary_notice_and_parks_nothing_for_closed_marks(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    fixtures(m, tmp_path)
    told = []
    run(m, apply=True)
    m.tell = lambda text, **kw: told.append(kw.get("kind"))
    said = []
    m.say = said.append
    time.sleep(1.1)                                             # the backup's name has the second in it
    assert m.migrate_causes(apply=True) == 0
    assert len(glob.glob(m.STATE + ".bak-causes-*")) == 2, "a second --apply never overwrites the first backup"
    assert parked.read_parks(m.GOAL_DIR) == {} and told == [], "nothing parked, so no notice at all"


def test_many_parks_from_the_migration_make_one_summary_notice(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = project(tmp_path, tasks=("t-a", "t-b"))
    old = time.time() - 5 * 86400
    told = {}
    for name, cid in (("t-a", "a1111111-0"), ("t-b", "a2222222-0")):
        git(root, "branch", "task/" + name)
        goal(m, tmp_path, cid, branch="task/" + name, left_work_state="clean", left_work_at=old, escalated_lane="strong")
        os.utime(str(root / "docs" / "TASKS" / (name + ".md")), (old - 3600, old - 3600))
        told[name] = {"cid": cid, "at": old, "kind": "empty"}
    write_state(m, told)
    sent = []
    m.say = lambda text: None
    m.tell = lambda text, **kw: sent.append(kw.get("kind"))
    assert m.migrate_causes(apply=True) == 0
    assert len(parked.read_parks(m.GOAL_DIR)) == 2 and sent == ["room-outcome-audit:migrate-causes"], "one summary, not one per task"
