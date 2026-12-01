"""A red gate whose fix round waits for a place gets the next free lane; a new room, if one ever opens, continues the unmerged branch (2026-11-22).

Measured 2026-11-21 (pie-js-64 s4): three lanes full, the red-gate round "not sent - лейни зайняті: 3 з 3"; after `FIX_FIRST_MAX_H` (3 h) the hold lifted and the
dispatcher opened a new room on a FRESH branch, four times in a day, until the day cap. 072572fb answered it with a hold that asked the canvas, per red task and per
dispatcher pass, whether the round waited for a place - and lifted the hold exactly when a place freed, so the dispatcher (every 3 min, nudged when a room ends) took
the lane before the hourly red-gate sweep; the lane was not reserved for a red gate (only a review's `changes` was), and the branch rule it added sat on the
goal-watch path, not on the panel's dispatch that the autodispatcher uses. The review of 072572fb asked for this file to cover the incident end to end:

  - lanes 3/3, a red gate, the round not sent: the task is held, with no clock, and the bridge records that the round waits;
  - a lane frees: the round is reserved the lane (`fix_first` refuses every new room) and the bridge's place poll sends it - before any new room;
  - a round that had its place and still did not go lets go after `FIX_FIRST_MAX_H` timed from that place, not from the dispatch;
  - a new room, when one opens, continues the unmerged branch (a pending red-gate round is unverified work, not a bad end); a later merged room means no reuse;
  - the dispatcher's pass asks the canvas nothing for any of it: a hung canvas does not stall the tick.
"""
import io
import json
import subprocess
import time

import conftest  # noqa: F401
from rigcore.common import cause, cooloff, parked, places, redgatedue
import rigcore.dispatcher.eligibility as elig
import rigcore.dispatcher.explain as explain
import rigcore.review.sweeps as sweeps

H = cooloff.FIX_FIRST_MAX_H
KEEP = redgatedue.RED_GATE_KEEP_S
CID = "be1b3679-aaaa-4bbb-8ccc-000000000001"
TASK = "pie-js-64-s4-finalize-delegation-spec"
BRANCH = "task/q-pie-js-64-s4-be1b3679"


def _red(**extra):
    """The measured room: `done`, its review ok, its own check red on its head - the red gate the bridge owes a round for."""
    row = {"_cid": CID, "task": TASK, "projects": ["q"], "branch": BRANCH, "outcome": "done", "review_verdict": "ok", "created": 1000,
           "check_cmd": "pytest tests/test_spec.py", "check_green": False, "check_head": "a1b2c3d4e5f6", "check_line": "1 failed",
           "check_excerpt": "FAILED tests/test_spec.py::test_delegation"}
    row.update(extra)
    return row


def _waited(now, place=0.0, polled=None, row=None):
    """`row` with the bridge's stamp: seen and confirmed waiting at `polled` (default `now`), a place first found at `place` (0: none yet)."""
    row = dict(row or _red())
    row[redgatedue.WAIT] = {"key": redgatedue.red_gate_key(row), "seen": now - 5 * 3600, "polled": now if polled is None else polled, "place": place}
    return row


# ---- the pure rule: the hold, timed from the first free place


def test_the_measured_room_is_a_red_gate_the_bridge_owes_a_round():
    room = _red()
    assert cause.gate_of(room) == cause.RED and redgatedue.round_due(room) and redgatedue.round_pending(room)
    assert not redgatedue.round_due(dict(room, red_gate_told=redgatedue.red_gate_key(room))), "a round out for this measured state is not owed again"
    assert redgatedue.round_pending(dict(room, red_gate_told=redgatedue.red_gate_key(room))), "...but it is still pending: the work is unverified"
    assert not redgatedue.round_pending(dict(room, check_fix_rounds=2, rounds_split=1)), "a spent `check` budget: the ladder decides"


def test_a_round_that_never_had_a_place_holds_with_no_clock():
    room = _red()
    for ago in (0.5, 4.0, 40.0):
        assert cooloff.cooloff_hold(room, ago, round_due=True, place_h=None) == cooloff.FIX_WAITS_PLACE, ago
    assert explain.hold_code(cooloff.FIX_WAITS_PLACE) == "fix_round_pending", "a named state of the registry, never a clock"


def test_the_net_is_timed_from_the_first_free_place_not_from_the_dispatch():
    room = _red()
    assert cooloff.cooloff_hold(room, 10.0, round_due=True, place_h=0.2) == cooloff.FIX_FIRST, "dispatched 10 h ago, a place only 12 min ago: held"
    assert cooloff.cooloff_hold(room, 10.0, round_due=True, place_h=H - 0.1) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(room, 10.0, round_due=True, place_h=H + 0.1) == "", "a place for 3 h and the round did not go: it is stuck, a new room may go"


def test_a_round_already_out_keeps_the_old_net_and_a_spent_or_dead_round_holds_nothing(monkeypatch):
    room = _red()
    assert cooloff.cooloff_hold(room, H - 0.1, round_due=False) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(room, H + 0.1, round_due=False) == ""
    assert cooloff.cooloff_hold(room, 1.0, fix_startable=False, round_due=True) == ""
    monkeypatch.setattr(cooloff._fixbudget, "spent", lambda row, kind: True)
    assert cooloff.cooloff_hold(room, 1.0, round_due=True, place_h=None) == ""


# ---- the bridge records the wait, and the place, from one read of the places per poll


def _row(cid, status="running", lane=True, task="x", project="q"):
    return {"cid": cid, "task": task, "projects": [project], "reviewer": False, "status": status, "review_of": "", "holds": lane, "lane": lane}


FULL = [_row("a1", task="a", project="p1"), _row("b1", task="b", project="p2"), _row("c1", task="c", project="p3"), _row(CID, "finished", lane=False, task=TASK)]
FREED = [r for r in FULL if r["cid"] != "c1"]


class _Bridge:
    """The bridge's side, at its module boundary: the goal records (a dict), the places it reads, the rounds it sends."""

    def __init__(self, monkeypatch, store, held):
        self.store, self.held, self.sent, self.reads = store, held, [], 0
        monkeypatch.setattr(sweeps._records, "iter_goals", lambda: [(cid, dict(row)) for cid, row in sorted(self.store.items())])
        monkeypatch.setattr(sweeps._records, "update_goal", self._update)
        monkeypatch.setattr(sweeps._records, "project_policy_all", lambda: {})
        monkeypatch.setattr(sweeps._admission, "rooms", self._rooms)
        monkeypatch.setattr(sweeps._settings, "get", lambda key, *a: {"rooms.max_running": 3, "rooms.count_reviewers": True}[key])
        monkeypatch.setattr(sweeps, "sweep_red_gate_rounds", lambda dry_run=False, only=None: self.sent.append(sorted(only or ())) or len(only or ()))

    def _rooms(self, task=""):
        self.reads += 1
        return [dict(r) for r in self.held]

    def _update(self, cid, fn, light=False):
        row = json.loads(json.dumps(self.store[cid]))
        out = fn(row)
        self.store[cid] = out if out is not None else row
        return self.store[cid]


def test_the_bridge_reads_no_place_while_no_round_is_due(monkeypatch):
    bridge = _Bridge(monkeypatch, {CID: _red(red_gate_told=redgatedue.red_gate_key(_red()))}, FULL)
    assert sweeps.sweep_red_gate_places(now=10_000.0) == 0 and bridge.reads == 0 and bridge.sent == []


def test_lanes_full_the_bridge_records_the_wait_and_sends_nothing(monkeypatch):
    bridge = _Bridge(monkeypatch, {CID: _red()}, FULL)
    sweeps.sweep_red_gate_places(now=10_000.0)
    wait = bridge.store[CID][redgatedue.WAIT]
    assert wait["key"] == redgatedue.red_gate_key(_red()) and wait["seen"] == wait["polled"] == 10_000.0 and wait["place"] == 0
    assert bridge.sent == [] and bridge.reads == 1
    assert redgatedue.place_h(bridge.store[CID], now=20_000.0) is None, "no place yet: the hold has no clock"


def test_a_freed_lane_is_found_by_the_next_poll_and_the_round_is_sent(monkeypatch):
    bridge = _Bridge(monkeypatch, {CID: _red()}, FULL)
    sweeps.sweep_red_gate_places(now=10_000.0)
    bridge.held = FREED
    sweeps.sweep_red_gate_places(now=10_120.0)
    assert bridge.store[CID][redgatedue.WAIT]["place"] == 10_120.0 and bridge.sent == [[CID]]
    sweeps.sweep_red_gate_places(now=10_240.0)
    assert bridge.store[CID][redgatedue.WAIT]["place"] == 10_120.0, "the first free place is kept: the net is timed from it"
    assert bridge.sent == [[CID], [CID]], "a round that lost its place in a race is tried again while its lane is kept"
    sweeps.sweep_red_gate_places(now=10_120.0 + KEEP + 1)
    assert bridge.sent == [[CID], [CID]], "past the kept window the hourly sweep tries it, not every poll"


def test_the_poll_runs_once_per_period(monkeypatch):
    bridge = _Bridge(monkeypatch, {CID: _red()}, FREED)
    monkeypatch.setattr(sweeps, "_RED_GATE_PLACES_AT", [0.0])
    monkeypatch.setattr(sweeps.time, "time", lambda: 50_000.0)
    sweeps.maybe_sweep_red_gate_places()
    sweeps.maybe_sweep_red_gate_places()
    assert bridge.reads == 1
    monkeypatch.setattr(sweeps.time, "time", lambda: 50_000.0 + sweeps.RED_GATE_PLACE_POLL_S)
    sweeps.maybe_sweep_red_gate_places()
    assert bridge.reads == 2


# ---- the freed lane is reserved for the round, not given to a new room


def test_a_red_round_the_bridge_saw_waiting_reserves_a_lane():
    now = 100_000.0
    waiting = parked.waiting_rounds([_waited(now)], now=now)
    assert waiting == [{"cid": CID, "task": TASK, "projects": ["q"], "red_gate": True}]
    assert parked.waiting_rounds([_red()], now=now) == [], "the bridge has not seen it (or is down): it keeps nothing"
    assert places.admit(FULL, ["z"], "fresh", {}, 3, waiting=waiting)["code"] == "full"
    assert places.admit(FREED, ["z"], "fresh", {}, 3, waiting=waiting)["code"] == "fix_first", "the freed lane is the round's, not a new task's"
    assert places.admit(FREED, ["q"], TASK, {}, 3, replaces=CID, waiting=waiting) is None, "the round itself starts"


def test_the_reservation_is_bounded():
    now = 100_000.0
    assert parked.waiting_rounds([_waited(now, place=now - KEEP + 60)], now=now), "a place found a moment ago: the round is being sent"
    assert parked.waiting_rounds([_waited(now, place=now - KEEP - 1)], now=now) == [], "a round that had its place and did not go keeps no lane"
    assert parked.waiting_rounds([_waited(now, polled=now - KEEP - 1)], now=now) == [], "a bridge that stopped confirming it keeps no lane"
    told = _red(red_gate_told=redgatedue.red_gate_key(_red()))
    assert parked.waiting_rounds([_waited(now, row=told)], now=now) == [], "a round already out keeps no lane"
    for over in ({"task_parked": "red_gate_same"}, {"closed": "true"}, {"abandoned": True}, {"superseded_by": "8b283329"}, {"parked": BRANCH}):
        assert parked.waiting_rounds([_waited(now, row=_red(**over))], now=now) == [], over
        assert not redgatedue.round_waits(_red(**over)), "...and the dispatcher does not hold a task on it (no stamp would ever end that hold)"
    stale = _waited(now)
    stale[redgatedue.WAIT]["key"] = "v:|c:an-older-head"
    assert parked.waiting_rounds([stale], now=now) == [], "a stamp of another measured state is no stamp"


def test_the_idle_limit_of_a_review_round_is_not_a_red_rounds_bound():
    """`rooms.fix_hold_idle_h` (2 h) drops the round of a room idle that long: the red room of the incident had ended 4.5 h before its lane freed."""
    waiting = [{"cid": CID, "task": TASK, "projects": ["q"], "red_gate": True}, {"cid": "r1", "task": "t-review", "projects": ["q"]}]
    rows = [_row(CID, "finished", lane=False, task=TASK), _row("r1", "finished", lane=False, task="t-review")]
    kept = places.reserving(waiting, rows, lambda cid: time.time() - 4.5 * 3600, 2)
    assert [w["cid"] for w in kept] == [CID]


# ---- the dispatcher's reading: from the records it already holds, never the canvas


def _dispatcher(monkeypatch, rows, say):
    ts = elig._taskstate
    monkeypatch.setattr(ts, "cleared_used_of", lambda *a: None)
    monkeypatch.setattr(ts, "owner_edit_at", lambda *a: 0.0)
    monkeypatch.setattr(ts, "run_read", lambda what: [dict(r) for r in rows] if what == "rows" else {})
    monkeypatch.setattr(ts, "cause_step", lambda *a: {"action": "none", "park_kind": "", "why": ""})
    monkeypatch.setattr(elig._parked, "read_base_broken", lambda *a: False)
    monkeypatch.setattr(elig, "attempt_moved", lambda *a: False)
    monkeypatch.setattr(elig._rooms, "fix_round_will_start", lambda *a: True)
    monkeypatch.setattr(elig._explain, "say_line", say.append)


def test_the_dispatcher_holds_a_red_task_while_its_round_waits_and_says_so(monkeypatch):
    said = []
    _dispatcher(monkeypatch, [_waited(time.time())], said)
    assert elig.same_task_cooloff("q", TASK, 4.4, {}) == cooloff.FIX_WAITS_PLACE
    assert len(said) == 1 and "has waited for a place" in said[0] and "4.4 h" in said[0] and "no new room is opened" in said[0]


def test_the_dispatcher_lets_go_three_hours_after_the_place_and_says_so(monkeypatch):
    now, said = time.time(), []
    _dispatcher(monkeypatch, [_waited(now, place=now - 0.5 * 3600)], said)
    assert elig.same_task_cooloff("q", TASK, 9.0, {}) == cooloff.FIX_FIRST and not said
    _dispatcher(monkeypatch, [_waited(now, place=now - (H + 0.2) * 3600)], said)
    assert elig.same_task_cooloff("q", TASK, 9.0, {}) == ""
    assert len(said) == 1 and "had a free place" in said[0] and "unmerged" in said[0]


def test_a_hung_canvas_does_not_stall_the_tick(monkeypatch):
    import rigcore.admission as admission
    import rigcore.canvas as canvas
    asked = []

    def hung(*a, **k):
        asked.append(a)
        time.sleep(0.5)
        raise canvas.CanvasUnavailable("GET /conversations/search: timed out")
    monkeypatch.setattr(canvas, "oh_get", hung)
    monkeypatch.setattr(canvas, "conversations", hung)
    monkeypatch.setattr(admission, "rooms", hung)
    said = []
    _dispatcher(monkeypatch, [_waited(time.time())], said)
    started = time.time()
    for _ in range(20):                                             # twenty red tasks in one pass
        assert elig.same_task_cooloff("q", TASK, 4.4, {}) == cooloff.FIX_WAITS_PLACE
    assert asked == [] and time.time() - started < 2.0, "the place question is read from the records the pass already holds"


# ---- the panel's dispatch: a new room continues the unmerged branch


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout.strip()


def _repo(tmp_path, *branches):
    """master plus `branches`, each one commit ahead of it; returns (projects, root, {branch: tip})."""
    projects = tmp_path / "projects"
    root = projects / "q"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "init")
    tips = {}
    for name in branches:
        _git(root, "checkout", "-q", "-b", name, "master")
        (root / "a.txt").write_text("work on %s\n" % name, encoding="utf-8")
        _git(root, "commit", "-q", "-am", "work")
        tips[name] = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "master")
    return projects, root, tips


def _goal(tmp_path, cid, row):
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    with io.open(str(tmp_path / "run-snapshots" / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump({k: v for k, v in row.items() if k != "_cid"}, fh)


def _panel(tmp_path, projects):
    (tmp_path / "room-failures.jsonl").write_text("", encoding="utf-8")
    server = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects), "ROOM_FAILURES_OUT": str(tmp_path / "room-failures.jsonl")})
    import rigcore.panel.worktrees as worktrees
    return server, worktrees


def test_a_new_room_continues_the_branch_of_a_red_gate_whose_round_was_never_sent(tmp_path):
    projects, root, tips = _repo(tmp_path, BRANCH)
    _goal(tmp_path, CID, _red(check_head=tips[BRANCH]))
    server, worktrees = _panel(tmp_path, projects)
    assert worktrees.attempt_to_continue("q", TASK) == (BRANCH, CID[:8])
    assert server.redispatch_base("q", TASK) is None, "a pending red-gate round is unverified work, not a bad end: the branch is continued"
    note = worktrees.red_gate_carry("q", TASK, BRANCH, worktrees._parked.load_rows(str(tmp_path / "run-snapshots")))
    assert "unverified, not rejected" in note and "tests/test_spec.py::test_delegation" in note, "the room is told what is red on the branch it carries on"
    assert "run `pytest tests/test_spec.py`" in note and "a broad suite run does not stand for it" in note, \
        "and the one command that proves it on its own head (studio-room-check-evidence, 2026-11-29)"
    assert worktrees.red_gate_carry("q", TASK, "task/q-other", worktrees._parked.load_rows(str(tmp_path / "run-snapshots"))) == ""


def test_a_red_room_that_said_it_failed_is_still_not_continued(tmp_path):
    projects, root, tips = _repo(tmp_path, BRANCH)
    _goal(tmp_path, CID, _red(check_head=tips[BRANCH], outcome="blocked"))
    server, worktrees = _panel(tmp_path, projects)
    got = server.redispatch_base("q", TASK)
    assert got["kind"] == "target" and got["ref"] == "master", "only `done over a red run` gives way to a pending round, not the room's own word"


def test_a_red_gate_whose_budget_is_spent_is_a_bad_end_and_starts_fresh(tmp_path):
    projects, root, tips = _repo(tmp_path, BRANCH)
    _goal(tmp_path, CID, _red(check_head=tips[BRANCH], check_fix_rounds=2, rounds_split=1))
    server, worktrees = _panel(tmp_path, projects)
    got = server.redispatch_base("q", TASK)
    assert got["kind"] == "target" and got["ref"] == "master" and CID[:8] in got["line"]
    assert worktrees.red_gate_carry("q", TASK, BRANCH, worktrees._parked.load_rows(str(tmp_path / "run-snapshots"))) == ""


def test_a_merged_later_room_means_no_reuse_of_an_older_branch(tmp_path):
    later, later_cid = "task/q-pie-js-64-s4-3b79f07d", "3b79f07d-aaaa-4bbb-8ccc-000000000004"
    projects, root, tips = _repo(tmp_path, BRANCH, later)
    _goal(tmp_path, CID, _red(check_head=tips[BRANCH]))
    _goal(tmp_path, later_cid, dict(_red(branch=later, created=2000, check_green=True, check_head=tips[later]), merged=True, merge_ok=True))
    server, worktrees = _panel(tmp_path, projects)
    assert worktrees.newest_task_attempt("q", TASK) == ("", "", {})
    assert worktrees.attempt_to_continue("q", TASK) == ("", ""), "the task's work went into the base after the red room: its branch is over"
    assert server.redispatch_base("q", TASK) is None


def test_a_room_whose_work_is_over_is_not_continued(tmp_path):
    newer, newer_cid = "task/q-pie-js-64-s4-8b283329", "8b283329-aaaa-4bbb-8ccc-000000000002"
    projects, root, tips = _repo(tmp_path, BRANCH, newer)
    _goal(tmp_path, CID, _red(check_head=tips[BRANCH]))
    for flag in places.OVER_FLAGS:           # the newest room is over: the walk stops there (2026-11-22 re-review), an older room's branch is not carried on behind it
        _goal(tmp_path, newer_cid, _red(branch=newer, created=2000, check_head=tips[newer], **{flag: "yes"}))
        server, worktrees = _panel(tmp_path, projects)
        assert worktrees.attempt_to_continue("q", TASK) == ("", ""), flag
    _goal(tmp_path, newer_cid, _red(branch=newer, created=2000, check_head=tips[newer], parked=newer))
    assert worktrees.attempt_to_continue("q", TASK) == (BRANCH, CID[:8]), "a branch the owner declined is skipped, the walk goes on"
    _goal(tmp_path, newer_cid, _red(branch=newer, created=2000, check_head=tips[newer]))
    assert worktrees.attempt_to_continue("q", TASK) == (newer, newer_cid[:8]), "the newest live attempt"


# ---- the incident, in order


def test_the_incident_end_to_end(monkeypatch, tmp_path):
    """3/3 lanes, a red gate, no round: held, recorded as waiting. A lane frees: the new room is refused (`fix_first`), the bridge's next poll finds the
    round its place and sends it. Had it not gone (a broken tree, a race), the dispatcher lets the task go 3 h after that place - and the room it opens
    is cut on the red room's own branch, told what is red."""
    store = {CID: _red()}
    bridge = _Bridge(monkeypatch, store, FULL)
    said = []
    t0 = time.time()
    sweeps.sweep_red_gate_places(now=t0)
    _dispatcher(monkeypatch, [store[CID]], said)
    assert elig.same_task_cooloff("q", TASK, 4.5, {}) == cooloff.FIX_WAITS_PLACE and bridge.sent == []
    waiting = parked.waiting_rounds([store[CID]], now=t0 + 60)
    bridge.held = FREED
    assert places.admit(FREED, ["z"], "another-task", {}, 3, waiting=waiting)["code"] == "fix_first", "the dispatcher's next pass opens nothing"
    sweeps.sweep_red_gate_places(now=t0 + 120)
    assert bridge.sent == [[CID]], "the round is sent on the freed lane"
    placed = store[CID][redgatedue.WAIT]["place"]
    assert redgatedue.place_h(store[CID], now=placed + 3600) == 1.0
    assert cooloff.cooloff_hold(store[CID], 7.5, round_due=True, place_h=redgatedue.place_h(store[CID], now=placed + 3600)) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(store[CID], 9.5, round_due=True, place_h=redgatedue.place_h(store[CID], now=placed + (H + 0.1) * 3600)) == ""
    projects, root, tips = _repo(tmp_path, BRANCH)
    _goal(tmp_path, CID, dict(store[CID], check_head=tips[BRANCH]))
    server, worktrees = _panel(tmp_path, projects)
    assert server.redispatch_base("q", TASK) is None and worktrees.attempt_to_continue("q", TASK) == (BRANCH, CID[:8])
