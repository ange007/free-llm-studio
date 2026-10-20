"""Auto-merge stops on a consequence (the breaker), not on a daily count.

Owner, 2026-10-18: `AUTOMERGE_DAILY_CAP` slowed good merges as much as bad ones (components/pie-js hit 3 at 01:30 and merged nothing for the rest
of the day) and did not stop the first bad merge. Every automatic merge already passes a green run, the review, the diff caps and a head check; what
is left to watch is what it did to the base. `rigcore.merge.breaker`: after an automatic merge the base is measured (`onbase.failures_on_base`, the
gate's own failing-test identities); new failures, or a revert of the merge from its card, trip the PROJECT's breaker - auto-merge there stops, every
mergeable task of it is the owner's merge card with the reason (`policy.automerge_hold`, kind `breaker`), and ONE notice names the merge. The owner
resets it, or it clears itself when the base is green on a later head. The count stays as an optional setting: 0 (the default) is no limit.
"""
import importlib
import os
import re
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import cause

NEW, OLD, BEFORE = "n" * 40, "o" * 40, "a" * 40
RED_BOOM = {"state": "red", "ids": {"suite > boom": 1}, "line": "1 failed"}
GREEN = {"state": "green", "ids": {}, "line": ""}


def _m(name):
    return importlib.import_module("rigcore." + name)


@pytest.fixture(autouse=True)
def _english(request, monkeypatch):
    """The texts under test are asserted in English whatever this host's DEFAULT_LANG is."""
    if "bridge" in request.fixturenames:
        request.getfixturevalue("bridge")
        monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")


def _wire(bridge):
    """The pass with its network stubbed, as the neighbouring auto-merge tests do; the breaker itself is the real one."""
    b = bridge.module
    calls = {"cards": [], "notes": [], "ask": [], "merge": [], "said": [], "spawned": []}
    state = {"key": "h1:ok"}
    b.row_projects = lambda r: ["p"]
    b.project_policy = lambda projects: "auto-merge"
    b.automerge_capped = lambda projects: False
    b.automerge_bump = lambda projects: None
    b.card_note = lambda cid, text, keyboard=None: calls["notes"].append(text) or True
    b.ask_merge = lambda cid, projects, branch, title: calls["ask"].append(cid)
    b.merge_ask_key = lambda cid, projects, branch: state["key"]
    b.automerge_conditions = lambda cid: (True, [("gate", True, "ok")])
    b.send_card = lambda cid, kind, text, kb, projects: calls["cards"].append((cid, kind))
    b.say_all = lambda text: calls["said"].append(text)
    b.breaker_spawn = lambda project, work: calls["spawned"].append(project)
    b.AUTOMERGE_PASS_BUDGET = 1000
    b._automerge_cursor = 0
    real_act = b.card_act

    def act(cid, action, source="panel", **kw):
        if action != "merge":
            return real_act(cid, action, source=source, **kw)
        calls["merge"].append(cid)
        row = b.recall_goal(cid) or {}
        row["merged"] = True                                 # what `git_finish_branch` and `record_merge` leave behind
        row["merge_records"] = [{"path": "auto", "project": "p", "shas": [BEFORE, "c" * 40], "at": time.time(),
                                 "task": row.get("title"), "base_before": BEFORE}]
        b.save_goal(cid, row)
        return "merged", ""
    b.card_act = act
    return calls, state


def _row(**extra):
    row = {"branch": "task/x", "projects": ["p"], "merge_ok": True, "review_verdict": "ok", "merge_asked": True, "merge_asked_key": "h1:ok"}
    row.update(extra)
    return row


def _stored(bridge, cid):
    return bridge.module.recall_goal(cid)


def _base(monkeypatch, breaker, answers, head=NEW, landed=True):
    """The base's head, whether the checkout holds the merge, and the suite's answers per head (`answers[head]`, None = not measured)."""
    asked = []

    def failures_on_base(project, base_head, store, run=True, **kw):
        asked.append((project, base_head, run))
        return answers.get(base_head)
    monkeypatch.setattr(_m("onbase"), "failures_on_base", failures_on_base)
    monkeypatch.setattr(_m("git"), "branch_head", lambda cid, project: head)
    monkeypatch.setattr(breaker, "_landed", lambda project, sha: landed)
    return asked


def _watch(breaker, folder, **kw):
    args = dict(project="p", cid="cid-x", task="the merged task", sha="c" * 40, base_before=BEFORE, vs_base=False)
    args.update(kw)
    return breaker.breaker_watch(args.pop("project"), args.pop("cid"), args.pop("task"), args.pop("sha"), args.pop("base_before"),
                                 args.pop("vs_base"), folder=folder)


# ---------------------------------------------------------------------------------------------- the base after the merge
def test_a_merge_that_leaves_the_base_green_trips_nothing(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    _base(monkeypatch, breaker, {NEW: GREEN})
    folder = str(tmp_path)
    _watch(breaker, folder)
    assert breaker.breaker_settling(["p"], folder) is True
    assert breaker.breaker_settle("p", folder) == "green"
    assert breaker.breaker_tripped(["p"], folder) is None and breaker.breaker_settling(["p"], folder) is False
    assert said == []


def test_a_merge_that_adds_a_failure_trips_the_project_and_says_one_notice(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    asked = _base(monkeypatch, breaker, {NEW: RED_BOOM})
    folder = str(tmp_path)
    _watch(breaker, folder)
    assert breaker.breaker_settle("p", folder) == "tripped"
    trip = breaker.breaker_tripped(["p"], folder)
    assert trip["kind"] == "red" and trip["task"] == "the merged task" and trip["sha"] == "c" * 40 and trip["failures"] == ["suite > boom"]
    assert (("p", NEW, True) in asked) and (("p", BEFORE, False) in asked), "the base is measured now; its state before the merge is only read, never run"
    assert len(said) == 1 and "the merged task" in said[0] and ("c" * 12) in said[0] and "suite > boom" in said[0] and "p" in said[0]
    assert breaker.breaker_settling(["p"], folder) is False, "the watch ends with the trip"
    assert breaker.breaker_trip("p", [{"cid": "x", "task": "again", "sha": "d" * 40}], "red", ["more"], folder=folder) is False
    assert len(said) == 1, "a project already tripped is not announced a second time"


def test_a_red_the_merge_did_not_add_trips_nothing(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    _base(monkeypatch, breaker, {BEFORE: {"state": "red", "ids": {"suite > boom": 1}}, NEW: {"state": "red", "ids": {"suite > boom": 1}}})
    folder = str(tmp_path)
    _watch(breaker, folder)
    assert breaker.breaker_settle("p", folder) == "green"
    assert breaker.breaker_tripped(["p"], folder) is None


def test_the_same_test_failing_more_times_or_a_second_failure_is_new(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    before = {"state": "red", "ids": {"suite > boom": 1}}
    _base(monkeypatch, breaker, {BEFORE: before, NEW: {"state": "red", "ids": {"suite > boom": 2, "suite > other": 1}}})
    folder = str(tmp_path)
    _watch(breaker, folder)
    assert breaker.breaker_settle("p", folder) == "tripped"
    assert breaker.breaker_tripped(["p"], folder)["failures"] == ["suite > boom", "suite > other"]
    assert breaker.breaker_new_failures({"known": True, "ids": {"a": 1}}, {"state": "red", "ids": {"a": 1, "b": 2}}) == ["b"]


def test_a_baseline_that_is_unknown_behind_a_red_only_where_the_base_is_red_gate_proves_nothing(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    _base(monkeypatch, breaker, {NEW: RED_BOOM})
    folder = str(tmp_path)
    _watch(breaker, folder, vs_base=True)
    assert breaker.breaker_settle("p", folder) == "unmeasured"
    assert breaker.breaker_tripped(["p"], folder) is None and breaker.breaker_settling(["p"], folder) is True


def test_a_suite_that_does_not_load_is_new_unless_it_did_not_load_before(bridge):
    breaker = _m("merge.breaker")
    after = {"state": "red", "ids": None, "broken": "src/a.ts:3 SyntaxError"}
    assert breaker.breaker_new_failures({"known": False, "ids": {}, "broken": ""}, after)[0].endswith("src/a.ts:3 SyntaxError")
    assert breaker.breaker_new_failures({"known": True, "ids": {}, "broken": "src/a.ts:3 SyntaxError"}, after) == []


def test_a_base_that_cannot_be_measured_trips_nothing_and_the_watch_is_dropped_in_time(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    _base(monkeypatch, breaker, {NEW: {"state": "unmeasured", "ids": None}})
    folder = str(tmp_path)
    entry = _watch(breaker, folder)
    assert breaker.breaker_settle("p", folder) == "unmeasured" and breaker.breaker_settling(["p"], folder) is True
    assert breaker.breaker_settle("p", folder, now=entry["at"] + breaker.BREAKER_SETTLE_MAX_S + 1) == "dropped"
    assert breaker.breaker_settling(["p"], folder) is False and breaker.breaker_tripped(["p"], folder) is None
    _base(monkeypatch, breaker, {NEW: RED_BOOM}, landed=False)
    _watch(breaker, folder)
    assert breaker.breaker_settle("p", folder) == "unmeasured", "a checkout that does not hold the merge says nothing about it"


def test_the_ledger_line_keeps_the_head_the_merge_was_made_on(bridge):
    truth = _m("common.mergetruth")
    assert truth.merge_row("cid", "p", "auto", ["c" * 40], {}, base_before=BEFORE)["base_before"] == BEFORE
    assert "base_before" not in truth.merge_row("cid", "p", "auto", ["c" * 40], {}) and "base_before" not in truth.merge_row("cid", "p", "auto", [], {}, base_before="not a sha")


# ---------------------------------------------------------------------------------------------- the pass
def test_a_tripped_breaker_hands_every_mergeable_task_of_the_project_to_the_owner_once_with_one_notice(bridge, monkeypatch):
    b = bridge.module
    calls, _state = _wire(bridge)
    breaker = _m("merge.breaker")
    b.save_goal("cid-x", _row(automerge_key="h1:ok", automerge_at=1.0, title="the merged task"))
    b.save_goal("cid-y", _row(automerge_key="h1:ok", automerge_at=9e12, merge_asked_key="old:ok", title="scheduled for later"))
    b.save_goal("cid-z", _row(merge_asked_key="old:ok", title="not scheduled yet"))
    b.auto_merge_pass()
    assert calls["merge"] == ["cid-x"] and calls["spawned"] == ["p"], "the merge landed and its base is being measured"
    assert breaker.breaker_settling(["p"]) is True
    monkeypatch.setattr(_m("onbase"), "failures_on_base", lambda project, head, store, run=True, **kw: RED_BOOM if run else None)
    monkeypatch.setattr(_m("git"), "branch_head", lambda cid, project: NEW)
    monkeypatch.setattr(breaker, "_landed", lambda project, sha: True)
    assert breaker.breaker_settle("p") == "tripped"
    notes_before = len(calls["notes"])
    for _ in range(3):
        b.auto_merge_pass()
    for cid in ("cid-y", "cid-z"):
        row = _stored(bridge, cid)
        assert row["automerge_blocked"]["kind"] == "breaker" and "the merged task" in row["automerge_blocked"]["why"], cid
        assert "suite > boom" in row["automerge_blocked"]["why"] and not row.get("automerge_at") and not row.get("automerge_key"), cid
        assert cause.gate_of(row) == cause.MERGE_REFUSED_OTHER, "the owner's inbox shows the merge card with the reason"
    assert sorted(calls["ask"]) == ["cid-y", "cid-z"], "the plain merge question, once per task"
    assert len(calls["said"]) == 1, "ONE notice for the breaker, none per task"
    assert len(calls["notes"]) == notes_before, "no per-task note either"
    assert calls["merge"] == ["cid-x"], "nothing else was merged"


def test_the_owner_resets_the_breaker_and_auto_merge_takes_the_tasks_up_again(bridge, monkeypatch):
    b = bridge.module
    calls, _state = _wire(bridge)
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    b.save_goal("cid-y", _row(merge_asked_key="old:ok", title="waiting"))
    breaker.breaker_trip("p", [{"cid": "cid-x", "task": "bad one", "sha": "c" * 40}], "red", ["suite > boom"], head=NEW)
    b.auto_merge_pass()
    assert _stored(bridge, "cid-y")["automerge_blocked"]["kind"] == "breaker" and calls["cards"] == []
    assert breaker.breaker_reset(None, "p", who="owner")["task"] == "bad one" and breaker.breaker_reset(None, "p") is None
    b.auto_merge_pass()
    row = _stored(bridge, "cid-y")
    assert "automerge_blocked" not in row and row["automerge_key"] == "h1:ok" and row["automerge_at"]
    assert calls["cards"] == [("cid-y", "automerge")]


def test_a_task_of_another_project_is_not_held_by_a_tripped_breaker(bridge, monkeypatch):
    b = bridge.module
    calls, _state = _wire(bridge)
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    b.row_projects = lambda r: r.get("projects")
    b.save_goal("cid-q", _row(projects=["q"], merge_asked_key="old:ok"))
    breaker.breaker_trip("p", [{"cid": "x", "task": "bad", "sha": "c" * 40}], "red", ["f"], head=NEW)
    b.auto_merge_pass()
    assert "automerge_blocked" not in _stored(bridge, "cid-q") and calls["cards"] == [("cid-q", "automerge")]


def test_a_due_task_waits_while_an_earlier_merge_into_its_project_is_not_measured_yet(bridge):
    b = bridge.module
    calls, _state = _wire(bridge)
    breaker = _m("merge.breaker")
    b.save_goal("cid-y", _row(automerge_key="h1:ok", automerge_at=1.0))
    _watch(breaker, None)
    for _ in range(2):
        b.auto_merge_pass()
    assert calls["merge"] == [] and _stored(bridge, "cid-y")["automerge_at"] == 1.0 and "automerge_blocked" not in _stored(bridge, "cid-y")
    breaker.breaker_forget("p")
    b.auto_merge_pass()
    assert calls["merge"] == ["cid-y"], "the verdict is in: the next merge goes through"


def test_the_owner_reverting_an_automatic_merge_trips_the_breaker_a_manual_merge_does_not(bridge, monkeypatch):
    breaker = _m("merge.breaker")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    monkeypatch.setattr(_m("git"), "branch_head", lambda cid, project: NEW)
    row = {"merged": True, "merged_commits": {"p": "c" * 12}, "title": "auto one"}
    assert breaker.breaker_after_revert("cid-m", row, ["p"]) == [], "a merge the owner pressed is the owner's own verdict"
    assert breaker.breaker_tripped(["p"]) is None
    row["automerge_did"] = True
    assert breaker.breaker_after_revert("cid-m", row, ["p"]) == ["p"]
    trip = breaker.breaker_tripped(["p"])
    assert trip["kind"] == "reverted" and trip["task"] == "auto one" and trip["head"] == NEW
    assert len(said) == 1 and "auto one" in said[0] and "reverted" in said[0]


def test_the_revert_button_on_an_automatic_merge_reaches_the_breaker(bridge, monkeypatch):
    b = bridge.module
    breaker = _m("merge.breaker")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    b.save_goal("cid-m", _row(merged=True, automerge_did=True, merged_commit="c" * 12, merged_commits={"p": "c" * 12}, title="auto one"))
    b.row_projects = lambda r: ["p"]
    b.base_branch_cmd = lambda root: ""
    b.branch_head = lambda cid, project: NEW
    b.oh_post = lambda path, body: {"stdout": "REVERTRC:0"}
    b.card_record_outcome = lambda *a, **k: None
    b.card_note = lambda *a, **k: True
    b.merge_target = lambda projects: "main"
    state, _text = b.card_act("cid-m", "revert", source="test")
    assert state != "refused" and _stored(bridge, "cid-m").get("reverted") is True
    assert breaker.breaker_tripped(["p"])["kind"] == "reverted" and len(said) == 1


def test_the_breaker_clears_itself_when_the_base_is_green_on_a_later_head(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    folder = str(tmp_path)
    breaker.breaker_trip("p", [{"cid": "x", "task": "bad", "sha": "c" * 40}], "red", ["f"], head=NEW, folder=folder)
    _base(monkeypatch, breaker, {NEW: RED_BOOM}, head=NEW)
    assert breaker.breaker_recheck("p", folder) == "same", "no later head: nothing to measure"
    _base(monkeypatch, breaker, {OLD: RED_BOOM}, head=OLD)
    assert breaker.breaker_recheck("p", folder) == "red" and breaker.breaker_tripped(["p"], folder) is not None
    _base(monkeypatch, breaker, {OLD: GREEN}, head=OLD)
    assert breaker.breaker_recheck("p", folder) == "green" and breaker.breaker_tripped(["p"], folder) is None
    assert breaker.breaker_recheck("p", folder) == "idle"


def test_the_pass_resumes_a_lost_measurement_and_looks_at_a_tripped_base_again(bridge, tmp_path, monkeypatch):
    breaker = _m("merge.breaker")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    started = []
    monkeypatch.setattr(breaker, "breaker_spawn", lambda project, work: started.append((project, work.__name__)) or object())
    folder = str(tmp_path)
    entry = _watch(breaker, folder, project="w")
    assert breaker.breaker_resume(folder, now=entry["at"] + 5) == 0, "a measurement just started is left alone"
    assert breaker.breaker_resume(folder, now=entry["at"] + breaker.BREAKER_SETTLE_RETRY_S + 1) == 1
    breaker.breaker_trip("t", [{"cid": "x", "task": "bad", "sha": "c" * 40}], "red", ["f"], head=NEW, folder=folder, now=1000.0)
    breaker.breaker_forget("w", folder)
    started.clear()
    assert breaker.breaker_resume(folder, now=1000.0 + 5) == 0 and started == [], "a base looked at a minute ago is left alone"
    assert breaker.breaker_resume(folder, now=1000.0 + breaker.BREAKER_SETTLE_RETRY_S + 1) == 1 and started == [("t", "breaker_recheck")]


# ---------------------------------------------------------------------------------------------- the count is optional
def test_a_daily_cap_of_zero_is_no_limit_and_a_positive_cap_still_counts(bridge, monkeypatch):
    policy, config = _m("merge.policy"), _m("common.config")
    for _ in range(12):
        policy.automerge_bump(["p"])
    monkeypatch.setattr(config, "AUTOMERGE_DAILY_CAP", 0)
    assert policy.automerge_daily_count("p") == 12, "the count is still kept, for display"
    assert policy.automerge_capped(["p"]) is False, "0 is no count limit"
    monkeypatch.setattr(config, "AUTOMERGE_DAILY_CAP", 12)
    assert policy.automerge_capped(["p"]) is True and policy.automerge_capped(["other"]) is False
    monkeypatch.setattr(config, "AUTOMERGE_DAILY_CAP", 13)
    assert policy.automerge_capped(["p"]) is False
    monkeypatch.setattr(config, "AUTOMERGE_DAILY_CAP", 3)
    assert policy.automerge_capped(["p"]) is True, "cap N still works when an owner sets one"


def test_the_default_of_the_daily_cap_is_no_limit():
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "common", "config.py"), encoding="utf-8") as handle:
        assert re.search(r'^AUTOMERGE_DAILY_CAP = int\(_setting\("AUTOMERGE_DAILY_CAP", "0"\)\)$', handle.read(), re.M)


# ---------------------------------------------------------------------------------------------- the owner's door
def test_the_panels_project_action_resets_the_breaker(review_server, monkeypatch):
    breaker = _m("merge.breaker")
    snap = review_server.SNAP_DIR
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    breaker.breaker_trip("p", [{"cid": "x", "task": "bad", "sha": "c" * 40}], "red", ["f"], head=NEW, folder=snap)
    body, status = review_server.project_hold_action({"action": "automerge_reset", "project": "p", "who": "owner"})
    assert status == 200 and body["ok"] is True and body["reset"]["task"] == "bad"
    assert breaker.breaker_tripped(["p"], snap) is None
    body, status = review_server.project_hold_action({"action": "automerge_reset", "project": "p"})
    assert (status, body) == (200, {"ok": True, "reset": None}), "nothing to reset is not an error"
    assert review_server.project_hold_action({"action": "automerge_reset", "project": ""})[1] == 400
    assert review_server.project_hold_action({"action": "nope", "project": "p"})[1] == 400
    working = _m("panel.working")
    assert working.ACTION_INVENTORY["/api/dash/project"]["automerge_reset"] == working.KIND_BRAKE
