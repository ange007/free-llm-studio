"""I2: the per-run budget is checked before every path that can start, resume or switch a room onto a paid rung, and fails CLOSED.

Pinned here (offline, no gateway):
  * the run's ledger counts the shared last-chance key's rows of the run's rooms; rows it cannot attribute to a room make the read incomplete
  * the read keeps the NEWEST room keys, and a cut read is incomplete (a paid move is held)
  * reviewer rooms count in the ledger
  * the budget is per ROOT task: the stages of a split bill against the task they came from
  * the whole bridge-side read has a deadline; a check that raises holds a paid lane; a free lane goes on
  * the owner-clearance probe of a read-only question writes nothing; the bridge's answer cache is bounded
  * an expired hold does not resume a room the budget / the places refuse; no panel and no local read holds a paid move
  * the lane the caller asks for decides paid-ness (resume, heir, fix round); an agent's own switch onto a paid lane asks the budget
"""
import time
from types import SimpleNamespace

import pytest

import rigcore.budget as budget
import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"
PAID = lambda lane: False                                           # noqa: E731
FREE = lambda lane: True                                            # noqa: E731


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "1")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    budget._TOLD.clear()
    return tmp_path


def _room(cid, task, n, **more):
    return dict({"_cid": cid, "task": task, "project": "P", "created": 1000.0 + n, "keyed": "room-%s-%s" % (cid, task)}, **more)


def _post(spends, rung_rows=None, seen=None):
    """A route: alias -> the spend of its one row; the rung key answers `rung_rows` ([spend, metadata])."""
    def post(url, token, alias, since, timeout):
        if seen is not None:
            seen.append((alias, since, timeout))
        if alias == budget.RUNG_ALIAS:
            return {"ok": True, "columns": ["spend", "key_alias", "spend_logs_metadata"],
                    "rows": [[s, alias, m] for s, m in (rung_rows or [])]}, ""
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[spends.get(alias, 0.0), alias]]}, ""
    return post


def _admit(rows, post, lane_free=PAID, task="T", **more):
    runstate.ensure_run("P", task, TEXT)
    return budget.admit_run("P", task, rows, text=TEXT, post=post, lane_free=lane_free, **more)


def test_the_last_chance_spend_of_a_room_trips_the_run_budget(world):
    rows = [_room("cid1", "T", 1, model_switches=[{"to": "last-chance"}])]
    rung = [(0.9, {"room": "cid1", "caller": "ladder-last-chance"}), (50.0, {"room": "other-run-room"})]
    hold, why = _admit(rows, _post({"room-cid1-T": 0.2}, rung))
    assert hold is True and "budget" in why
    assert parked.read_parks(str(world / "goals"))["P/T"]["kind"] == "budget"


def test_rung_rows_that_name_no_room_make_the_read_incomplete_and_hold_a_paid_move(world):
    rows = [_room("cid1", "T", 1, model_switches=[{"to": "last-chance"}])]
    paid = _admit(rows, _post({"room-cid1-T": 0.1}, [(0.2, None)]), lane_free=PAID)
    assert paid[0] is True and "could not be read" in paid[1]
    assert runstate.read_run("P", "T")["usage"]["complete"] is False
    assert _admit(rows, _post({"room-cid1-T": 0.1}, [(0.2, None)]), lane_free=FREE) == (False, "")      # a free lane goes on


def test_a_room_never_moved_to_last_chance_costs_no_rung_read(world):
    seen = []
    _admit([_room("cid1", "T", 1)], _post({"room-cid1-T": 0.1}, seen=seen))
    assert [a for a, _s, _t in seen] == ["room-cid1-T"]


def test_the_newest_keys_are_read_and_a_cut_read_is_incomplete(world):
    rows = [_room("c%02d" % n, "T", n) for n in range(budget.MAX_ALIASES + 3)]
    seen = []
    hold, why = _admit(rows, _post({}, seen=seen))
    asked = [a for a, _s, _t in seen]
    assert "room-c00-T" not in asked and asked[-1] == "room-c12-T" and len(asked) == budget.MAX_ALIASES
    assert hold is True and "more than" in why                       # paid lane held: the oldest rooms' spend was not read
    assert runstate.read_run("P", "T")["usage"]["complete"] is False
    assert _admit(rows, _post({}), lane_free=FREE) == (False, "")


def test_a_late_paid_room_over_the_ceiling_parks_even_with_many_rooms(world):
    rows = [_room("c%02d" % n, "T", n) for n in range(budget.MAX_ALIASES + 3)]
    hold, _why = _admit(rows, _post({"room-c12-T": 5.0}))
    assert hold is True and parked.read_parks(str(world / "goals"))["P/T"]["kind"] == "budget"


def test_a_reviewer_rooms_spend_is_the_runs(world):
    rows = [_room("cid1", "T", 1), _room("rev1", "T", 2, review_of="cid1")]
    hold, _why = _admit(rows, _post({"room-cid1-T": 0.3, "room-rev1-T": 0.9}))
    assert hold is True and parked.read_parks(str(world / "goals"))["P/T"]["kind"] == "budget"


def test_a_task_split_into_stages_is_one_budget_the_third_stage_is_held(world, monkeypatch):
    tasks = world / "P" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "R.md").write_text("---\ntitle: R\nblocked_on: split into R-s1 R-s2 R-s3\n---\nbody\n", encoding="utf-8")
    for n in (1, 2, 3):
        (tasks / ("R-s%d.md" % n)).write_text("---\ntitle: S%d\nparent: R\nlane: code\n---\nbody\n" % n, encoding="utf-8")
    runstate.ensure_run("P", "R", (tasks / "R.md").read_text(encoding="utf-8"))
    rows = [_room("c%d" % n, "R-s%d" % n, n) for n in (1, 2, 3)]
    spends = {"room-c1-R-s1": 0.4, "room-c2-R-s2": 0.4, "room-c3-R-s3": 0.4}
    root = str(world / "P")
    verdicts = []
    for n in (1, 2, 3):
        task = "R-s%d" % n
        stage_text = (tasks / (task + ".md")).read_text(encoding="utf-8")
        runstate.ensure_run("P", task, stage_text)
        verdicts.append(budget.admit_run("P", task, rows[:n], root=root, text=stage_text, post=_post(spends), lane_free=PAID)[0])
    assert verdicts == [False, False, True]                          # 0.4, 0.8, then 1.2 of one root's 1.00 - each stage alone would pass
    assert parked.read_parks(str(world / "goals"))["P/R-s3"]["kind"] == "budget"


def test_the_parent_chain_is_followed_and_a_cycle_or_a_missing_parent_is_safe(world):
    files = {"A": "---\nparent: B\n---\n", "B": "---\nparent: A\n---\n", "S": "---\nparent: GONE\n---\n", "S2": "---\nparent: S\n---\n"}
    read = lambda project, name: files.get(name, "")                # noqa: E731
    assert budget.root_task("P", "A", files["A"], read) == "A"        # a cycle: the task itself
    assert budget.root_task("P", "S2", files["S2"], read) == "S"      # the parent of S cannot be read: S is the root, said once
    assert budget.root_task("P", "X", "---\ntitle: x\n---\n", read) == "X"


def test_the_bridge_side_read_is_bounded_by_a_deadline(world):
    seen = []
    _admit([_room("cid1", "T", 1)], _post({}, seen=seen), deadline=time.time() + budget.HOST_READ_DEADLINE_S, margin_s=0)
    assert seen and all(timeout <= budget.HOST_READ_DEADLINE_S for _a, _s, timeout in seen)


def test_a_check_that_raises_holds_a_paid_lane_and_lets_a_free_one_go(world, monkeypatch):
    def boom(*args, **kw):
        raise RuntimeError("index error")
    monkeypatch.setattr(budget, "_ledger_rooms", boom)
    assert _admit([_room("cid1", "T", 1)], _post({}), lane_free=PAID)[0] is True
    assert _admit([_room("cid1", "T", 1)], _post({}), lane_free=FREE) == (False, "")


def test_a_read_only_probe_does_not_consume_the_owners_clearance(world, monkeypatch):
    seen = {}
    monkeypatch.setattr(budget._parked, "read_parks", lambda folder: {"P/T": {"kind": "budget", "at": 2000.0}})
    monkeypatch.setattr(budget._parked, "lifted", lambda entry, cleared: False)
    monkeypatch.setattr(budget._editsig, "cleared_used", lambda *a, **kw: seen.update(kw) or "")
    budget._lifted_by_owner("", "P", "T", 1000.0, text="---\ncleared_on: 2026-11-01\n---\n", readonly=True)
    assert seen["write"] is False
    budget._lifted_by_owner("", "P", "T", 1000.0, text="---\ncleared_on: 2026-11-01\n---\n")
    assert seen["write"] is True


def test_the_hosts_answer_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(budget, "_panel_door", lambda: ("http://panel", "tok"))
    budget.HOST_ASK_CACHE.clear()
    answer = lambda url, token, body: {"hold": False, "budget_on": True}      # noqa: E731
    for n in range(budget.HOST_ASK_CACHE_MAX * 2):
        budget.ask_host("P", "T%d" % n, ask=answer, now=1000.0)
    assert len(budget.HOST_ASK_CACHE) <= budget.HOST_ASK_CACHE_MAX


# ------------------------------------------------------------------------------------------------ the bridge's own paths

@pytest.fixture
def bridge(monkeypatch):
    import rigcore.admission as admission
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(admission, "owner_waiting", lambda: [])
    monkeypatch.setattr(admission, "parked_hold", lambda *a, **kw: ("", ""))
    monkeypatch.setattr(admission, "_canvas_rows", lambda: [])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission, "rounds_waiting", lambda: [])
    return admission


def test_a_resume_asks_the_budget_on_the_lane_the_room_is_on(bridge, monkeypatch):
    asked = []
    monkeypatch.setattr(bridge, "budget_hold", lambda projects, task, **kw: asked.append(kw) or "the run budget holds this task")
    monkeypatch.setattr(bridge, "lane_proven_free", lambda lane: lane == "code")
    assert bridge.may_start(["P"], "T", replaces="c1", lane="strong", grant=False) == (False, "the run budget holds this task")
    assert asked[-1]["paid"] is True and asked[-1]["next_lane"] == "strong"
    bridge.may_start(["P"], "T", replaces="c1", lane="code", grant=False)
    assert asked[-1]["paid"] is False
    asked.clear()
    bridge.may_start(["P"], "T", replaces="c1", reviewer=True, lane="code", grant=False)
    assert asked == []                                               # a reviewer on a free lane is not asked; on a paid one it is
    bridge.may_start(["P"], "T", replaces="c1", reviewer=True, lane="strong", grant=False)
    assert asked and asked[-1]["paid"] is True


def test_no_panel_and_no_local_read_holds_a_paid_move_only(bridge, monkeypatch):
    monkeypatch.setattr(bridge._budget, "reads_locally", lambda: False)
    monkeypatch.setattr(bridge._budget, "_panel_door", lambda: ("", ""))
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")
    assert bridge.budget_hold(["P"], "T", paid=True, next_lane="strong") == bridge.NO_CHANNEL
    assert bridge.budget_hold(["P"], "T", paid=False, next_lane="code") == ""


def test_a_budget_check_that_raises_in_the_bridge_holds_a_paid_move(bridge, monkeypatch):
    monkeypatch.setattr(bridge._budget, "reads_locally", lambda: True)
    monkeypatch.setattr(bridge._budget, "is_on", lambda: True)
    monkeypatch.setattr(bridge, "task_file_state", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("shell down")))
    monkeypatch.setattr(bridge, "lane_proven_free", lambda lane: lane == "code")
    assert bridge.budget_hold_local(["P"], "T", lane="strong")
    assert bridge.budget_hold_local(["P"], "T", lane="code") == ""


@pytest.fixture
def parkhold(monkeypatch):
    import rigcore.review.parkhold as ph
    calls = []
    monkeypatch.setattr(ph._holds, "clean", lambda folder: None)
    monkeypatch.setattr(ph._holds, "active", lambda folder, project, task: None)
    monkeypatch.setattr(ph._records, "iter_goals", lambda: [("cid1", {"park_paused": {"kind": ph._holds.HELD}, "task": "T", "project": "P", "projects": ["P"]})])
    monkeypatch.setattr(ph._records, "update_goal", lambda cid, fn, light=False: calls.append(("update", cid)))
    monkeypatch.setattr(ph._canvas, "oh_get", lambda path: {"execution_status": "paused"})
    monkeypatch.setattr(ph._canvas, "agent_control", lambda cid, action: calls.append((action, cid)))
    ph._REFUSED.clear()
    return ph, calls


@pytest.mark.parametrize("why", ["the run budget holds this task", "no free place: rooms.max_running is full"])
def test_an_expired_hold_does_not_resume_a_room_the_gate_refuses(parkhold, monkeypatch, why):
    ph, calls = parkhold
    monkeypatch.setattr(ph._admission, "may_start", lambda *a, **kw: (False, why))
    assert ph.resume_expired_pauses() == 0
    assert calls == []                                               # not resumed, `park_paused` kept
    ph.resume_expired_pauses()
    assert calls == []


def test_an_expired_hold_resumes_when_the_gate_allows(parkhold, monkeypatch):
    ph, calls = parkhold
    states = iter(["paused", "running"])
    monkeypatch.setattr(ph._canvas, "oh_get", lambda path: {"execution_status": next(states)})
    monkeypatch.setattr(ph._admission, "may_start", lambda *a, **kw: (True, ""))
    assert ph.resume_expired_pauses() == 1
    assert ("resume", "cid1") in calls


def test_an_agents_own_switch_onto_a_lane_with_a_paid_fallback_link_is_paid_and_asks_the_budget(monkeypatch):
    import rigcore.common.ladder as ladder
    from rigcore.panel import dispatching
    rows = [{"alias": "code", "costs": False, "price_class": "free"}, {"alias": "code-fb1", "costs": True, "price_class": "priced"},
            {"alias": "fast", "costs": False, "price_class": "free"}]
    monkeypatch.setattr(dispatching, "_legacy_panel", SimpleNamespace(_ladder=ladder, rigconf={"CANVAS_LANES": "code fast"}))
    lanes, paid = dispatching.agent_lanes(rows)
    assert paid == ["code"] and lanes == ["fast"]
