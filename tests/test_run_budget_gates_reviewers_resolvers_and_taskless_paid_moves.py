"""I2 round 2 (the start paths) and I10 (no budget configured: nothing changes).

Pinned here (offline):
  * a reviewer or a resolver started through `dispatch.start_conversation` is put against the budget of the task it serves (the places see no task for it)
  * a PAID move that names no task holds when a budget is set (`admission.NO_TASK`); nothing is held with no budget (I10)
  * a paid switch of a room whose goal record cannot be read holds; a room whose record is read and names no task is no run's money
  * the bridge holds a paid move for want of a channel to the panel ONLY when the host told it a budget is configured (`RUN_BUDGET_CONFIGURED`), and
    `rig-stack-env` fills that flag from rig.conf
  * the last-chance switch is written to `model_switches` BEFORE the switch, a failed one stays recorded, and no later entry pushes it out of the record
"""
import importlib.machinery
import importlib.util
import json
import os
import sys

import conftest
import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.lanes as lanes

GATEWAY = [{"alias": "code", "price_class": "free", "state": "ok"}, {"alias": "last-chance", "price_class": "priced", "state": "ok"}]


# ---------------------------------------------------------------------------------------------- 3: reviewers and resolvers

@pytest.mark.parametrize("role", ["reviewer", "resolver"])
def test_a_reviewer_or_resolver_start_is_budget_gated_on_the_task_it_serves(role, tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.dispatch as dispatch
    adm = dispatch._admission                                                         # the bridge loader gives this test's modules their own copies
    monkeypatch.setattr(adm._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(adm, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "task_hold_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "owner_waiting", lambda: [])
    monkeypatch.setattr(adm, "parked_hold", lambda *a, **kw: ("", ""))
    monkeypatch.setattr(adm, "lane_proven_free", lambda lane: False)                  # the reviewer's lane is a paid one
    monkeypatch.setattr(dispatch, "projects_taken", lambda projects: [])
    asked = []
    monkeypatch.setattr(adm, "budget_hold", lambda projects, task, **kw: asked.append((task, kw)) or "the run budget holds this task")
    queued = []
    monkeypatch.setattr(dispatch, "queue_task", lambda *a, **kw: queued.append(a))
    got = dispatch.start_conversation("go", "title", projects=["p"], reviewer=True, role=role, of="reviewed-cid", task="T-s2", tier="strong", needs_claim=False)
    assert got is None                                                                # refused by the budget through the one start gate
    assert asked and asked[0][0] == "T-s2" and asked[0][1]["paid"] is True and asked[0][1]["next_lane"] == "strong"
    assert queued == []                                                               # a reviewer is never queued as a task


def test_may_start_puts_the_budget_task_not_the_places_task_against_the_budget(monkeypatch):
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(admission, "lane_proven_free", lambda lane: False)
    asked = []
    monkeypatch.setattr(admission, "budget_hold", lambda projects, task, **kw: asked.append(task) or "held")
    assert admission.may_start(["p"], "", reviewer=True, lane="strong", grant=False, budget_task="T")[0] is False
    assert asked == ["T"]


# ---------------------------------------------------------------------------------------------- 3, 10: a paid move with no task

def test_a_paid_move_that_names_no_task_holds_with_a_budget_and_not_without(monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    assert admission.budget_hold(["P"], "", paid=True, next_lane="last-chance") == admission.NO_TASK
    assert admission.budget_hold_local(["P"], "", paid=True, lane="last-chance") == admission.NO_TASK
    assert admission.budget_hold(["P"], "", paid=False) == "" and admission.budget_hold_local(["P"], "", paid=False) == ""      # a free move goes on
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    assert admission.budget_hold(["P"], "", paid=True, next_lane="last-chance") == ""                                           # I10
    assert admission.budget_hold_local(["P"], "", paid=True, lane="last-chance") == ""


def test_the_bridge_holds_a_taskless_paid_move_when_the_host_says_a_budget_is_set(monkeypatch):
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.setattr(admission._budget, "is_on", lambda: False)                    # the bridge cannot read the knob
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: False)
    monkeypatch.setattr(admission._budget, "_panel_door", lambda: ("", ""))           # and has no panel to ask: the host's flag decides
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")
    assert admission.budget_hold(["P"], "", paid=True) == admission.NO_TASK
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")
    assert admission.budget_hold(["P"], "", paid=True) == ""


def _canvas_down(path, **kw):
    raise RuntimeError("the canvas does not answer")


def test_a_paid_switch_of_a_room_whose_record_cannot_be_read_holds_and_a_known_taskless_room_does_not(monkeypatch):
    """Round 5 (1): the real path - no project stub. A panel-dispatched room has no record file by design and `recall_goal` gives None inside its tag-retry
    window: its canvas tags name the task and the project, and the move is judged on them; tags that cannot be read hold it."""
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: None)              # unreadable
    monkeypatch.setattr(admission._canvas, "oh_get", _canvas_down)
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == admission.NO_TASK
    judged = []
    monkeypatch.setattr(admission, "budget_hold_local", lambda projects, task, **kw: judged.append((projects, task, kw["paid"])) or "held by the ledger")
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {"tags": {"task": "T", "project": "P"}})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == "held by the ledger"
    assert judged == [(["P"], "T", True)]                                              # judged on the tags' task and project
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {"tags": {"task": "T"}})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == admission.NO_PROJECT      # a task with no project to read its run under
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: {"project": "P", "title": "a chat"})      # read, and it names no task
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {"tags": {}})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""
    monkeypatch.setattr(admission._canvas, "oh_get", _canvas_down)
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == admission.NO_TASK     # its tags cannot be read: not known to be none
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: pytest.fail("I10: nothing is read"))
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""                # I10


# ---------------------------------------------------------------------------------------------- 5: I10 on a rig with no panel address

def test_no_panel_holds_a_paid_move_only_when_the_host_says_a_budget_is_set(monkeypatch):
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.setattr(budget, "_panel_door", lambda: ("", ""))
    monkeypatch.setattr(admission, "task_file_state", lambda *a, **kw: ({}, "", False))
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)
    assert admission.budget_hold(["P"], "T", paid=True, next_lane="strong") == ""     # no flag: the old behaviour
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")
    assert admission.budget_hold(["P"], "T", paid=True, next_lane="strong") == ""
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")
    assert admission.budget_hold(["P"], "T", paid=True, next_lane="strong") == admission.NO_CHANNEL
    assert admission.budget_hold(["P"], "T", paid=False, next_lane="code") == ""


def test_a_failed_check_in_the_bridge_holds_a_paid_move_only_with_a_budget_known_on(monkeypatch):
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)
    assert admission.unjudged_hold(RuntimeError("x"), paid=True) == ""
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")
    assert admission.unjudged_hold(RuntimeError("x"), paid=True)


def _stack_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STACKS_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["rig-stack-env"])
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stack-env")
    loader = importlib.machinery.SourceFileLoader("rig_stack_env_budget_flag", path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def test_rig_stack_env_fills_the_bridges_budget_flag_from_rig_conf(monkeypatch, tmp_path):
    mod = _stack_env(monkeypatch, tmp_path)
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    assert mod.budget_flag() == "off"
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "2.5")
    assert mod.budget_flag() == "on"
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "0")
    assert mod.budget_flag() == "off"
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "lots")
    assert mod.budget_flag() == "off"
    compose = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "compose.yaml"), encoding="utf-8").read()
    assert "RUN_BUDGET_CONFIGURED=${RUN_BUDGET_CONFIGURED:-}" in compose and budget.BRIDGE_FLAG == "RUN_BUDGET_CONFIGURED"


# ---------------------------------------------------------------------------------------------- 11: the last-chance entry

TIERS = [{"alias": "code"}, {"alias": "strong"}, {"alias": "last-chance", "costs": True}]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    store = {"rows": {}, "model": {"heir": "code"}, "at_switch": None, "ok": True}
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: json.loads(json.dumps(store["rows"].get(cid, {}))))
    monkeypatch.setattr(lanes._records, "save_goal", lambda cid, row: store["rows"].__setitem__(cid, json.loads(json.dumps(row))))
    monkeypatch.setattr(lanes._room, "conversation_model", lambda cid: store["model"].get(cid, "code"))
    monkeypatch.setattr(lanes._gateway, "litellm_tiers", lambda *a, **k: TIERS)
    monkeypatch.setattr(lanes._gateway, "lane_served", lambda *a, **k: {})
    monkeypatch.setattr(lanes, "budget_state", lambda: [("last-chance", "m", 0.2, 1.0)])

    def switch(cid, name, tries=2, rung=""):
        store["at_switch"] = json.loads(json.dumps(store["rows"].get(cid, {}).get("model_switches") or []))
        if store["ok"] == "raise":
            raise RuntimeError("the canvas died half-way")
        if store["ok"]:
            store["model"][cid] = name
        return bool(store["ok"])
    monkeypatch.setattr(lanes, "switch_and_verify", switch)
    return store


def _row(**extra):
    return dict({"task": "pf-03-s2-the-step-s1-a-part", "branch": "task/x", "projects": ["demo"], "created": "2026-10-17T20:00:00Z", "rounds_split": 1,
                 "inherit_of": "pred", "ladder_history": {"model_failures": {"strong": 1}, "model_attributed": 1, "from": "pred"}}, **extra)


@pytest.fixture
def budget_set(monkeypatch):
    monkeypatch.setattr(lanes._admission, "budget_configured", lambda: True)
    monkeypatch.setattr(lanes, "paid_switch_hold", lambda cid, name, rows=None: "")


def test_the_last_chance_entry_is_recorded_before_the_switch_and_confirmed_after(rig, budget_set):
    rig["rows"]["heir"] = _row()
    assert lanes.rotate_worker("heir", rig["rows"]["heir"], 1) == ("switched", "last-chance")
    assert [s["to"] for s in rig["at_switch"]] == ["last-chance"] and rig["at_switch"][0]["failed"] is True      # on the record when the call went out
    final = rig["rows"]["heir"]["model_switches"]
    assert len(final) == 1 and final[0]["to"] == "last-chance" and "failed" not in final[0] and final[0]["model_after"] == "last-chance"
    assert budget._rung_rooms([dict(rig["rows"]["heir"], _cid="heir")]) == {"heir"}


def test_a_last_chance_switch_that_fails_or_dies_stays_recorded_as_failed(rig, budget_set):
    rig["rows"]["heir"] = _row()
    rig["ok"] = "raise"
    with pytest.raises(RuntimeError):
        lanes.rotate_worker("heir", rig["rows"]["heir"], 1)
    kept = rig["rows"]["heir"]["model_switches"]
    assert len(kept) == 1 and kept[0]["to"] == "last-chance" and kept[0]["failed"] is True
    assert budget._rung_rooms([dict(rig["rows"]["heir"], _cid="heir")]) == {"heir"}      # counted conservatively: its rung rows are read
    rig["rows"]["heir2"] = _row()
    rig["model"]["heir2"] = "code"
    rig["ok"] = False
    status, _lane = lanes.rotate_worker("heir2", rig["rows"]["heir2"], 1)
    assert status in ("park", "split")
    assert [s["to"] for s in rig["rows"]["heir2"]["model_switches"]] == ["last-chance"] and rig["rows"]["heir2"]["model_switches"][0]["failed"] is True


def test_last_chance_entries_are_not_pushed_out_by_later_switches():
    old = [{"to": "last-chance", "at": 1}] + [{"to": "strong", "at": n} for n in range(2, 30)]
    kept = lanes.cap_switches(old, keep_rung=True)
    assert kept[0]["to"] == "last-chance" and len(kept) == 11 and kept[-1]["at"] == 29
    assert lanes.cap_switches([{"to": "provider/last-chance-fb1"}] * 3 + [{"to": "x"}] * 12, keep_rung=True)[:3] == [{"to": "provider/last-chance-fb1"}] * 3
    assert lanes.cap_switches(old, keep_rung=False) == old[-10:]                       # I10: with no budget the record is cut as it always was


def test_with_no_budget_a_last_chance_switch_is_recorded_as_it_always_was(rig, monkeypatch):
    """I10: no entry before the switch; a switch that dies leaves nothing (as before these branches), a refused one is recorded failed after it."""
    monkeypatch.setattr(lanes._admission, "budget_configured", lambda: False)
    monkeypatch.setattr(lanes, "paid_switch_hold", lambda cid, name, rows=None: "")
    rig["rows"]["heir"] = _row()
    assert lanes.rotate_worker("heir", rig["rows"]["heir"], 1) == ("switched", "last-chance")
    assert rig["at_switch"] == []                                                     # nothing written before the call
    assert [s["to"] for s in rig["rows"]["heir"]["model_switches"]] == ["last-chance"]
    rig["rows"]["heir2"] = _row()
    rig["ok"] = "raise"
    with pytest.raises(RuntimeError):
        lanes.rotate_worker("heir2", rig["rows"]["heir2"], 1)
    assert not rig["rows"]["heir2"].get("model_switches")
    rig["rows"]["heir3"] = _row()
    rig["ok"] = False
    lanes.rotate_worker("heir3", rig["rows"]["heir3"], 1)
    assert [(s["to"], s["failed"]) for s in rig["rows"]["heir3"]["model_switches"]] == [("last-chance", True)]
