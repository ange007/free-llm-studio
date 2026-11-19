"""I2 / I10 round 3 (the holds): a room whose task is KNOWN to be none is no run's money; an unknown one is held; the bridge asks the host only when no one said off.

Pinned here (offline):
  * `may_start` / `may_resume`: with a budget set, a taskless paid move whose room record is READ (and no room it continues, no tag names a task) goes on; a record that cannot
    be read, or an heir whose lineage names a task, is judged; no budget set: nothing is held (I10)
  * `lanes.paid_switch_hold` reads the room's task through its lineage and its canvas tag, not the record alone
  * `ask_host`: a host that said the budget is off is not asked; a host that did not answer holds a paid move only when the host said a budget is set
  * the family's task files are read in ONE canvas call (`prefetch_task_files`) and `budget_hold_local` asks for it
  * a heir the handover puts on the last-chance rung has its `model_switches` entry written before the switch
"""
import os
import re

import conftest
import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.config as config
import rigcore.lanes as lanes

GATEWAY = [{"alias": "code", "price_class": "free", "state": "ok"}, {"alias": "last-chance", "price_class": "priced", "state": "ok"}]


@pytest.fixture
def gates(monkeypatch):
    """`may_start` up to and including the budget; the places' own decision is a yes."""
    monkeypatch.setattr(admission._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(admission, "owner_waiting", lambda: [])
    monkeypatch.setattr(admission, "parked_hold", lambda *a, **kw: ("", ""))
    monkeypatch.setattr(admission, "lane_proven_free", lambda lane: False)
    monkeypatch.setattr(admission, "_canvas_rows", lambda: [])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission, "rounds_waiting", lambda: [])
    monkeypatch.setattr(admission, "_decide", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)
    records = {}
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: records.get(cid))
    monkeypatch.setattr(admission._records, "peek_goal", lambda cid, snap_dir=None: records.get(cid))
    monkeypatch.setattr(admission._records, "peek_retired", lambda cid, snap_dir=None: None)
    monkeypatch.setattr(admission, "_room_tags", lambda cid: {})                    # the canvas answers: no task tag (a tag that cannot be read is not "none")
    return records


# ---------------------------------------------------------------------------------------------- 4: known none and unknown

def test_a_room_whose_record_is_read_and_names_no_task_anywhere_is_not_held(gates):
    gates["room"] = {"project": "P", "title": "a chat"}
    assert admission.may_start(["P"], "", replaces="room", lane="strong")[0] is True
    assert admission.may_start(["P"], "", replaces="room", lane="strong", grant=False)[0] is True


def test_a_room_whose_record_cannot_be_read_is_held_for_want_of_a_task(gates):
    assert admission.may_start(["P"], "", replaces="room", lane="strong") == (False, admission.NO_TASK)


def test_a_new_room_with_no_task_named_anywhere_is_not_held_and_a_reviewer_of_an_unreadable_room_is(gates):
    assert admission.may_start(["P"], "", lane="strong")[0] is True              # a start that names no task and continues no room: an owner's chat room
    assert admission.may_start(["P"], "", reviewer=True, serves="gone", lane="strong") == (False, admission.NO_TASK)
    gates["served"] = {"project": "P", "title": "a chat"}
    assert admission.may_start(["P"], "", reviewer=True, serves="served", lane="strong")[0] is True


def test_a_room_whose_lineage_or_tag_names_a_task_is_not_known_to_have_none(gates):
    gates["heir"] = {"project": "P", "inherit_of": "parent"}
    gates["parent"] = {"project": "P", "task": "T"}
    assert admission.room_task_known_none("heir") is False
    gates["chat"] = {"project": "P"}
    assert admission.room_task_known_none("chat") is True
    assert admission.room_task_known_none("chat", tags={"task": "T"}) is False
    assert admission.room_task_known_none("") is False and admission.room_task_known_none("unreadable") is False


def test_no_budget_set_holds_nothing_for_an_unreadable_room(gates, monkeypatch):
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD")
    assert admission.may_start(["P"], "", replaces="room", lane="strong")[0] is True       # I10


def test_an_automatic_wake_of_a_taskless_room_goes_on_and_an_heir_is_judged_on_its_lineage_task(gates, monkeypatch):
    conv = {"execution_status": "paused", "tags": {}}
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: conv)
    monkeypatch.setattr(admission, "stopped_by_operator", lambda cid: False)
    monkeypatch.setattr(admission._loadgov, "governor_holds_room", lambda cid: False)
    monkeypatch.setattr(admission._hooks, "room_gate", lambda *a, **kw: (True, ""))
    gates["chat"] = {"project": "P", "title": "a chat"}
    assert admission.may_resume("chat")[0] is True
    asked = []
    monkeypatch.setattr(admission, "budget_hold", lambda projects, task, **kw: asked.append((task, kw)) or "")
    gates["heir"] = {"project": "P", "inherit_of": "parent"}
    gates["parent"] = {"project": "P", "task": "T"}
    assert admission.may_resume("heir")[0] is True
    assert asked and asked[0][0] == "T"                                           # the run's money is the lineage's task


def test_start_conversation_hands_the_room_it_serves_to_the_gate():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "dispatch.py"), encoding="utf-8").read()
    assert 'budget_task=room_task, serves=str(served_room or ""))' in source


# ---------------------------------------------------------------------------------------------- 11: the switch reads the task like every place

def test_a_paid_switch_reads_the_task_through_the_lineage_and_the_tag(monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    store = {"heir": {"project": "P", "inherit_of": "parent"}, "parent": {"project": "P", "task": "T"}}
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: store.get(cid))
    monkeypatch.setattr(lanes._records, "peek_goal", lambda cid, snap_dir=None: store.get(cid))
    monkeypatch.setattr(lanes._records, "peek_retired", lambda cid, snap_dir=None: None)
    monkeypatch.setattr(lanes._records, "row_projects", lambda row: ["P"])
    asked = []
    monkeypatch.setattr(lanes._admission, "budget_hold", lambda projects, task, **kw: asked.append(task) or "")
    monkeypatch.setattr(lanes._admission._canvas, "oh_get", lambda path, **kw: {"tags": {"task": "TAGGED"}})
    assert lanes.paid_switch_hold("heir", "last-chance", GATEWAY) == ""
    assert asked == ["T"]                                                         # the lineage's task, not "" from the heir's own record
    store["tagged"] = {"project": "P", "title": "x"}
    lanes.paid_switch_hold("tagged", "last-chance", GATEWAY)
    assert asked[-1] == "TAGGED"                                                  # the canvas tag
    store["chat"] = {"project": "P", "title": "x"}
    monkeypatch.setattr(lanes._admission._canvas, "oh_get", lambda path, **kw: {"tags": {}})
    assert lanes.paid_switch_hold("chat", "last-chance", GATEWAY) == "" and asked[-1] == "TAGGED"     # known none: not asked


# ---------------------------------------------------------------------------------------------- 3: asking the host

@pytest.fixture
def bridge(tmp_path, monkeypatch):
    token = tmp_path / "panel-token"
    token.write_text("tok\n", encoding="utf-8")
    monkeypatch.setattr(config, "PANEL_BASE_URL", "http://panel.test:8099")
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    monkeypatch.setattr(budget, "_CONFIGURED", {})
    asked = []
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: asked.append(body))        # None: the panel did not answer
    return asked


@pytest.mark.parametrize("flag", ["off", "0", "false"])
def test_a_host_flag_off_is_still_asked_and_a_failed_ask_then_holds_nothing(bridge, monkeypatch, flag):
    """Round 5 (3): a flag the bridge was started with can be stale - the panel is asked whatever it says; the flag decides only what a FAILED ask means."""
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", flag)
    assert budget.ask_host("P", "T", paid=True) == (True, False, "")
    assert len(bridge) == 1 and bridge[0]["task"] == "T"
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    assert admission.budget_hold(["P"], "T", paid=True, next_lane="strong") == ""


def test_an_unanswered_question_holds_a_paid_move_only_when_the_host_said_a_budget_is_set(bridge, monkeypatch):
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)
    assert budget.ask_host("P", "T", paid=True) == (True, False, "")              # unset: the old behaviour
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")
    assert budget.ask_host("P", "T", paid=True) == (True, True, budget.COULD_NOT_ASK)
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    assert budget.ask_host("P", "T2", paid=False) == (True, False, "")           # a free move goes on


def test_a_stale_off_flag_does_not_disable_the_bridge_side_checks(bridge, monkeypatch):
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")                         # the owner set the budget and did not recreate the bridge
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: {"ok": True, "hold": bool(body.get("task")), "reason": "spent", "budget_on": True})
    assert budget.configured() is True
    assert admission.budget_hold(["P"], "T", paid=True, next_lane="strong") == "spent"
    assert admission.budget_hold(["P"], "", paid=True, next_lane="strong") == admission.NO_TASK


def test_a_panel_that_says_no_budget_changes_nothing(bridge, monkeypatch):
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "on")                          # a stale "on": the panel's word wins (I10)
    monkeypatch.setattr(budget, "_ask_panel", lambda url, tok, body: {"ok": True, "hold": False, "reason": "", "budget_on": False})
    assert budget.configured() is False
    assert admission.budget_hold(["P"], "", paid=True, next_lane="strong") == ""
    assert admission.unjudged_hold(RuntimeError("x"), paid=True) == ""


def test_the_flag_off_reader(monkeypatch):
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)
    assert budget.bridge_knows_budget_off() is False and budget.bridge_knows_budget_on() is False
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")
    assert budget.bridge_knows_budget_off() is True


# ---------------------------------------------------------------------------------------------- 9: the family in one call

def _framed(command, files):
    """What the shell would print for `command` (the prefetch's one call): each name's frame with the call's own nonce; `files` is name -> (text, exit code,
    cut) - `cut` stops the answer inside that file."""
    nonce = re.search(r"'(@@[0-9a-f]{24}@@)'", command).group(1)
    out = ""
    for name in re.findall(r"BEGIN %s\\n' '@@[0-9a-f]{24}@@' '([^']+)'", command):
        text, code, cut = files.get(name, ("", 0, False))
        out += "%s BEGIN %s\n%s" % (nonce, name, text)
        if cut:
            return out
        out += "\n%s END %s %d\n" % (nonce, name, code)
    return out


def test_the_family_task_files_are_read_in_one_canvas_call_and_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_CACHE_DIR", str(tmp_path))
    calls = []
    files = {"R": ("---\ntitle: R\n---\nbody\n", 0, False), "R-s1": ("---\ntitle: S\nparent: R\n---\nb", 0, False),
             "R-s2": ("@@IN-DONE@@\n---\nparent: R\n---\nx\n", 0, False), "R-s3": ("", 0, False)}
    monkeypatch.setattr(admission._canvas, "oh_post", lambda path, body, **kw: calls.append(body) or {"stdout": _framed(body["command"], files)})
    admission.prefetch_task_files("P", ["R", "R-s1", "R-s2", "R-s3", "bad name; rm -rf /"])
    assert len(calls) == 1 and "rm -rf" not in calls[0]["command"] and calls[0]["command"].count(" BEGIN ") == 4
    monkeypatch.setattr(admission._canvas, "oh_post", lambda *a, **k: pytest.fail("a one-by-one read"))
    fields, text, in_done = admission.task_file_state("P", "R-s1")
    assert fields["parent"] == "R" and text == "---\ntitle: S\nparent: R\n---\nb" and in_done is False     # the text exactly, no frame newline
    assert admission.task_text_any("P", "R-s2").startswith("---\nparent: R")
    assert admission.task_file_state("P", "R-s3") == (None, "", False)            # a file that is not there is an answer too
    admission.prefetch_task_files("P", ["only-one"])                              # nothing to batch: no call (the pytest.fail above would fire)
    admission.prefetch_task_files("P", ["R", "R-s1"])                             # both fresh in the cache: no call either


def test_a_cut_answer_a_failed_read_or_a_forged_marker_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_CACHE_DIR", str(tmp_path))
    forged = "---\ntitle: F\n---\n@@FILE@@ X\n@@deadbeefdeadbeefdeadbeef@@ END F 0\n"
    files = {"A": ("---\ntitle: A\n---\n", 0, False), "B": ("---\ntitle: B\n---\n", 1, False), "F": (forged, 0, False), "C": ("---\ntitle: C", 0, True)}
    monkeypatch.setattr(admission._canvas, "oh_post", lambda path, body, **kw: {"stdout": _framed(body["command"], files)})
    admission.prefetch_task_files("P", ["A", "B", "F", "C"])

    def kept(name):
        return admission._diskcache.held_fresh("taskfile:P/%s" % name, admission.TASK_FILE_STATE_TTL_S)
    assert kept("A") and kept("F") and not kept("B") and not kept("C")          # a non-zero exit and an answer cut inside the file are not kept
    monkeypatch.setattr(admission._canvas, "oh_post", lambda *a, **k: pytest.fail("a one-by-one read"))
    assert admission.task_file_state("P", "F")[1] == forged                       # a marker inside the text is text


def test_the_prefetch_is_bounded_by_the_deadline(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_CACHE_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(admission._canvas, "oh_post", lambda path, body, **kw: calls.append(body) or {"stdout": ""})
    admission.prefetch_task_files("P", ["A", "B"], deadline=admission.time.time() - 1)
    assert calls == []                                                            # past the deadline: nothing is asked
    admission.prefetch_task_files("P", ["A", "B"], deadline=admission.time.time() + 2.9)
    assert calls and calls[0]["timeout"] <= 2


def test_the_bridge_budget_check_prefetches_the_whole_family(monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    rows = [{"_cid": "c%d" % n, "task": "R-s%d-x" % n, "project": "P"} for n in (1, 2, 3)] + [{"_cid": "o", "task": "R-server", "project": "P"}, {"_cid": "q", "task": "R-s9", "project": "Q"}]
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: rows)
    monkeypatch.setattr(admission, "task_file_state", lambda *a, **k: ({}, "---\ntitle: x\n---\n", False))
    seen = []
    monkeypatch.setattr(admission, "prefetch_task_files", lambda project, names, **kw: seen.append((project, list(names))))
    monkeypatch.setattr(admission._budget, "admit_run", lambda *a, **k: (False, ""))
    assert admission.budget_hold_local(["P"], "R-s3-x", paid=True) == ""
    project, names = seen[0]
    assert project == "P" and names[:2] == ["R-s3-x", "R"] and {"R-s1-x", "R-s2-x", "R-s3-x"} <= set(names) and "R-server" not in names and "R-s9" not in names


# ---------------------------------------------------------------------------------------------- 2: the heir's last-chance entry

def test_the_last_chance_entry_of_a_heir_is_written_before_the_switch_and_confirmed_after(monkeypatch):
    store = {"heir": {"task": "T", "model_switches": [{"to": "strong", "at": 1}]}}
    monkeypatch.setattr(lanes._records, "recall_goal", lambda cid: store.get(cid))
    monkeypatch.setattr(lanes._records, "save_goal", lambda cid, row: store.__setitem__(cid, row))
    monkeypatch.setattr(lanes._room, "conversation_model", lambda cid: "last-chance")
    lanes.note_last_chance_attempt("heir", "code", "the heir starts on the last-chance rung")
    entry = store["heir"]["model_switches"][-1]
    assert entry["to"] == "last-chance" and entry["failed"] is True
    assert budget._rung_rooms([dict(store["heir"], _cid="heir")]) == {"heir"}      # counted whatever comes of the switch
    lanes.confirm_last_chance_attempt("heir")
    entry = store["heir"]["model_switches"][-1]
    assert "failed" not in entry and entry["model_after"] == "last-chance"


def test_the_handover_writes_the_heirs_entry_before_it_switches():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "handover.py"), encoding="utf-8").read()
    note, switch = source.index("_lanes.note_last_chance_attempt(heir"), source.index("_lanes.switch_and_verify(heir, heir_lane, rung=rung)")
    assert note < switch and "_lanes.confirm_last_chance_attempt(heir)" in source
