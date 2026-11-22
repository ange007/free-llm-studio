"""A red gate whose fix round waits only for a place keeps holding new rooms; a stuck round still lets go after FIX_FIRST_MAX_H (2026-11-22).

Measured 2026-11-21 (pie-js-64 s4): three lanes full, the red-gate round "not sent - лейни зайняті: 3 з 3"; after `FIX_FIRST_MAX_H` (3 h) the hold lifted and the
dispatcher opened a new room on a FRESH branch, three times in a day, until the day cap. The round is queued (and reserves its lane against other tasks:
`places.admit` `fix_first`), so a missing place is not a reason to give up on it. A new room for a task that has unmerged work carries on from that work.
"""
import conftest  # noqa: F401
from rigcore import admission, git
from rigcore.common import cause, cooloff, places, taskbranch
import rigcore.dispatcher.eligibility as elig

H = cooloff.FIX_FIRST_MAX_H
ROOM = {"_cid": "be1b3679aaaa", "outcome": "done", "review_verdict": "ok", "task": "t-s4"}


def _red(monkeypatch, spent=False):
    monkeypatch.setattr(cause, "gate_of", lambda room: cause.RED)
    monkeypatch.setattr(cooloff._fixbudget, "spent", lambda room, kind: spent)
    return {"outcome": "done", "review_verdict": "ok"}


# ---- the pure rule: cooloff_hold


def test_a_red_gate_four_hours_old_whose_round_waits_for_a_place_still_holds(monkeypatch):
    room = _red(monkeypatch)
    assert cooloff.cooloff_hold(room, 4.0, fix_startable=True, round_waits_for_place=True) == cooloff.FIX_WAITS_PLACE
    assert cooloff.cooloff_hold(room, 40.0, fix_startable=True, round_waits_for_place=True) == cooloff.FIX_WAITS_PLACE, "no clock at all"


def test_a_stuck_round_is_still_let_go_after_three_hours(monkeypatch):
    room = _red(monkeypatch)                                       # no place is missing: sent without progress, or refused for another reason
    assert cooloff.cooloff_hold(room, 4.0, fix_startable=True, round_waits_for_place=False) == ""
    assert cooloff.cooloff_hold(room, H - 0.1, fix_startable=True, round_waits_for_place=False) == cooloff.FIX_FIRST


def test_a_spent_budget_or_a_round_that_never_starts_ends_the_wait(monkeypatch):
    assert cooloff.cooloff_hold(_red(monkeypatch, spent=True), 4.0, fix_startable=True, round_waits_for_place=True) == ""
    assert cooloff.cooloff_hold(_red(monkeypatch), 4.0, fix_startable=False, round_waits_for_place=True) == ""


# ---- what "waits for a place" means: the read-only places question


def _row(cid, status="running", lane=True, task="x", project="q"):
    return {"cid": cid, "task": task, "projects": [project], "reviewer": False, "status": status, "review_of": "", "holds": lane, "lane": lane}


def _places(monkeypatch, rows, limit=3):
    monkeypatch.setattr(admission, "rooms", lambda task="": [dict(r) for r in rows])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission._settings, "get", lambda key: {"rooms.max_running": limit, "rooms.count_reviewers": True}[key])


def test_full_lanes_mean_the_round_waits_for_a_place(monkeypatch):
    _places(monkeypatch, [_row("a1", task="a", project="p1"), _row("b1", task="b", project="p2"), _row("c1", task="c", project="p3")])
    assert admission.round_waits_for_place("be1b3679", "t-s4", ["q"]) is True


def test_a_free_lane_or_an_unreadable_canvas_is_not_a_wait_for_a_place(monkeypatch):
    _places(monkeypatch, [_row("a1", task="a", project="p1"), _row("b1", task="b", project="p2")])
    assert admission.round_waits_for_place("be1b3679", "t-s4", ["q"]) is False
    monkeypatch.setattr(admission, "rooms", lambda task="": 1 / 0)
    assert admission.round_waits_for_place("be1b3679", "t-s4", ["q"]) is False


def test_the_projects_own_places_taken_is_a_wait_for_a_place(monkeypatch):
    _places(monkeypatch, [_row("a1", task="a", project="q")], limit=5)
    assert admission.round_waits_for_place("be1b3679", "t-s4", ["q"]) is True, "project q runs one room at a time by default"


# ---- the round keeps its place in the queue and is sent when a slot frees


def test_the_round_is_sent_when_a_slot_frees_and_does_not_lose_it_to_a_fresh_task():
    full = [_row("a1", task="a", project="p1"), _row("b1", task="b", project="p2"), _row("c1", task="c", project="p3"), _row("be1b3679", "finished", lane=False, task="t-s4")]
    waiting = [{"cid": "be1b3679", "task": "t-s4", "projects": ["q"]}]
    assert places.admit(full, ["q"], "t-s4", {}, 3, replaces="be1b3679", waiting=waiting)["code"] == "full"
    freed = [r for r in full if r["cid"] != "c1"]
    assert places.admit(freed, ["z"], "fresh", {}, 3, waiting=waiting)["code"] == "fix_first", "the freed slot is reserved for the round, not for a new task"
    assert places.admit(freed, ["q"], "t-s4", {}, 3, replaces="be1b3679", waiting=waiting) is None, "the round itself starts"


# ---- the dispatcher's reading: same_task_cooloff


def _dispatcher(monkeypatch, waits, say):
    ts = elig._taskstate
    monkeypatch.setattr(ts, "cleared_used_of", lambda *a: None)
    monkeypatch.setattr(ts, "owner_edit_at", lambda *a: 0.0)
    monkeypatch.setattr(ts, "run_read", lambda what: [])
    monkeypatch.setattr(ts, "cause_step", lambda *a: {"action": "none", "park_kind": "", "why": ""})
    monkeypatch.setattr(elig._parked, "task_rooms", lambda rows, project, task: [dict(ROOM)])
    monkeypatch.setattr(elig._parked, "read_base_broken", lambda *a: False)
    monkeypatch.setattr(elig, "attempt_moved", lambda *a: False)
    monkeypatch.setattr(elig._rooms, "fix_round_will_start", lambda *a: True)
    monkeypatch.setattr(elig._rooms, "fix_round_waits_for_place", lambda *a: waits)
    monkeypatch.setattr(elig._explain, "say_line", say.append)
    monkeypatch.setattr(cause, "gate_of", lambda room: cause.RED)
    monkeypatch.setattr(cooloff._fixbudget, "spent", lambda room, kind: False)


def test_the_dispatcher_keeps_a_task_whose_red_round_waits_for_a_lane_and_says_so(monkeypatch):
    said = []
    _dispatcher(monkeypatch, True, said)
    assert elig.same_task_cooloff("p", "t-s4", 4.4, {}) == cooloff.FIX_WAITS_PLACE
    assert len(said) == 1 and "чекає на місце вже 4.4 год" in said[0] and "нову кімнату не відкриваю" in said[0]


def test_the_dispatcher_lets_a_stuck_round_go_and_says_so(monkeypatch):
    said = []
    _dispatcher(monkeypatch, False, said)
    assert elig.same_task_cooloff("p", "t-s4", 4.4, {}) == ""
    assert len(said) == 1 and "запобіжник знято" in said[0]
    said.clear()
    assert elig.same_task_cooloff("p", "t-s4", 1.0, {}) == cooloff.FIX_FIRST and not said


# ---- a new room for a task that has unmerged work carries on from it


def _ahead(counts):
    return lambda branch: counts.get(branch)


def _rooms(*specs):
    return [dict({"_cid": cid, "branch": branch}, **extra) for cid, branch, extra in specs]


def test_a_new_room_carries_on_from_the_newest_unmerged_branch_with_commits():
    rooms = _rooms(("r1", "task/s4-r1", {}), ("r2", "task/s4-r2", {}), ("r3", "task/s4-r3", {}))
    got = taskbranch.continuation(rooms, "r4", _ahead({"task/s4-r1": 3, "task/s4-r2": 11, "task/s4-r3": 0}))
    assert got == ("task/s4-r2", "r2"), "r3 has nothing ahead of the base, r2 is the newest that does"


def test_merged_gone_unknown_and_own_branches_are_not_carried_on_from():
    rooms = _rooms(("r1", "task/s4-r1", {"merge_ok": True, "merged": True}), ("r2", "task/s4-r2", {}), ("r3", "", {}), ("r4", "task/s4-r4", {}))
    assert taskbranch.continuation(rooms, "r4", _ahead({"task/s4-r1": 5, "task/s4-r2": -1, "task/s4-r4": 2})) == ("", "")
    assert taskbranch.continuation(rooms, "r9", _ahead({"task/s4-r2": None, "task/s4-r4": 2})) == ("task/s4-r4", "r4")
    assert taskbranch.continuation([], "r1", _ahead({})) == ("", "") and taskbranch.for_new_room("", "t", "r1", _ahead({})) == ("", "")


def test_the_tree_is_cut_from_the_carried_branch_when_one_is_named(monkeypatch):
    sent = []
    monkeypatch.setattr(git._canvas, "oh_post", lambda path, body: sent.append(body["command"]) or {"stdout": "BRANCH:task/new\nBASE:x\n"})
    git.worktree_rebase_to_local("/w/new/q", "q", "task/new", "openhands/new", start="task/s4-r2")
    git.worktree_rebase_to_local("/w/new/q", "q", "task/new", "openhands/new")
    assert "git rev-parse --verify --quiet task/s4-r2 >/dev/null 2>&1 && BASE=task/s4-r2" in sent[0]
    assert sent[0].index("BASE=task/s4-r2") < sent[0].index('git reset --hard "$BASE"')
    assert "BASE=task" not in sent[1], "no start: cut from the base, as before"
