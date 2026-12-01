"""Review findings on the loop guard: the branch that is judged is the branch that is continued; the background measurement is bounded, waits for
other rig steps and is never left pending; only a defect of the check makes a good done bad; a green is for the branch's current head; the raw logs
are read through their real path, from the tail."""
import os
import subprocess

import rigcore.gate.check as check
import rigcore.outcome as outcome
import rigcore.common.parked as parked
import rigcore.review.claim as claim

HEAD = "a" * 40
CHECK = "npx vitest run menu.spec.ts"
QUOTE_PROBLEM = "the acceptance quote is not in any output of the room's own tool calls: x"


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


# ---------------------------------------------------------------- 1. judged = continued

def test_the_continued_branch_is_the_judged_newest_attempt(tmp_path):
    import test_done_is_proven_by_the_rigs_own_run as base
    projects, root, old_branch, old_tip, new_branch, new_tip = base._repo(tmp_path)
    base._goal(tmp_path, base.OLD_CID, **base._room(old_branch, 1000, review_ok=True, review_ok_head=old_tip, review_verdict="ok", test_green=True, test_head=old_tip))
    base._goal(tmp_path, base.NEW_CID, **base._room(new_branch, 2000, check_cmd=CHECK, check_green=True, check_head=new_tip))
    base._server(tmp_path, projects)
    import rigcore.panel.worktrees as worktrees
    assert worktrees.attempt_to_continue("demo-proj", base.TASK) == (new_branch, base.NEW_CID[:8])
    assert worktrees.redispatch_base("demo-proj", base.TASK) is None                       # the newest is judged good...
    got = worktrees.continue_task_branch("demo-proj", base.TASK, str(root), "master", "c" * 36)
    assert got[0] == new_branch and not got[2]                                              # ...and that very branch is the one continued
    assert _git(root, "branch", "--show-current") == new_branch


# ---------------------------------------------------------------- 2 + 5. bounded, ordered background measurement

class _Rec:
    def __init__(self):
        self.row = {}

    def recall_goal(self, cid):
        return dict(self.row)

    def update_goal(self, cid, fn):
        self.row = fn(dict(self.row)) or self.row
        return self.row


def _fake(monkeypatch):
    rec, started = _Rec(), []

    class Thread:
        def __init__(self, target=None, args=(), name="", daemon=False):
            self.args = args

        def start(self):
            started.append(self.args)
    monkeypatch.setattr(check, "_records", rec)
    monkeypatch.setattr(check.threading, "Thread", Thread)
    check._BACKGROUND.clear()
    return rec, started


def test_a_measurement_runs_once_pending_is_pending_and_failures_are_bounded(monkeypatch):
    rec, started = _fake(monkeypatch)
    assert check.measure_in_background("cid", HEAD) == "pending" and len(started) == 1
    assert check.measure_in_background("cid", HEAD) == "pending" and len(started) == 1         # one thread; the stamp says it runs
    got = ""
    for _ in range(check.BG_TRIES):                                                           # it fails; the next dispatch tries again - bounded
        check._BACKGROUND.clear()
        tries = rec.row[check.BG_KEY]["tries"]
        check._stamp_background("cid", HEAD, "failed", tries)
        got = check.measure_in_background("cid", HEAD)
    assert got == "unmeasured"                                                                 # then nothing waits for it
    assert len(started) == check.BG_TRIES
    check._stamp_background("cid", "b" * 40, "done", 1)
    assert check.measure_in_background("cid", "b" * 40) == "unmeasured"


def test_a_run_past_its_deadline_counts_as_failed(monkeypatch):
    rec, started = _fake(monkeypatch)
    rec.row[check.BG_KEY] = {"head": HEAD, "at": 1.0, "tries": 1, "state": "running"}
    assert check.background_state(rec.row, HEAD) == "failed"
    assert check.measure_in_background("cid", HEAD) == "pending" and len(started) == 1        # a try is left: started again


def test_the_thread_waits_for_another_rig_step_and_stamps_a_raise_as_failed(monkeypatch):
    rec, _started = _fake(monkeypatch)
    waits, ran = [], []
    steps = iter([True, True, False])
    monkeypatch.setattr(check._places, "step_in_flight", lambda held: next(steps))
    monkeypatch.setattr(check.time, "sleep", lambda s: waits.append(s))

    def boom(cid):
        ran.append(cid)
        raise RuntimeError("serverkit down")
    monkeypatch.setattr(check, "check_gate_run", boom)
    check._measure_thread("cid", HEAD)
    assert len(waits) == 2 and ran == ["cid"]                                                  # it did not overlap the other step
    assert rec.row[check.BG_KEY]["state"] == "failed"


# ---------------------------------------------------------------- 3. only a defect of the check is held against the room

def test_only_a_check_defect_makes_a_good_done_bad(tmp_path):
    import test_done_is_proven_by_the_rigs_own_run as base
    projects, _root, _ob, _ot, _nb, _nt = base._repo(tmp_path)
    base._server(tmp_path, projects)
    import rigcore.panel.worktrees as worktrees
    row = {"_cid": "x" * 36, "check_unmeasured_head": HEAD}
    assert worktrees.measure_head_for_redispatch(dict(row, check_cause="named_test_missing"), HEAD) == "unrunnable"
    for cause in ("rig_unmeasured", "base_red", ""):
        assert worktrees.measure_head_for_redispatch(dict(row, check_cause=cause), HEAD) == "unmeasured"


# ---------------------------------------------------------------- 4. a green is for the branch's current head

def _green(**extra):
    row = {"_cid": "r" * 36, "task": "t", "projects": ["p"], "branch": "task/p-r", "created": 1000, "outcome": "done", "check_cmd": CHECK, "check_green": True,
           "check_head": HEAD}
    row.update(extra)
    return row


def test_a_green_measured_at_an_older_head_is_not_held_ready():
    assert parked.green_by_rig(_green(), tip=HEAD)
    assert not parked.green_by_rig(_green(), tip="b" * 40)                 # the room kept committing
    assert not parked.green_by_rig(_green(), tip="")                      # the tip could not be read
    assert parked.green_by_rig(_green())                                  # not asked: the record alone


def test_ready_unmerged_compares_with_the_real_branch_tip(tmp_path):
    root = tmp_path / "projects" / "p"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    (root / "a").write_text("1", encoding="utf-8")
    _git(root, "add", "a")
    _git(root, "commit", "-qm", "1")
    _git(root, "checkout", "-qb", "task/p-r")
    tip = _git(root, "rev-parse", "HEAD")
    rows = [_green(check_head=tip)]
    assert parked.ready_unmerged(rows, "p", "t", str(tmp_path / "projects")) is rows[0]
    (root / "a").write_text("2", encoding="utf-8")
    _git(root, "commit", "-qam", "2")                                       # committed since the measured head
    assert parked.ready_unmerged(rows, "p", "t", str(tmp_path / "projects")) is None


def test_a_room_that_ended_blocked_is_not_held_ready_on_an_old_green():
    assert not parked.green_by_rig(_green(outcome="blocked"))
    assert not parked.green_by_rig(_green(outcome="partial"))
    assert parked.green_by_rig(_green(outcome="partial", outcome_claimed="done"))          # a done the rig refused over its quote


# ---------------------------------------------------------------- 6. a green excuses only a done refused over its quote

def test_a_green_check_excuses_only_a_refusal_over_the_quote():
    green = {"check_cmd": CHECK, "check_green": True, "check_head": HEAD, "check_evidence": {"command": CHECK, "requested_head": HEAD, "verdict": "green",
                                                                                               "steps": [{"command": CHECK, "tested_head": HEAD, "exit": 0, "verdict": "green"}]}}
    refused = dict(green, outcome="partial", outcome_claimed="done", outcome_quote_problem=QUOTE_PROBLEM)
    assert outcome.attempt_ended_badly(refused, None, HEAD) == ""
    assert outcome.attempt_ended_badly(dict(green, outcome="blocked"), None, HEAD)
    assert outcome.attempt_ended_badly(dict(green, outcome="wrong-task"), None, HEAD)
    assert outcome.attempt_ended_badly(dict(green, outcome="partial"), None, HEAD)          # partial of its own accord
    red_suite = dict(green, outcome="done", test_green=False, test_line="x: 3 failed", test_head=HEAD)
    assert outcome.attempt_ended_badly(red_suite, None, HEAD)


# ---------------------------------------------------------------- 8. raw logs: real path, tail, capped

def test_raw_logs_are_read_through_their_real_path_from_the_tail_and_capped(tmp_path, monkeypatch):
    raw = tmp_path / "sk-raw"
    raw.mkdir()
    outside = tmp_path / "secret.log"
    outside.write_text("Tests 8 passed (8)", encoding="utf-8")
    link = raw / "link.log"
    try:
        os.symlink(str(outside), str(link))
    except (OSError, NotImplementedError):
        link = None
    monkeypatch.setattr(claim, "RAW_ROOTS", (str(raw) + "/",))
    if link:
        assert claim.raw_log_texts([str(link)]) == []                    # a symlink out of the directory is never followed
    big = raw / "big.log"
    big.write_text("head noise\n" * 40 + "Tests  8 passed (8)\n", encoding="utf-8")
    monkeypatch.setattr(claim, "RAW_READ_MAX", 64)
    got = claim.raw_log_texts([str(big)])
    assert len(got) == 1 and "8 passed (8)" in got[0] and len(got[0]) <= 64                  # the END of the file, where the summary is
    monkeypatch.setattr(claim, "RAW_READ_MAX", 4096)
    monkeypatch.setattr(claim, "RAW_FILES_MAX", 2)
    files = []
    for n in range(5):
        f = raw / ("n%d.log" % n)
        f.write_text("log %d" % n, encoding="utf-8")
        files.append(str(f))
    assert claim.raw_log_texts(files) == ["log 3", "log 4"]                                    # the newest two
