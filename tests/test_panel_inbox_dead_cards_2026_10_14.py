"""The "needs you" list shows only cards the owner can act on, and an action is off exactly when its endpoint would refuse (2026-10-14).

Measured on CT 109: a question card on a finished room whose tree was gone and whose task another room had merged (the owner's answer
went nowhere, silently); a decision card that offered `dispatch` for a task whose acceptance is an owner decision (the owner pressed it and
a room started); gave-up cards that offered `continue` for rooms whose tree was gone. `rigcore.panel.inbox` now asks three gates the host
hands over (`task_closed`, `room_run`, `dispatch_hold`), the dispatcher's "asks for a decision" rule lives in `rigcore.common.taskfile`
(`person_hold`) for both, and the answer a panel gives to a room that cannot run is an explicit refusal with the reason. Tier 1.
"""
import os

import conftest  # noqa: F401
from rigcore.common import taskfile as tf
from rigcore.panel import inbox as ib

from test_panel_inbox import CID_A, CID_B, NOW, _bridge, _leave, _result, ask_of, row, tasks_of

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "devtools-stacks", "host-scripts")
FINISHED = {"room_id": CID_A, "status": "finished"}
GONE = ("no_tree", "its tree /x/.worktrees/aaaaaaaa/demo is gone - nothing here can run")


def acts(card):
    return {a["key"]: a for a in card["actions"]}


def gates(**given):
    return dict({"task_closed": lambda project, task: "", "room_run": lambda cid: ("", ""), "dispatch_hold": lambda project, task: ""}, **given)


# ------------------------------------------------------------------ (a) a card whose task is done is not shown

def test_a_question_on_a_task_that_is_done_is_not_a_card_and_is_listed_as_closed():
    seen = []

    def closed(project, task):
        seen.append((project, task))
        return "the task file is under docs/TASKS/done/ on the base branch"
    rooms = [{"cid": CID_A, "project": "kontrl", "task": "kontrl-e2e-61-s0", "status": "finished"}]
    out = ib.inbox_answer({}, {CID_A: ask_of()}, rooms, now=NOW, gates=gates(task_closed=closed))
    assert out["cards"] == [] and out["count"] == 0 and out["groups"]["ask"] == 0
    assert out["closed"] == [{"room": CID_A, "project": "kontrl", "task": "kontrl-e2e-61-s0", "kind": "ask",
                              "why": "the task file is under docs/TASKS/done/ on the base branch"}]
    assert seen == [("kontrl", "kontrl-e2e-61-s0")]


def test_a_question_on_a_task_that_is_still_open_stays_a_card():
    rooms = [{"cid": CID_A, "project": "kontrl", "task": "kontrl-e2e-61-s0", "status": "running"}]
    out = ib.inbox_answer({}, {CID_A: ask_of()}, rooms, now=NOW, gates=gates())
    assert [c["kind"] for c in out["cards"]] == ["ask"] and out["closed"] == []


# ------------------------------------------------------------------ (b) actions follow what will work

def test_an_ask_on_a_room_whose_tree_is_gone_offers_only_close_and_a_new_room():
    rooms = [{"cid": CID_A, "project": "demo", "task": "demo-asking", "status": "finished"}]
    out = ib.inbox_answer(tasks_of(row("demo-asking", room=FINISHED)), {CID_A: ask_of()}, rooms, now=NOW, gates=gates(room_run=lambda cid: GONE))
    card = next(c for c in out["cards"] if c["kind"] == "ask")
    assert card["ask"]["can_answer"] is False and card["ask"]["off"] == "no_tree" and "is gone" in card["ask"]["why"]
    assert list(acts(card)) == ["close", "newroom"], "no answer button, no text box"
    assert acts(card)["close"]["on"] and acts(card)["newroom"]["on"]


def test_the_new_room_on_a_dead_ask_is_off_with_the_dispatchers_reason_when_the_task_is_held():
    rooms = [{"cid": CID_A, "project": "demo", "task": "demo-asking", "status": "finished"}]
    held = "its acceptance asks for a decision, not a change - that is the owner's call, not a room's"
    out = ib.inbox_answer(tasks_of(row("demo-asking", room=FINISHED)), {CID_A: ask_of()}, rooms, now=NOW,
                          gates=gates(room_run=lambda cid: GONE, dispatch_hold=lambda project, task: held))
    new = acts(next(c for c in out["cards"] if c["kind"] == "ask"))["newroom"]
    assert (new["on"], new["off"], new["why"]) == (False, "held", held)


def test_an_ask_on_a_working_room_is_answered_without_asking_the_tree():
    asked = []
    rooms = [{"cid": CID_A, "project": "demo", "task": "demo-asking", "status": "running"}]
    out = ib.inbox_answer(tasks_of(row("demo-asking", room={"room_id": CID_A, "status": "running"})), {CID_A: ask_of()}, rooms, now=NOW,
                          gates=gates(room_run=lambda cid: asked.append(cid) or GONE))
    card = next(c for c in out["cards"] if c["kind"] == "ask")
    assert card["ask"]["can_answer"] is True and asked == [] and acts(card)["text"]["on"]


def test_a_decision_card_never_offers_dispatch():
    out = ib.inbox_answer(tasks_of(row("demo-decision", kind="decision")), now=NOW, gates=gates())
    card = next(c for c in out["cards"] if c["kind"] == "decision")
    assert list(acts(card)) == ["note", "close"]
    assert not [k for k, _s, _n in ib.ACTIONS["decision"] if k == "dispatch"]


def test_continue_on_a_gave_up_card_is_not_offered_when_the_room_may_not_run_and_on_when_it_may():
    task = row("demo-gaveup", room={"room_id": CID_A, "status": "finished"}, owner_hold={"kind": "empty", "reason": "empty"})
    rooms = [{"cid": CID_A, "project": "demo", "task": "demo-gaveup", "status": "finished"}]
    dead = ib.inbox_answer(tasks_of(task), None, rooms, now=NOW, gates=gates(room_run=lambda cid: GONE))
    card = next(c for c in dead["cards"] if c["kind"] == "gaveup")
    assert "continue" not in acts(card), "its tree is gone: nothing can ever continue there (2026-10-25: d793857c, 6d1c6ec6)"
    assert list(acts(card)) == ["scratch", "clear", "split", "open", "close"] and all(a["on"] for a in card["actions"])
    live = ib.inbox_answer(tasks_of(task), None, rooms, now=NOW, gates=gates())
    assert acts(next(c for c in live["cards"] if c["kind"] == "gaveup"))["continue"]["on"] is True


def test_the_one_rule_for_a_task_that_asks_for_a_person_is_shared_by_the_panel_and_the_dispatcher():
    fields = {"acceptance": "two deliberate reboots of the host that only the owner can schedule - owner must decide the dates"}
    assert "asks for a decision" in tf.person_hold(fields, "# t\n")
    assert tf.person_hold({"acceptance": "the check passes"}, "# fix the thing\n") == ""
    assert "asks for a decision" in tf.person_hold({"acceptance": "ok"}, "# the owner's decision on layers\n"), "the title counts too"
    source = conftest.read_source(os.path.join(SCRIPTS, "rig-autodispatch"))
    assert "_taskfile.person_hold(fields, text)" in source and "WANTS_A_PERSON" not in source, "the dispatcher keeps no copy of the rule"


def test_the_bridges_hold_on_a_task_includes_the_decision_it_asks_of_a_person():
    import rigcore.admission as admission
    fields = {"acceptance": "a decision recorded here, with the consequences"}
    why = admission.task_hold_why("demo", "demo-t", fields, False, {}, {}, [], "---\nacceptance: x\n---\n# t\n")
    assert "asks for a decision" in why
    assert admission.task_hold_why("demo", "demo-t", {"acceptance": "the check passes"}, False, {}, {}, [], "# t\n") == ""


# ------------------------------------------------------------------ (c) an answer that cannot be taken says why

def test_an_answer_to_a_room_that_cannot_run_is_refused_with_the_reason_and_sends_nothing(tmp_path, monkeypatch):
    module, key, sent, edits = _bridge(tmp_path)
    monkeypatch.setattr(module._rigcore_tree, "room_may_run", lambda cid, *a, **k: (False, "its tree /x is gone - nothing here can run"))
    _leave(module, "ask", {"choice": [0]})
    module.take_reviews()
    assert sent == [] and edits == []
    assert _result(module)["state"] == "refused" and "is gone" in _result(module)["text"]
    assert "ask_open" in module.STATE["bindings"][key], "the question stays open: nothing was answered"


def test_the_panels_answer_endpoint_asks_the_room_gate_before_it_leaves_a_file():
    source = conftest.read_source(os.path.join(SCRIPTS, "review-server"))
    routes = conftest.read_source(os.path.join(SCRIPTS, "..", "rig-core", "rigcore", "panel", "routes_review.py"))     # the route moved out of do_POST (2026-11-21)
    start = routes.index('@routes.post_route("/api/ask")')
    block = routes[start:routes.index("@routes.post_route", start + 10)]
    assert "ask_room_refusal(request[\"cid\"], caller)" in block
    assert block.index("ask_room_refusal") < block.index("_mailbox.post"), "refused before anything is posted"
    assert "return ctx._json(dict(refusal, ok=False), 409)" in block
    guard = source[source.index("def task_dispatch_hold_detail("):][:1500]          # the one reading (kind and sentence); `task_dispatch_hold` is its sentence
    assert "_admission.task_hold_detail" in guard and "return task_dispatch_hold_detail(project, task)[1]" in source
    assert "if not from_scratch:" in source[source.index("def _preflight("):][:3500]   # dispatch_task is cut into phases: the hold check is in the first


# ------------------------------------------------------------------ (d) the words

def test_the_new_reasons_have_a_word_in_both_languages_and_no_cyrillic_outside_the_uk_dictionary():
    panel = open(os.path.join(HERE, "..", "devtools-stacks", "review-panel", "panel.js"), encoding="utf-8").read()
    cards = open(os.path.join(HERE, "..", "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8").read()
    for code in ("off_no_tree", "off_room_over", "off_held"):
        assert panel.count(code + ":") == 2, code
    for key in ("i_askDead", "a_newroom"):
        assert cards.count(key + ":") == 2, key
    assert "action.why" in panel and "newroom:" in cards
    for name in ("rigcore/panel/inbox.py", "rigcore/common/taskfile.py"):
        text = open(os.path.join(HERE, "..", "devtools-stacks", "rig-core", name), encoding="utf-8").read()
        assert not any(0x400 <= ord(ch) <= 0x4ff for ch in text), name
