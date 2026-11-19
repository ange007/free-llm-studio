"""B2 (F1-F5 review, I2): the run budget did nothing on most paths that open a room.

Before: the check sat under `AUTODISPATCH_RUNS != off` (so `AUTODISPATCH_RUNS_BUDGET_USD` alone did nothing), a run record was made only by a route /
plan / split commit (a `scout: skip` bypass, a task run whole, a stage already carrying its `lane:` had none and was never budgeted), and the rooms the
bridge opens itself (heirs, fix rounds, resumes) never asked. Now one entry, `budget.admit_run`, runs whenever a budget is set: it starts the run record if
missing, reads the ledger, parks a run at the ceiling, and `scouting.run_gate` (dispatcher: `before_room` and `picking.pick_with_lane_gate`) and
`admission.may_start` (the bridge) both ask it.
"""

import pytest

import rigcore.common.parked as parked
import rigcore.common.runstate as runstate

ALIAS = "room-abc12345-T"
ROWS = [{"task": "T", "project": "P", "created": 1000.0, "keyed": ALIAS}]
TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"


def _post(spend):
    def post(url, token, alias, since, timeout):
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[spend, alias]]}, ""
    return post


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    tasks = tmp_path / "P" / "docs" / "TASKS"          # <projects root>/P is the project's tree
    tasks.mkdir(parents=True)
    (tasks / "T.md").write_text(TEXT, encoding="utf-8")
    return tmp_path


def _scouting(monkeypatch, runs_mode="off", spend=4.0):
    import rigcore.dispatcher.scouting as scouting
    monkeypatch.setattr(scouting._knobs, "RUNS_MODE", runs_mode)
    monkeypatch.setattr(scouting._taskstate, "run_read", lambda what: ROWS if what == "rows" else {})
    monkeypatch.setattr(scouting._parked, "stage_depth", lambda root, project, task, text=None: None)
    monkeypatch.setattr(scouting._explain, "say_line", lambda line: None)
    monkeypatch.setattr(scouting._budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(scouting._budget, "_route_post", _post(spend))
    scouting._GATED.clear()
    return scouting


def test_the_budget_knob_alone_parks_an_over_budget_run_with_the_runs_mode_off(world, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    scouting = _scouting(monkeypatch, runs_mode="off")
    assert runstate.read_run("P", "T") == {}                              # nothing made a record: no route/plan/split commit
    assert scouting.run_gate("P", "T", str(world / "P")) is True          # ... and the gate still parks the run
    assert parked.read_parks(str(world / "goals"))["P/T"]["kind"] == "budget"
    assert runstate.read_run("P", "T")["status"] == "parked"


def test_a_run_with_no_commit_point_gets_its_record_before_its_room_opens(world, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "30")               # under the ceiling: the room opens, the record is what is new
    scouting = _scouting(monkeypatch, runs_mode="off", spend=1.0)
    assert scouting.run_gate("P", "T", str(world / "P")) is False
    rec = runstate.read_run("P", "T")
    assert rec["since"] > 0 and rec["usage"]["spend"] == pytest.approx(1.0)


def test_no_budget_set_writes_and_reads_nothing(world, monkeypatch):
    scouting = _scouting(monkeypatch, runs_mode="off")
    assert scouting.run_gate("P", "T", str(world / "P")) is False
    assert runstate.read_run("P", "T") == {}
    assert not (world / "runs" / "P").exists()


def test_the_gate_answer_is_kept_for_the_tick_so_the_ledger_is_read_once(world, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "30")
    scouting = _scouting(monkeypatch, runs_mode="off", spend=1.0)
    reads = []
    monkeypatch.setattr(scouting._budget, "_route_post", lambda *a: reads.append(a) or _post(1.0)(*a))
    scouting.begin_tick()
    try:
        scouting.run_gate("P", "T", str(world / "P"))
        scouting.run_gate("P", "T", str(world / "P"))
    finally:
        scouting.end_tick()
    assert len(reads) == 1


def _pick(world, monkeypatch, spend):
    import rigcore.dispatcher.picking as picking
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    _scouting(monkeypatch, runs_mode="off", spend=spend)
    monkeypatch.setattr(picking._knobs, "PROJECTS_ROOT", str(world))
    # the `scout: skip` task: pick_after_split returns it as it is, never through before_room
    monkeypatch.setattr(picking, "pick_after_split", lambda candidates, state, live, called=False: candidates[0])
    monkeypatch.setattr(picking._laneread, "dispatch_lane", lambda project, task: ("code", "its own lane"))
    return picking, ("P/T", "P", {"id": "T"})


def test_a_scout_skip_task_over_budget_is_not_picked(world, monkeypatch):
    picking, entry = _pick(world, monkeypatch, spend=4.0)
    assert picking.pick_with_lane_gate([entry], {}, True, "code") == (None, [])
    assert parked.read_parks(str(world / "goals"))["P/T"]["kind"] == "budget"


def test_a_scout_skip_task_under_budget_is_picked(world, monkeypatch):
    picking, entry = _pick(world, monkeypatch, spend=1.0)
    picked, refused = picking.pick_with_lane_gate([entry], {}, True, "code")
    assert picked is entry and refused == []


def _bridge(monkeypatch, spend):
    import rigcore.admission as admission
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission, "task_file_state", lambda project, task, fresh=False: ({}, TEXT, False))
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: ROWS)
    monkeypatch.setattr(admission._budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(admission._budget, "_route_post", _post(spend))
    return admission


def test_the_bridge_refuses_a_heir_or_fix_room_of_a_run_over_budget(world, monkeypatch):
    admission = _bridge(monkeypatch, spend=4.0)
    why = admission.budget_hold(["P"], "T")
    assert "run budget of $3.00 reached" in why
    assert runstate.read_run("P", "T")["status"] == "parked"             # the record was started by the bridge's own check


def test_the_bridge_lets_a_run_under_budget_start(world, monkeypatch):
    admission = _bridge(monkeypatch, spend=1.0)
    assert admission.budget_hold(["P"], "T") == ""


def test_the_bridge_asks_nothing_when_no_budget_is_set(world, monkeypatch):
    admission = _bridge(monkeypatch, spend=4.0)
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    assert admission.budget_hold(["P"], "T") == ""
    assert runstate.read_run("P", "T") == {}


def test_may_start_asks_the_budget_for_a_room_of_the_rigs_own(world, monkeypatch):
    admission = _bridge(monkeypatch, spend=4.0)
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(admission, "owner_waiting", lambda: [])
    monkeypatch.setattr(admission, "parked_hold", lambda *a, **k: ("", ""))
    ok, why = admission.may_start(["P"], "T", replaces="abc")
    assert ok is False and "run budget" in why
