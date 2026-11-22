"""The re-review of 072572fb / e50bd718 (2026-11-22): the no-clock hold needs an exit, several due rounds must not share one free lane, the carried note
must not describe a merge that is not in the new room's tree, and a flagged newest room must not hand the walk to an older room's branch.

  - a red-gate hold with no place waits on the bridge's poll; a missing or stale poll (older than 2 x `RED_GATE_KEEP_S`) falls back to the old 3 h net
    from the dispatch and tells the owner once;
  - one record the place poll cannot read does not stop the pass for the rest;
  - 3 due rounds and 1 free lane: one is stamped with a place and sent, two keep waiting with no place;
  - the carry for a `base` reason says "bring the base in", not "the rig started a merge in your tree";
  - the newest room with a branch that carries an over-flag stops the walk (unless the older room has the same branch).
"""
import json
import time

import conftest  # noqa: F401
from rigcore.common import cooloff, places, redgatedue
import rigcore.dispatcher.eligibility as elig
import rigcore.review.sweeps as sweeps

import test_red_gate_waits_for_a_place_2026_11_22 as base

H = cooloff.FIX_FIRST_MAX_H
KEEP = redgatedue.RED_GATE_KEEP_S
CID, TASK, BRANCH = base.CID, base.TASK, base.BRANCH


# ---- finding 1: a stale or missing poll falls back to the 3 h net, and the owner is told once


def test_the_poll_is_stale_without_a_stamp_or_after_twice_the_keep_window():
    now = 100_000.0
    assert redgatedue.poll_stale(base._red(), now=now), "no stamp for this measured state"
    assert not redgatedue.poll_stale(base._waited(now), now=now)
    assert not redgatedue.poll_stale(base._waited(now, polled=now - 2 * KEEP + 1), now=now)
    assert redgatedue.poll_stale(base._waited(now, polled=now - 2 * KEEP - 1), now=now)
    other = base._waited(now)
    other[redgatedue.WAIT]["key"] = "v:|c:an-older-head"
    assert redgatedue.poll_stale(other, now=now), "a stamp of another measured state is no stamp"


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch))


def test_a_missing_stamp_is_young_until_the_gate_has_been_red_for_the_stale_window():
    now = 1_800_000_000.0
    assert not redgatedue.poll_stale(base._red(check_at=_iso(now - 60)), now=now), "just turned red: the first poll is due within 120 s"
    assert not redgatedue.poll_stale(base._red(check_at=_iso(now - redgatedue.POLL_STALE_S + 5)), now=now)
    assert redgatedue.poll_stale(base._red(check_at=_iso(now - redgatedue.POLL_STALE_S - 5)), now=now), "red that long and never polled: stopped"
    assert not redgatedue.poll_stale(base._red(validate_at=_iso(now - 30), check_at=_iso(now - 5 * 3600)), now=now), "the latest measurement counts"


def test_a_fresh_red_gate_on_a_room_dispatched_5h_ago_is_held_then_falls_back_with_one_notice(monkeypatch):
    now, said, told, state = time.time(), [], [], {}
    monkeypatch.setattr(elig._explain, "tell", lambda text, **kw: told.append(kw) or True)
    base._dispatcher(monkeypatch, [base._red(check_at=_iso(now - 60))], said)
    assert elig.same_task_cooloff("q", TASK, 5.0, {}, state=state) == cooloff.FIX_WAITS_PLACE and not told, "held, no fallback, no notice"
    base._dispatcher(monkeypatch, [base._red(check_at=_iso(now - redgatedue.POLL_STALE_S - 60))], said)
    assert elig.same_task_cooloff("q", TASK, 5.0, {}, state=state) == "", "still no stamp after POLL_STALE_S: the 3 h net from the dispatch"
    assert len(told) == 1 and told[0]["kind"] == "red_gate_poll_stale"


def test_cooloff_with_a_stale_poll_is_the_dispatch_timed_net():
    room = base._red()
    assert cooloff.cooloff_hold(room, 1.0, round_due=True, place_h=None, poll_stale=True) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(room, H + 0.1, round_due=True, place_h=None, poll_stale=True) == "", "the old 3 h net lets the task go"
    assert cooloff.cooloff_hold(room, H + 0.1, round_due=True, place_h=None, poll_stale=False) == cooloff.FIX_WAITS_PLACE, "a live poll: still no clock"


def test_the_dispatcher_falls_back_and_tells_the_owner_once(monkeypatch):
    now, said, told = time.time(), [], []
    state = {}
    base._dispatcher(monkeypatch, [base._waited(now, polled=now - 3 * KEEP)], said)
    monkeypatch.setattr(elig._explain, "tell", lambda text, **kw: told.append((text, kw)) or True)
    assert elig.same_task_cooloff("q", TASK, H + 1.0, {}, state=state) == "", "the poll stopped: no hold for ever, the net from the dispatch"
    assert elig.same_task_cooloff("q", TASK, 1.0, {}, state=state) == cooloff.FIX_FIRST
    assert len(told) == 2 and told[0][1]["kind"] == told[1][1]["kind"] == "red_gate_poll_stale" and told[0][1]["state"] is state, \
        "`explain.tell` is asked each time; its `kind`/`every_h` throttle makes it one notice"
    assert "poll" in told[0][0].lower() and "stale" in told[0][0].lower()
    base._dispatcher(monkeypatch, [base._red()], said)                              # no stamp at all
    assert elig.same_task_cooloff("q", TASK, H + 1.0, {}, state=state) == ""
    base._dispatcher(monkeypatch, [base._waited(now)], said)
    told.clear()
    assert elig.same_task_cooloff("q", TASK, 4.4, {}, state=state) == cooloff.FIX_WAITS_PLACE and not told, "a live poll: no notice"


def test_the_notice_is_throttled_by_the_dispatcher_state(monkeypatch):
    now = time.time()
    base._dispatcher(monkeypatch, [base._waited(now, polled=now - 3 * KEEP)], [])
    sent = []
    monkeypatch.setattr(elig._explain.subprocess, "run", lambda args, **kw: sent.append(args) or type("R", (), {"returncode": 0})())
    state = {}
    for _ in range(3):
        elig.same_task_cooloff("q", TASK, 1.0, {}, state=state)
    assert len(sent) == 1, "once, not once per pass"


# ---- finding 1: one bad record does not stop the place poll


def test_a_raising_record_does_not_stop_the_sweep(monkeypatch):
    other_cid = "be1b3679-aaaa-4bbb-8ccc-000000000009"
    store = {CID: base._red(), other_cid: base._red(_cid=other_cid, task="other-task")}
    bridge = base._Bridge(monkeypatch, store, base.FREED)
    real = sweeps._places.admit

    def admit(held, projects, task, *a, **kw):
        if task == TASK:
            raise ValueError("a record the places cannot read")
        return real(held, projects, task, *a, **kw)
    monkeypatch.setattr(sweeps._places, "admit", admit)
    logged = []
    monkeypatch.setattr(sweeps._common, "log", lambda tag, msg: logged.append(msg))
    sweeps.sweep_red_gate_places(now=10_000.0)
    assert bridge.sent == [[other_cid]], "the other record was still stamped and sent"
    assert redgatedue.WAIT in store[other_cid] and redgatedue.WAIT not in store[CID]
    assert any(CID[:8] in line and "ValueError" in line or CID[:8] in line and "cannot read" in line for line in logged), logged


def test_a_record_whose_test_of_waiting_raises_is_skipped(monkeypatch):
    other_cid = "be1b3679-aaaa-4bbb-8ccc-000000000009"
    store = {CID: base._red(), other_cid: base._red(_cid=other_cid, task="other-task")}
    bridge = base._Bridge(monkeypatch, store, base.FREED)
    real = redgatedue.round_waits
    monkeypatch.setattr(sweeps._redgatedue, "round_waits", lambda row, *a: (_ for _ in ()).throw(KeyError("x")) if row.get("_cid") == CID else real(row, *a))
    sweeps.sweep_red_gate_places(now=10_000.0)
    assert bridge.sent == [[other_cid]]


# ---- finding 2: N due rounds, one free lane


def test_three_due_rounds_and_one_free_lane_start_exactly_one(monkeypatch):
    cids = ["be1b3679-aaaa-4bbb-8ccc-00000000000%d" % i for i in (1, 2, 3)]
    store = {c: base._red(_cid=c, task="t%d" % i, projects=["p%d" % i], branch="task/b%d" % i) for i, c in enumerate(cids)}
    held = [base._row("a1", task="a", project="z1"), base._row("b1", task="b", project="z2")]            # 2 of 3 lanes taken: one free
    held += [base._row(c, "finished", lane=False, task="t%d" % i, project="p%d" % i) for i, c in enumerate(cids)]
    bridge = base._Bridge(monkeypatch, store, held)
    sweeps.sweep_red_gate_places(now=10_000.0)
    placed = [c for c in cids if store[c].get(redgatedue.WAIT, {}).get("place")]
    waiting = [c for c in cids if store[c].get(redgatedue.WAIT, {}).get("place") == 0]
    assert len(placed) == 1 and len(waiting) == 2, (placed, waiting)
    assert bridge.sent == [placed], "only the one with the place is sent"
    for c in waiting:
        assert redgatedue.place_h(store[c], now=20_000.0) is None and redgatedue.reserves(dict(store[c]), now=10_001.0), "still waiting, still reserved"


def test_a_round_that_already_has_its_place_keeps_the_lane_before_a_new_one(monkeypatch):
    cids = ["be1b3679-aaaa-4bbb-8ccc-00000000000%d" % i for i in (1, 2)]
    store = {c: base._red(_cid=c, task="t%d" % i, projects=["p%d" % i], branch="task/b%d" % i) for i, c in enumerate(cids)}
    store[cids[1]] = base._waited(9_900.0, place=9_900.0, row=store[cids[1]])                 # the later round was placed on the previous poll
    held = [base._row("a1", task="a", project="z1"), base._row("b1", task="b", project="z2")]
    held += [base._row(c, "finished", lane=False, task="t%d" % i, project="p%d" % i) for i, c in enumerate(cids)]
    bridge = base._Bridge(monkeypatch, store, held)
    sweeps.sweep_red_gate_places(now=10_000.0)
    assert bridge.sent == [[cids[1]]]
    assert store[cids[0]][redgatedue.WAIT]["place"] == 0, "the earlier round gets no place stamp while the lane is the other one's"


# ---- finding 5: the carry for a `base` reason


def test_the_base_reason_in_a_carry_does_not_mention_a_merge_in_the_new_rooms_tree():
    reasons = [("base", "src/a.py conflicts with the base", "src/a.py")]
    own = redgatedue.red_gate_note(reasons)
    carried = redgatedue.red_gate_note(reasons, carried=True)
    assert "conflict markers" in own and "Run no git merge" in own, "the old room's tree does hold the started merge"
    assert "conflict markers" not in carried and "Run no git merge" not in carried and "started the merge" not in carried
    assert "behind" in carried and "base" in carried and "src/a.py" in carried


def test_red_gate_carry_uses_the_carried_wording(tmp_path):
    projects, root, tips = base._repo(tmp_path, BRANCH)
    base._goal(tmp_path, CID, base._red(check_head=tips[BRANCH]))
    server, worktrees = base._panel(tmp_path, projects)
    rows = worktrees._parked.load_rows(str(tmp_path / "run-snapshots"))
    seen = []
    real = worktrees._redgatedue.red_gate_note
    worktrees._redgatedue.red_gate_note = lambda reasons, **kw: seen.append(kw) or real(reasons, **kw)
    try:
        note = worktrees.red_gate_carry("q", TASK, BRANCH, rows)
    finally:
        worktrees._redgatedue.red_gate_note = real
    assert note and seen == [{"carried": True}]


# ---- finding 6: a flagged newest room stops the walk


def test_a_flagged_newest_room_stops_the_walk_and_hands_nothing_older(tmp_path):
    newer, newer_cid = "task/q-pie-js-64-s4-8b283329", "8b283329-aaaa-4bbb-8ccc-000000000002"
    projects, root, tips = base._repo(tmp_path, BRANCH, newer)
    base._goal(tmp_path, CID, base._red(check_head=tips[BRANCH]))
    for flag in places.OVER_FLAGS:
        base._goal(tmp_path, newer_cid, base._red(branch=newer, created=2000, check_head=tips[newer], **{flag: "yes"}))
        server, worktrees = base._panel(tmp_path, projects)
        assert worktrees._continuation("q", TASK) == ("", "", {}, True), flag
        assert worktrees.attempt_to_continue("q", TASK) == ("", ""), "known: the records decided, no fall back to the ranked branch"


def test_a_flagged_newest_room_does_not_hide_an_older_room_of_the_same_branch(tmp_path):
    newer_cid = "8b283329-aaaa-4bbb-8ccc-000000000002"
    projects, root, tips = base._repo(tmp_path, BRANCH)
    base._goal(tmp_path, CID, base._red(check_head=tips[BRANCH]))
    base._goal(tmp_path, newer_cid, base._red(created=2000, check_head=tips[BRANCH], abandoned=True))
    server, worktrees = base._panel(tmp_path, projects)
    assert worktrees.attempt_to_continue("q", TASK) == (BRANCH, CID[:8])


def test_a_parked_branch_is_still_skipped_not_a_stop(tmp_path):
    newer, newer_cid = "task/q-pie-js-64-s4-8b283329", "8b283329-aaaa-4bbb-8ccc-000000000002"
    projects, root, tips = base._repo(tmp_path, BRANCH, newer)
    base._goal(tmp_path, CID, base._red(check_head=tips[BRANCH]))
    base._goal(tmp_path, newer_cid, base._red(branch=newer, created=2000, check_head=tips[newer], parked=newer))
    server, worktrees = base._panel(tmp_path, projects)
    assert worktrees.attempt_to_continue("q", TASK) == (BRANCH, CID[:8]), "a declined branch is not the walk's end"


# ---- minor: the dispatcher's lines say what is true


def test_a_spent_budget_is_not_called_a_round_already_sent(monkeypatch):
    said = []
    room = base._red(check_fix_rounds=2, rounds_split=1)
    base._dispatcher(monkeypatch, [room], said)
    assert elig.same_task_cooloff("q", TASK, H + 1.0, {}) == ""
    assert said and not any("was already sent" in line for line in said), said
    assert any("budget is spent" in line for line in said), said
    said.clear()
    out = base._red()
    out["red_gate_told"] = redgatedue.red_gate_key(out)
    base._dispatcher(monkeypatch, [out], said)
    assert elig.same_task_cooloff("q", TASK, H + 1.0, {}) == "" and any("was already sent" in line for line in said)
