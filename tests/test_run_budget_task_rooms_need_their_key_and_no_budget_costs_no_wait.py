"""I2 / I10 round 7: with a run budget a TASK room the bridge makes gets a key of its own or does not start; with none, a room operation waits for nothing;
and every paid move the supervisors make is asked of the one guard.

Pinned here (offline, no gateway, no canvas):
  * `create_room` on the bridge (no management token): a room that must have a key and got none from the panel is refused (`RoomRefused`, kind
    `key`) before any keyless switch; one the panel keyed starts; one that need not have a key runs as before. A room built from the settings that
    would start on its create is not made at all when it must have a key
  * `start_conversation` drops a refused room (canvas and record), queues a new task again (retried on the next pass) and starts nothing;
    `key_required_for`: a task room with a budget only - not a room of no task, not a person's own start, nothing with no budget
  * the bridge with no budget and the panel down: N moves cost ONE bounded ask, in this process and in the next one (the answer is kept in the state folder)
  * the family prefetch uses the fraction of a second left (no floor that skips it) and its HTTP call is cut at the deadline
  * the stuck guard, the tool-schema escalation, the call-leak move and the chat ladder ask the one guard: a held run's room stays, an owner's chat
    (task known to be none) moves; the stuck guard says "the model was switched" only when it was
"""
import types

import pytest

import conftest
import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.config as config
import rigcore.lanes as lanes

CID = "11111111-2222-3333-4444-555555555555"


# ---------------------------------------------------------------------------------------------- 3a: a task room's key is required

@pytest.fixture
def D(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as dispatch
    dispatch.starting_instruction = lambda: ""
    return dispatch


def _spec(D, role="task", **kw):
    kw.setdefault("hook_config", {"pre_tool_use": [{"hooks": [{"command": "guard"}]}]})
    kw.setdefault("room_cid", CID)
    return D.room_spec(role, "the brief", kw.pop("projects", ["vicus"]), **kw)


def test_a_room_that_must_have_a_key_and_got_none_is_refused_before_any_keyless_switch(D, monkeypatch):
    spec = _spec(D, agent_profile="worker-lib", profile_id="p", native_tree=True, lane="strong", task="t", key_required=True)
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: None)              # the panel did not mint one
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: pytest.fail("a room that must have a key is not switched onto the shared one"))
    with pytest.raises(D.RoomRefused) as refused:
        D.create_room(spec, post=lambda path, body: {"id": CID})
    assert refused.value.kind == "key" and refused.value.cid == CID
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: {"ok": True, "lane": "strong", "keyed": "room-11111111-t", "key_why": ""})
    assert D.create_room(spec, post=lambda path, body: {"id": CID})["keyed"] == "room-11111111-t"
    spec.key_required = False                                                     # no budget: today's behaviour, the shared key
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: None)
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {"lane": "strong", "keyed": "", "key_why": "no key of its own"})
    assert D.key_state(D.create_room(spec, post=lambda path, body: {"id": CID})) == "no: no key of its own"


def test_a_settings_room_that_would_start_on_its_create_is_not_made_when_it_must_have_a_key(D, monkeypatch):
    spec = _spec(D, role="chat", agent_profile="", native_tree=False, task="t", key_required=True)
    with pytest.raises(D.RoomNotBuilt):
        D.create_room(spec, post=lambda path, body: pytest.fail("nothing is created"))


def test_start_conversation_drops_a_refused_room_queues_the_task_and_starts_nothing(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.dispatch as dispatch
    adm = dispatch._admission
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(adm._budget, "reads_locally", lambda: True)
    monkeypatch.setattr(adm._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(dispatch._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(adm, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "task_hold_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "may_start", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(dispatch, "projects_taken", lambda projects: [])
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    made, dropped, queued = [], [], []

    def create(spec):
        made.append((spec.room_cid, spec.key_required))
        raise dispatch.RoomRefused(spec.room_cid, "no key could be minted for this room, so it was not started: the panel did not mint one", "key")
    monkeypatch.setattr(dispatch, "create_room", create)
    monkeypatch.setattr(dispatch, "drop_unstarted_room", lambda cid, why="": dropped.append(cid))
    monkeypatch.setattr(dispatch, "queue_task", lambda *a, **kw: queued.append(kw.get("task")))
    assert dispatch.start_conversation("go", "title", projects=["p"], task="T", needs_claim=False) is None
    assert made and made[0][1] is True                                            # a task room with a budget must have its key
    assert dropped == [made[0][0]] and queued == ["T"]                            # dropped, and the task is queued again for the next pass
    assert dispatch.NO_PLACE[0].startswith("no key could be minted")


def test_a_key_is_required_only_of_a_task_room_of_the_rigs_own_with_a_budget(D, monkeypatch):
    monkeypatch.setattr(D._admission, "budget_configured", lambda: True)
    assert D.key_required_for("T") is True
    assert D.key_required_for("") is False                                        # a room of no task: no run's money
    assert D.key_required_for("T", by_person=True) is False                       # a person's own start (owner rule)
    monkeypatch.setattr(D._admission, "budget_configured", lambda: False)
    assert D.key_required_for("T") is False                                       # I10


def test_a_dropped_room_leaves_no_record_behind(D, monkeypatch):
    D._records.update_goal(CID, lambda row: row.update(task="T", task_of="x"), light=True)
    assert D._records.peek_goal(CID)
    monkeypatch.setattr(D._canvas, "oh_post", lambda *a, **kw: {})
    deleted = []
    monkeypatch.setattr(D.requests, "delete", lambda url, **kw: deleted.append(url) or types.SimpleNamespace(status_code=204))     # the canvas confirmed it
    D.drop_unstarted_room(CID)
    assert D._records.peek_goal(CID) is None and deleted and deleted[0].endswith(CID)


# ---------------------------------------------------------------------------------------------- 4: no budget, the panel down: no wait per move

@pytest.fixture
def bridge(tmp_path, monkeypatch):
    token = tmp_path / "panel-token"
    token.write_text("tok\n", encoding="utf-8")
    monkeypatch.setattr(config, "PANEL_BASE_URL", "http://panel.test:8099")
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)                    # the host did not say a budget is set
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    monkeypatch.setattr(budget, "_CONFIGURED", {})
    store = {"room%d" % n: {"projects": ["P"], "task": "T%d" % n} for n in range(5)}
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: store.get(cid))
    monkeypatch.setattr(admission._records, "peek_goal", lambda cid, snap_dir=None: store.get(cid))
    monkeypatch.setattr(admission._records, "peek_retired", lambda cid, snap_dir=None: None)
    monkeypatch.setattr(admission, "_room_tags", lambda cid: {})
    monkeypatch.setattr(lanes._gateway, "litellm_tiers", lambda *a, **k: [{"alias": "last-chance", "price_class": "priced", "state": "ok"}])
    monkeypatch.setattr(admission, "budget_hold_local", lambda *a, **k: pytest.fail("the bridge reads nothing locally"))
    asked = []
    return asked


def test_no_budget_and_the_panel_down_costs_one_bounded_ask_not_one_per_move(bridge, monkeypatch):
    asked = bridge
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: asked.append(body))      # the panel does not answer (None)
    for n in range(5):
        assert lanes.paid_switch_hold("room%d" % n, "last-chance") == ""
        assert admission.room_budget_hold("room%d" % n, lane="last-chance") == ""
        assert admission.budget_hold(["P"], "T%d" % n, paid=True, next_lane="last-chance") == ""
    assert len(asked) == 1
    budget._CONFIGURED.clear()                                                    # the next goal-watch process: its memory is new, the state folder is not
    budget.HOST_ASK_CACHE.clear()
    assert lanes.paid_switch_hold("room0", "last-chance") == "" and admission.budget_hold(["P"], "T9", paid=True) == ""
    assert len(asked) == 1 and admission.budget_surely_off() is True


def test_no_budget_on_the_host_is_asked_once_and_then_known(bridge, monkeypatch):
    asked = bridge
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: asked.append(body) or {"ok": True, "hold": False, "reason": "", "budget_on": False})
    for n in range(5):
        assert lanes.paid_switch_hold("room%d" % n, "last-chance") == ""
        assert admission.budget_hold(["P"], "T%d" % n, paid=True) == ""
    assert len(asked) == 1


def test_a_budget_the_panel_just_said_is_on_is_not_forgotten_by_a_failed_ask(bridge, monkeypatch):
    asked = bridge
    answers = [{"ok": True, "hold": False, "reason": "", "budget_on": True}, None]
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: asked.append(body) or (answers.pop(0) if answers else None))
    assert admission.budget_hold(["P"], "T0", paid=True) == ""
    assert admission.budget_hold(["P"], "T1", paid=True) == budget.COULD_NOT_ASK     # the flag is unset, but the panel said on a moment ago: held


# ---------------------------------------------------------------------------------------------- 5: the prefetch's deadline

def test_the_prefetch_uses_the_fraction_of_a_second_left_and_cuts_its_http_call_there(monkeypatch):
    calls = []
    monkeypatch.setattr(admission._canvas, "oh_post", lambda path, body, **kw: calls.append((body, kw)) or {"stdout": ""})
    admission.prefetch_task_files("P", ["A", "B"], deadline=admission.time.time() + 0.6)
    assert len(calls) == 1                                                        # a floor to whole seconds skipped it
    body, kw = calls[0]
    assert body["timeout"] == 1 and 0 < kw["timeout"] <= 0.6


# ---------------------------------------------------------------------------------------------- 7, 8: the supervisors' paid moves

@pytest.fixture
def held(monkeypatch):
    """A run budget whose ledger holds every TASK room's paid move; a room whose task is known to be none (an owner's chat) is no run's money. Armed through
    the module under test (`arm(module)`): an earlier bridge load may have given this process a newer `rigcore`, and the guard must be the one it calls."""
    store = {"task-room": {"projects": ["P"], "task": "T", "call_leaks": 2}, "chat": {"projects": ["P"], "title": "an owner's chat", "call_leaks": 2}}
    switched = []

    def arm(module):
        adm = module._lanes._admission
        monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
        monkeypatch.setattr(adm._budget, "reads_locally", lambda: True)
        monkeypatch.setattr(adm._records, "recall_goal", lambda cid: store.get(cid))
        monkeypatch.setattr(adm._records, "peek_goal", lambda cid, snap_dir=None: store.get(cid))
        monkeypatch.setattr(adm._records, "peek_retired", lambda cid, snap_dir=None: None)
        monkeypatch.setattr(adm._records, "save_goal", lambda cid, row: store.__setitem__(cid, dict(row)))
        monkeypatch.setattr(adm._records, "binding_tier", lambda key: "")
        monkeypatch.setattr(adm, "_room_tags", lambda cid: {})
        monkeypatch.setattr(adm, "budget_hold_local", lambda projects, task, **kw: "the run budget of %s is spent" % task)
        monkeypatch.setattr(module._lanes._gateway, "litellm_tiers", lambda *a, **k: [{"alias": a, "price_class": "priced", "state": "ok"}
                                                                                      for a in ("strong", "code", "code-was", "review")])
        monkeypatch.setattr(module._lanes, "next_rung", lambda model: "strong")
        monkeypatch.setattr(module._dispatch, "switch_profile", lambda cid, tier: switched.append((cid, tier)) or {"model": tier})
        return store, switched
    return arm


def test_the_stuck_guard_does_not_say_the_model_was_switched_when_the_switch_was_held(held, monkeypatch):
    import rigcore.supervise.stall as stall
    _store, switched = held(stall)
    monkeypatch.setattr(stall._nudges, "stuck_nudges", lambda key: [{"at": 1.0}])
    monkeypatch.setattr(stall._nudges, "record_nudge", lambda key, kept: None)
    monkeypatch.setattr(stall, "loop_evidence", lambda cid: {"what": "ls", "count": 3, "output": "", "klass": "same_output", "tool": ""})
    monkeypatch.setattr(stall._room, "conversation_model", lambda cid: "code")
    monkeypatch.setattr(stall._state, "STATE", {})
    monkeypatch.setattr(stall._state, "save_state", lambda state: None)
    told = []
    monkeypatch.setattr(stall._room, "inject", lambda key, cid, text: told.append(text) or True)
    hint = stall._i18n.tr("loop_model_switched")
    assert hint
    said = stall.stuck_recover("k1", 1, None, "task-room", "ls", 600)
    assert switched == [] and hint not in told[-1] and "the run budget of T is spent" in said
    stall.stuck_recover("k2", 1, None, "chat", "ls", 600)
    assert switched == [("chat", "strong")] and hint in told[-1]


def test_the_tool_schema_escalation_asks_the_guard(held, monkeypatch):
    import rigcore.supervise.nudges as nudges
    _store, switched = held(nudges)
    monkeypatch.setattr(nudges, "hint_due", lambda key, cid, flag: True)
    monkeypatch.setattr(nudges, "hint_spent", lambda key, cid, flag: None)
    monkeypatch.setattr(nudges._room, "conversation_model", lambda cid: "code")
    monkeypatch.setattr(nudges._room, "inject", lambda *a, **kw: True)
    monkeypatch.setattr(nudges._notify, "say", lambda *a, **kw: None)
    broken = [{"kind": "AgentErrorEvent", "error": "error validating tool call"}] * 3
    assert nudges.escalate_broken_tools("k", "task-room", 1, None, broken) is False and switched == []
    assert nudges.escalate_broken_tools("k", "chat", 1, None, broken) is True and switched == [("chat", "strong")]


def test_the_call_leak_move_asks_the_guard_and_is_asked_again_while_held(held, monkeypatch):
    import rigcore.supervise.nudges as nudges
    store, switched = held(nudges)
    monkeypatch.setattr(nudges, "call_leaked", lambda text: True)
    monkeypatch.setattr(nudges._notify, "say_conv", lambda *a, **kw: None)
    assert nudges.nudge_lost_call("k", "task-room", 1, None, "a call as text") is False
    assert switched == [] and not store["task-room"].get("call_leak_moved")       # not marked moved: asked again
    assert nudges.nudge_lost_call("k", "chat", 1, None, "a call as text") is True
    assert switched == [("chat", "code-was")] and store["chat"]["call_leak_moved"] is True


def test_the_chat_ladder_asks_the_guard(held, monkeypatch):
    import rigcore.handover as handover
    _store, switched = held(handover)
    monkeypatch.setattr(handover._room, "is_panel_room", lambda cid: False)
    monkeypatch.setattr(handover._records, "_stage", lambda key: {})
    monkeypatch.setattr(handover._records, "_set_stage", lambda key, **kw: None)
    monkeypatch.setattr(handover._records, "saved_plan_items", lambda cid, key: 3)
    monkeypatch.setattr(handover._room, "conversation_model", lambda cid: "plan")
    monkeypatch.setattr(handover._room, "inject", lambda *a, **kw: True)
    monkeypatch.setattr(handover._notify, "say", lambda *a, **kw: None)
    assert handover.tier_ladder("k", "task-room", 1, None, []) is False and switched == []
    assert handover.tier_ladder("k", "chat", 1, None, []) is True and switched == [("chat", "code")]
