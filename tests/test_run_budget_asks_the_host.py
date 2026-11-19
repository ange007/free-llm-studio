"""HIGH 1 (independent review): the run-budget checks run inside the studio-bridge container, which has no /etc/rig.conf, no runs dir and no spend token.
There the bridge ASKS THE HOST (`rigcore.budget.ask_host` -> panel `POST /api/run-budget`); where the configuration is readable the answer is computed locally.
A host that does not answer holds a PAID move only; a budget that is off on the host leaves the bridge as it was (I10)."""
import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.config as config
import rigcore.lanes as lanes

GATEWAY = [{"alias": "code", "price_class": "free", "state": "ok"}, {"alias": "last-chance", "price_class": "priced", "state": "ok"}]


@pytest.fixture
def bridge(tmp_path, monkeypatch):
    """A process with no readable budget configuration but a panel to ask."""
    token = tmp_path / "panel-token"
    token.write_text("tok\n", encoding="utf-8")
    monkeypatch.setattr(config, "PANEL_BASE_URL", "http://panel.test:8099")
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")                            # the host told the bridge a budget is set
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    monkeypatch.setattr(budget, "_CONFIGURED", {})
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: {"task": "T", "project": "P"})
    monkeypatch.setattr(lanes._records, "row_projects", lambda row: ["P"])
    local = []
    monkeypatch.setattr(admission, "budget_hold_local", lambda *a, **k: local.append(1) or "")
    asked = []

    def host(answer):
        def ask(url, tok, body):
            asked.append((url, tok, body))
            return None if isinstance(answer, Exception) else answer
        monkeypatch.setattr(budget, "_ask_panel", ask)
    return host, asked, local


def test_host_says_hold_the_move_is_held(bridge):
    host, asked, local = bridge
    host({"ok": True, "hold": True, "reason": "the run budget is spent", "budget_on": True})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == "the run budget is spent"
    url, tok, body = asked[0]
    assert (url, tok) == ("http://panel.test:8099", "tok")
    assert body == {"project": "P", "task": "T", "next_lane": "last-chance", "paid": True, "readonly": False}
    assert local == []


def test_host_says_allow_the_move_goes_on(bridge):
    host, asked, _local = bridge
    host({"ok": True, "hold": False, "reason": "", "budget_on": True})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""
    assert admission.budget_hold(["P"], "T") == ""


def test_an_answer_is_kept_for_the_same_question(bridge):
    host, asked, _local = bridge
    host({"ok": True, "hold": True, "reason": "spent", "budget_on": True})
    for _ in range(3):
        assert admission.budget_hold(["P"], "T", paid=True, next_lane="last-chance") == "spent"
    assert len(asked) == 1
    admission.budget_hold(["P"], "T", paid=True, next_lane="other")
    assert len(asked) == 2


def test_an_unreachable_host_holds_a_paid_move_and_lets_a_free_one_go(bridge):
    host, asked, _local = bridge
    host(RuntimeError("down"))
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == budget.COULD_NOT_ASK
    assert lanes.paid_switch_hold("cid", "code", GATEWAY) == ""                 # a free lane is not asked about at all
    assert admission.budget_hold(["P"], "T") == ""                              # a start not known to be paid goes on


def test_a_failure_is_asked_again_once_its_window_is_over_and_not_per_move_before(bridge, monkeypatch):
    """Round 7 (4): a panel that did not answer is not asked again for `HOST_PROBE_FAIL_KEEP_S` (one bounded ask per window, not one per move); then it is."""
    host, asked, _local = bridge
    host(RuntimeError("down"))
    clock = [1000.0]
    monkeypatch.setattr(budget.time, "time", lambda: clock[0])
    assert admission.budget_hold(["P"], "T", paid=True) == budget.COULD_NOT_ASK
    clock[0] += budget.HOST_ASK_FAIL_CACHE_S + 1
    host({"ok": True, "hold": False, "reason": "", "budget_on": True})
    assert admission.budget_hold(["P"], "T2", paid=True) == budget.COULD_NOT_ASK      # the host's flag says on: held, and not asked again yet
    assert len(asked) == 1
    clock[0] += budget.HOST_PROBE_FAIL_KEEP_S
    assert admission.budget_hold(["P"], "T", paid=True) == ""
    assert len(asked) == 2


def test_a_budget_off_on_the_host_is_the_old_behaviour(bridge):
    host, asked, local = bridge
    host({"ok": True, "hold": False, "reason": "", "budget_on": False})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == ""
    assert local == []                                                           # not even the old local path: nothing to read


def test_no_panel_to_ask_holds_a_paid_move_and_keeps_todays_behaviour_for_the_rest(bridge, monkeypatch):
    _host, asked, local = bridge
    monkeypatch.setattr(config, "PANEL_BASE_URL", "")
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")                                # the host told the bridge a budget is set
    assert admission.budget_hold(["P"], "T", paid=True) == admission.NO_CHANNEL      # money that cannot be judged is not a yes
    assert asked == [] and local == []
    assert admission.budget_hold(["P"], "T", paid=False) == ""
    assert asked == [] and local == []                                       # nothing to read here either: the bridge has no budget configuration


def test_a_garbled_answer_is_not_an_answer(bridge):
    host, _asked, _local = bridge
    host({"ok": True, "hold": "maybe"})
    assert admission.budget_hold(["P"], "T", paid=True) == budget.COULD_NOT_ASK


def test_the_bridge_path_reads_no_local_budget_files(bridge, monkeypatch):
    """No rig.conf knob, no run record, no spend token, no task file: the question goes to the host and nothing else is read."""
    host, asked, local = bridge
    touched = []
    for name in ("budget_usd", "_file_text", "_private_token_of", "_spend_route", "_budget_task_text"):
        monkeypatch.setattr(budget, name, lambda *a, _n=name, **k: touched.append(_n))
    monkeypatch.setattr(budget._runstate, "read_run", lambda *a, **k: touched.append("read_run"))
    monkeypatch.setattr(admission, "task_file_state", lambda *a, **k: touched.append("task_file") or (None, "", False))
    host({"ok": True, "hold": True, "reason": "spent", "budget_on": True})
    assert lanes.paid_switch_hold("cid", "last-chance", GATEWAY) == "spent"
    assert touched == [] and local == [] and len(asked) == 1


def test_where_the_configuration_is_readable_the_answer_is_local(monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    assert budget.reads_locally()
    monkeypatch.setattr(budget, "ask_host", lambda *a, **k: pytest.fail("the host is not asked where the knob is readable"))
    monkeypatch.setattr(admission, "budget_hold_local", lambda *a, **k: "local")
    assert admission.budget_hold(["P"], "T") == "local"
