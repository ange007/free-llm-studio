"""`room-outcome-audit` decides by what a finished room LEFT (design 2026-10-15), against the real module and real scratch git repositories.

A room that left its task file alone is read by `cause.classify_end` after the bridge's look at its tree, from its own commits since `start_head`:
work or an owner's reset leaves no mark, a pending look waits, `empty` and `unknown` mark the task. The mark store is walked on every pass,
and the 24 h an unreadable room may wait stands still while goal-watch is down.
"""
import json
import os
import subprocess
import time

import conftest  # noqa: F401
from rigcore.common import editsig

ENV = dict(os.environ, GIT_AUTHOR_NAME="x", GIT_AUTHOR_EMAIL="x@x", GIT_COMMITTER_NAME="x", GIT_COMMITTER_EMAIL="x@x")
CID = "6296c655-0000-0000-0000-000000000001"


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True, env=ENV)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def commit(root, who, name, text="x"):
    path = os.path.join(str(root), name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    git(root, "add", "-A")
    git(root, "-c", "user.name=" + who, "-c", "user.email=%s@local" % who, "commit", "-q", "-m", "m " + name, "--author=%s <%s@local>" % (who, who))
    return git(root, "rev-parse", "HEAD")


def setup(m, tmp_path, row=None, branch="task/x"):
    """A project `kontrl` with a task file and a task branch at `start` (the room's start head); `row` is the goal record."""
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root / "docs" / "TASKS" / "t.md").write_text("---\nid: t\nacceptance: x\n---\n# T\n", encoding="utf-8")
    start = commit(root, "owner", "README.md")
    git(root, "branch", branch)
    goals = tmp_path / "goals"
    goals.mkdir(exist_ok=True)
    m.GOAL_DIR = str(goals)
    data = dict({"branch": branch, "start_head": start}, **(row or {}))
    (goals / (CID + ".goal.json")).write_text(json.dumps(data))
    return root, start


def on_branch(root, branch):
    git(root, "checkout", "-q", branch)


def ended(seconds_ago):
    return time.time() - seconds_ago


def test_a_room_whose_look_is_still_pending_is_deferred_and_leaves_no_mark(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    setup(m, tmp_path)                                          # no `left_work_state` yet: the bridge has not looked
    verdict = m.judge_room(CID, "kontrl", "task/x", ended(82))
    assert verdict["kind"] == "deferred"
    known = {"told": {}}
    m.save = lambda data: None
    assert m.note_verdict(known, "t", "kontrl", CID, "code", verdict, ended(82)) == "deferred"
    assert known["told"] == {}


def test_the_same_room_after_the_look_is_empty_with_the_claim_and_is_counted_once(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time(), "outcome_note": "updated package.json"})
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    assert (verdict["kind"], verdict["claim"]) == ("empty", "updated package.json")
    known = {"told": {}}
    m.save = lambda data: None
    m.note_verdict(known, "t", "kontrl", CID, "code", verdict, time.time() - 3600)
    mark = known["told"]["t"]
    assert (mark["kind"], mark["cid"], mark["lane"], mark["claim"]) == ("empty", CID, "code", "updated package.json")
    entry = editsig.read_sig_store(m.GOAL_DIR, editsig.SIGS_FILE)["kontrl/t"]
    assert [e["cid"] for e in editsig.empties_of(entry)] == [CID[:8]] and editsig.empties_of(entry)[0]["lane"] == "code"


def test_the_rooms_own_agent_commit_is_work_and_drops_an_older_mark(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time()})
    on_branch(root, "task/x")
    commit(root, "agent", "src/a.py")
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    assert verdict["kind"] == "committed"
    known = {"told": {"t": {"cid": "older", "at": 1, "kind": "empty"}}}
    m.save = lambda data: None
    m.note_verdict(known, "t", "kontrl", CID, "code", verdict, 0)
    assert "t" not in known["told"], "work leaves no mark and the older mark goes"


def test_a_branch_reset_by_the_owner_with_its_head_under_an_attempt_tag_is_superseded(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = setup(m, tmp_path)
    on_branch(root, "task/x")
    old = commit(root, "agent", "src/a.py")
    git(root, "tag", "attempt/t/1", old)
    on_branch(root, "main")
    git(root, "branch", "-f", "task/x", "main")
    m_goal = os.path.join(m.GOAL_DIR, CID + ".goal.json")
    row = json.load(open(m_goal))
    row.update(checkpoint_heads=[old[:7]], left_work_state="clean", left_work_at=time.time(), start_head="")
    json.dump(row, open(m_goal, "w"))
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    assert verdict["kind"] == "superseded"


def test_a_missing_branch_reads_empty_with_a_clean_look_and_unknown_without_one(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time()}, branch="task/other")
    assert m.judge_room(CID, "kontrl", "task/never-made", time.time() - 3600)["kind"] == "empty"
    path = os.path.join(m.GOAL_DIR, CID + ".goal.json")
    row = json.load(open(path))
    row.pop("left_work_state")
    json.dump(row, open(path, "w"))
    assert m.judge_room(CID, "kontrl", "task/never-made", time.time() - 3 * 3600)["kind"] == "unknown"


def test_a_directory_that_is_not_a_repository_is_unknown_never_empty(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    (tmp_path / "projects" / "kontrl").mkdir(parents=True)
    goals = tmp_path / "goals"
    goals.mkdir()
    m.GOAL_DIR = str(goals)
    (goals / (CID + ".goal.json")).write_text(json.dumps({"branch": "task/x", "left_work_state": "clean", "left_work_at": time.time()}))
    assert m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)["kind"] == "unknown"


def test_a_mark_for_a_room_older_than_the_newest_thirty_is_revisited_each_pass(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, _start = setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time()})
    known = {"told": {"t": {"cid": CID, "at": 1.0, "kind": "unknown", "ended": time.time() - 3600}}}
    m.save = lambda data: None
    m.revisit_marks(known)
    assert known["told"]["t"]["kind"] == "empty", "the look was recorded since: the unknown mark is read again"
    # a handed-over room is not read and its mark is dropped (its heir carries the task), and a mark whose task file is gone is dropped
    known = {"told": {"t": {"cid": CID, "at": 1.0, "kind": "unknown"}, "gone": {"cid": "zz", "at": 1.0, "kind": "empty"}}}
    path = os.path.join(m.GOAL_DIR, CID + ".goal.json")
    row = json.load(open(path))
    json.dump(dict(row, handed_over="heir"), open(path, "w"))
    m.revisit_marks(known)
    assert "t" not in known["told"] and "gone" not in known["told"] and known["judged"]["t"]["kind"] == "superseded"


def test_goal_watch_down_stands_the_clock_still_and_gives_one_notice(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    told = []
    m.tell = lambda text, **kw: told.append(kw.get("kind"))
    m.save = lambda data: None
    heartbeat = tmp_path / "served.json"
    m.WATCHER_HEARTBEAT = str(heartbeat)                         # missing: goal-watch is not running
    known = {"told": {"t": {"cid": CID, "at": 100.0, "kind": "unknown"}, "u": {"cid": "b", "at": 100.0, "kind": "empty"}}}
    assert m.keep_the_clock(known, now=1000.0) is False
    assert m.keep_the_clock(known, now=1500.0) is False
    assert told == ["room-outcome-audit:watcher-down"], "one notice, not one per task or per pass"
    heartbeat.write_text("{}")
    os.utime(str(heartbeat), (2000.0, 2000.0))
    assert m.keep_the_clock(known, now=2100.0) is True
    assert known["told"]["t"]["paused_s"] == 1100.0 and "paused_s" not in known["told"]["u"] and "paused" not in known


# ------------------------------------------------------------------------------------------------------- the whole pass

def _pass(m, tmp_path, row):
    """One `main()` pass over a finished room (lane `good`, usable) that left its task file alone; returns the state file's marks."""
    root, _start = setup(m, tmp_path, row)
    os.utime(str(root / "docs" / "TASKS" / "t.md"), (1, 1))
    guard = tmp_path / "guard.json"
    guard.write_text(json.dumps({"version": 1, "usable_lanes": ["good"], "dead_lanes": [], "recommended_lane": "good"}))
    m.GUARD = str(guard)
    m.WATCHER_HEARTBEAT = str(tmp_path / "served.json")
    (tmp_path / "served.json").write_text("{}")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
    room = {"id": CID, "execution_status": "finished", "created_at": stamp, "updated_at": stamp,
            "tags": {"task": "t", "project": "kontrl", "branch": "task/x"}, "agent": {"llm": {"model": "litellm_proxy/good"}}}
    m.call = lambda url, method="GET", body=None, timeout=120: {"items": [room]} if "/search" in url else {}
    m.branch_touched_task_file = lambda *a, **k: False
    m.final_words = lambda cid: ""
    m.record_failures = lambda rooms: 0
    m.tell = lambda *a, **k: None
    m.drop_room_key = lambda cid: None
    for name in ("hold_stranded_lane", "resume_transient", "replace_stranded", "report_stranded_reviewers", "report_rooms_without_test_tools"):
        setattr(m, name, lambda *a, **k: [])
    try:
        m.main()
    except Exception:                                              # noqa: BLE001 - the tail of main() is not under test
        pass
    return (m.load_known().get("told") or {})


def test_the_pass_marks_nothing_for_a_pending_look_and_marks_empty_after_it(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    assert _pass(m, tmp_path, {}) == {}, "the 85-second race: the audit must not decide before the bridge looked"
    path = os.path.join(m.GOAL_DIR, CID + ".goal.json")
    row = json.load(open(path))
    json.dump(dict(row, left_work_state="clean", left_work_at=time.time()), open(path, "w"))
    m.main()
    assert m.load_known()["told"]["t"]["kind"] == "empty"


def test_the_pass_skips_a_handed_over_room(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    told = _pass(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time(), "handed_over": "heir0001"})
    assert told == {}


def test_the_first_empty_is_a_retry_and_the_second_for_the_file_version_is_a_park_with_the_reason(room_outcome_audit, tmp_path):
    from rigcore.common import parked
    m = room_outcome_audit
    setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time(), "outcome_note": "updated package.json"})
    told = []
    m.tell = lambda text, **kw: told.append(kw.get("kind"))
    m.save = lambda data: None
    verdict = m.judge_room(CID, "kontrl", "task/x", time.time() - 3600)
    known = {"told": {}}
    m.note_verdict(known, "t", "kontrl", CID, "code", verdict, time.time() - 3600)
    assert known["told"]["t"]["next"] == "retry_rung" and parked.read_parks(m.GOAL_DIR) == {} and told == []
    second = "bbbbbbbb-0000-0000-0000-000000000002"
    m.note_verdict(known, "t", "kontrl", second, "strong", verdict, time.time() - 600)
    park = parked.read_parks(m.GOAL_DIR)["kontrl/t"]
    assert park["kind"] == "empty" and park["sig"] == "v0" and CID[:8] in park["why"] and second[:8] in park["why"]
    assert "updated package.json" in park["why"] and known["told"]["t"]["next"] == "owner"
    assert told == ["room-outcome-audit:empty:t"], "one notice for the park"
