"""One topic per task, decided by one function (`rigcore.topics.topic_for`), asked by every path.

Measured 2026-10-05 on 109: 22 of 56 tasks still had more than one live topic after the 2026-10-03 registry
fix, and every topic made since then belonged to a hand-over heir or a reviewer. Room b76e8411 (poster-gen-01)
spoke in one topic, its card in the registry's, its own card file in a third. Causes pinned here:

* `dispatch.start_conversation` called `_legacy.bind(...)`, which is the shim's own `bind(g)`, not the bridge's -
  every continuation raised TypeError, was never bound and never got its lineage written;
* a reviewer's or resolver's lineage was written after the canvas had created it, so a notice in between made
  the room a task of its own (`room:<cid>`) with a topic of its own;
* the hand-over re-pointed the predecessor's binding, which can sit on a topic that is not the task's;
* nothing recorded the other topics, so old messages and buttons could not be traced to the task.
"""
import json
import os
import sys
import threading
import time

import conftest
import pytest

CHAT = -1001


def _T():
    import rigcore.topics as topics
    return topics


# ----------------------------------------------------------------------------------- the function itself

def test_the_registered_topic_is_the_answer_and_nothing_is_made(tmp_path):
    T = _T()
    snap = str(tmp_path)
    T.topic_adopt("task-a", CHAT, 500, "A", snap=snap)
    made = []
    got = T.topic_for("task-a", make=lambda name: made.append(name) or (CHAT, 501), snap=snap)
    assert got == (CHAT, 500) and made == []


def test_topics_the_task_already_has_are_found_the_oldest_kept_and_the_rest_aliased(tmp_path):
    T = _T()
    snap = str(tmp_path)
    found = lambda: [{"chat": CHAT, "thread": 700}, {"chat": CHAT, "thread": 650}, {"chat": CHAT, "thread": 900}]
    assert T.topic_for("t", candidates=found, snap=snap) == (CHAT, 650)
    entry = T.registry_load(snap)["t"]
    assert sorted(a["thread"] for a in entry["aliases"]) == [700, 900]
    assert T.topic_resolve(CHAT, 900, snap=snap) == (CHAT, 650, "t")        # an old message still finds the task
    assert T.topic_resolve(CHAT, 650, snap=snap) == (CHAT, 650, "t")
    assert T.topic_resolve(CHAT, 12345, snap=snap) is None


def test_six_askers_at_once_make_one_topic(tmp_path):
    T = _T()
    snap = str(tmp_path)
    made, out = [], []

    def make(name):
        time.sleep(0.05)
        made.append(name)
        return (CHAT, 1000 + len(made))
    threads = [threading.Thread(target=lambda: out.append(T.topic_for("t", make=make, name="N", snap=snap)))
               for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1 and set(out) == {(CHAT, 1001)}


def test_nothing_may_make_a_topic_nothing_is_made(tmp_path):
    T = _T()
    assert T.topic_for("t", snap=str(tmp_path)) is None
    assert T.topic_for("t", make=lambda n: None, snap=str(tmp_path)) is None
    assert T.topic_for("", make=lambda n: (CHAT, 1), snap=str(tmp_path)) is None


def test_a_dead_topic_hands_the_task_to_its_oldest_alias_not_to_a_new_topic(tmp_path):
    T = _T()
    snap = str(tmp_path)
    T.topic_register("t", [{"chat": CHAT, "thread": 10}, {"chat": CHAT, "thread": 30}, {"chat": CHAT, "thread": 20}],
                     snap=snap)
    assert T.topic_canonical("t", snap) == (CHAT, 10)
    assert T.topic_dead(CHAT, 10, snap=snap) == 1
    assert T.topic_canonical("t", snap) == (CHAT, 20)
    assert T.topic_dead(CHAT, 30, snap=snap) == 1                     # an alias dies: only the alias list changes
    assert T.topic_canonical("t", snap) == (CHAT, 20)
    assert T.topic_dead(CHAT, 20, snap=snap) == 1
    assert T.topic_canonical("t", snap) is None


def test_the_merge_plan_keeps_the_oldest_live_topic_and_is_empty_once_applied(tmp_path):
    T = _T()
    snap = str(tmp_path)
    dead = {"%d:330" % CHAT}
    registry = {"t": {"chat": CHAT, "thread": 443, "name": "room", "at": 1.0, "aliases": []}}
    family = {"t": [{"chat": CHAT, "thread": 330, "src": "card"}, {"chat": CHAT, "thread": 865, "src": "card"},
                    {"chat": CHAT, "thread": 880, "src": "binding"}, {"chat": CHAT, "thread": 338, "src": "card"}]}
    (item,) = T.topic_merge_plan(registry, family, dead=dead)
    assert item["canonical"] == (CHAT, 338) and item["aliases"] == [(CHAT, 443), (CHAT, 865), (CHAT, 880)]
    assert item["dead"] == [(CHAT, 330)]
    T.topic_register("t", [{"chat": CHAT, "thread": p[1]} for p in [(CHAT, 330), (CHAT, 865), (CHAT, 880), (CHAT, 338), (CHAT, 443)]],
                     snap=snap, dead=dead, prefer_oldest=True)
    reg = T.registry_load(snap)
    family["t"] = [{"chat": CHAT, "thread": 338, "src": "card"}, {"chat": CHAT, "thread": 880, "src": "binding"}]
    assert T.topic_merge_plan(reg, family, dead=dead) == []


# ----------------------------------------------------------------------------------- every path asks it

@pytest.fixture
def rooms(tmp_path):
    b, router = conftest.load_bridge(tmp_path, env={"TG_ALLOWED_CHATS": str(CHAT)})
    made, created = [], []

    def create_topic(chat_id, name):
        made.append(name)
        return 1000 + len(made)
    b.is_forum = lambda chat: True
    b.can_manage_topics = lambda chat: True
    b.create_topic = create_topic
    b.gate_quiet = lambda: (False, "")
    b.tags_recall = lambda cid: {}
    b.gate_destination = lambda: (CHAT, None)
    b.say2 = lambda *a, **kw: None

    def create(body):
        created.append(body)
        return {"id": body["conversation_id"]}
    router.routes["oh_post:/conversations"] = create
    b.canvas_agent_settings = lambda *a, **kw: {"llm": {}}
    b.canvas_hooks = lambda: {"pre_tool_use": []}
    b.oh_patch = lambda path, body: None
    original = router.resolve

    def resolve(key, *args, **kwargs):
        if key.startswith("oh_get:/conversations/"):
            return {"agent": {"llm": {"model": "litellm_proxy/plan"}}, "tags": {}, "workspace": {"working_dir": "/w"}}
        if key.startswith("oh_post:/conversations/") and key.endswith(("/switch_llm", "/goal")):
            return {}
        return original(key, *args, **kwargs)
    router.resolve = resolve
    b.send_message = lambda cid, text: None
    b.push_secrets = lambda cid: None
    b.arm_conversation = lambda cid: None
    b.snapshot_tree = lambda cid, projects: None
    b.room_key_for = lambda cid: "gAAAAAtoken"
    return b, router, made, created


def _goal(b, cid, **fields):
    os.makedirs(b.SNAP_DIR, exist_ok=True)
    with open(os.path.join(b.SNAP_DIR, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump(dict({"created": "2026-10-05T00:00:00Z"}, **fields), fh)


def test_an_heir_started_through_the_bridge_is_bound_in_its_tasks_topic(rooms):
    """Before: `_legacy.bind(thread=...)` raised TypeError (logged as 'bind() got an unexpected keyword
    argument'), the heir was never bound and its lineage never written, and its first notice made a topic."""
    b, router, made, created = rooms
    T = _T()
    _goal(b, "pred-1", task="t-heir", title="T heir", objective="x")
    T.topic_adopt("t-heir", CHAT, 777, "T heir")
    conv = b.start_conversation("continue", title="T heir", force=True, needs_claim=False, inherit_from="pred-1")
    cid = conv["id"]
    assert made == []
    assert b.STATE["bindings"][b.bkey(CHAT, 777)]["conversation_id"] == cid
    row = b.recall_goal(cid)
    assert row["inherit_of"] == "pred-1" and row["task_of"] == "pred-1"
    assert b.conv_target(cid) == (CHAT, 777) and made == []


def test_a_new_task_gets_one_topic_bound_and_registered(rooms):
    b, router, made, created = rooms
    T = _T()
    conv = b.start_conversation("do the new thing", title="New thing", force=True, needs_claim=False)
    cid = conv["id"]
    assert len(made) == 1
    assert b.STATE["bindings"][b.bkey(CHAT, 1001)]["conversation_id"] == cid
    assert T.topic_canonical("room:" + cid) == (CHAT, 1001)
    assert b.conv_target(cid) == (CHAT, 1001) and len(made) == 1


def test_a_callers_own_topic_is_not_duplicated_by_the_function(rooms):
    """/new, /next and project creation make and bind their own topic; start_conversation must not make a second."""
    b, router, made, created = rooms
    conv = b.start_conversation("x", title="t", force=True, needs_claim=False, topic_by_caller=True)
    assert made == []
    assert b.conv_target(conv["id"]) == (CHAT, 1001) and len(made) == 1        # the first notice makes the one


def test_a_reviewers_lineage_is_in_its_record_before_the_canvas_creates_it(rooms):
    """Before: `review_of` was written after creation; a notice in between made the reviewer a task with a topic
    of its own (52a1a5d2, 2026-10-05, a topic named 'You review branch ...')."""
    b, router, made, created = rooms
    T = _T()
    _goal(b, "pred-1", task="t-rev", title="T rev", objective="x")
    T.topic_adopt("t-rev", CHAT, 777, "T rev")
    seen = {}

    def create(body):
        path = os.path.join(b.SNAP_DIR, body["conversation_id"] + ".goal.json")
        seen["row"] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
        return {"id": body["conversation_id"]}
    router.routes["oh_post:/conversations"] = create
    conv = b.start_conversation("REVIEW", title="r", force=True, needs_claim=False, no_topic=True, of="pred-1")
    assert seen["row"] == {"task_of": "pred-1", "task": "t-rev", "key_stamp": 1}      # the reviewer carries the task it serves (and the key stamp, round 7)
    assert b.conv_target(conv["id"]) == (CHAT, 777) and made == []


def test_a_conflict_resolver_speaks_in_the_task_it_serves(rooms):
    b, router, made, created = rooms
    T = _T()
    _goal(b, "pred-1", task="t-res", title="T res", objective="x")
    T.topic_adopt("t-res", CHAT, 777, "T res")
    _goal(b, "res-1", conflict_of="pred-1", objective="resolve the conflict")
    assert b.conv_target("res-1") == (CHAT, 777) and made == []


def test_a_sub_agent_or_probe_with_no_task_record_opens_no_topic(rooms):
    b, router, made, created = rooms
    assert b.conv_target("a-sub-agent-conversation") == (CHAT, None) and made == []


def test_a_topic_a_person_binds_becomes_the_tasks_topic_and_a_second_one_an_alias(rooms):
    b, router, made, created = rooms
    T = _T()
    _goal(b, "c-1", task="t-user", title="T user", objective="x")
    _goal(b, "c-2", task="t-user", title="T user", objective="x")
    b.bind(CHAT, "c-1", thread=555)
    b.bind(CHAT, "c-2", thread=556)
    assert T.topic_canonical("t-user") == (CHAT, 555)
    assert T.topic_resolve(CHAT, 556) == (CHAT, 555, "t-user")
    assert b.conv_target("c-2") == (CHAT, 555) and made == []


def test_a_task_whose_conversation_is_bound_but_unregistered_reuses_that_topic(rooms):
    """A re-dispatched room of a task whose earlier room was bound by /new: the binding is the topic."""
    b, router, made, created = rooms
    T = _T()
    _goal(b, "sib", task="t-p", title="T p", objective="x")
    _goal(b, "new", task="t-p", title="T p", objective="x")
    b.STATE.setdefault("bindings", {})[b.bkey(CHAT, 321)] = {"conversation_id": "sib"}
    assert b.conv_target("new") == (CHAT, 321) and made == []
    assert T.topic_canonical("t-p") == (CHAT, 321)


def test_a_dead_topic_is_replaced_by_the_tasks_alias_before_a_new_one_is_made(rooms):
    b, router, made, created = rooms
    T = _T()
    _goal(b, "c-1", task="t-dead", title="T dead", objective="x")
    b.bind(CHAT, "c-1", thread=40)
    T.topic_adopt("t-dead", CHAT, 41, "alias")
    assert T.topic_canonical("t-dead") == (CHAT, 40)
    b.topic_forget(CHAT, 40)
    assert T.topic_canonical("t-dead") == (CHAT, 41)
    assert b.task_topic_or_new(CHAT, "c-1", "T dead", avoid=40) == 41 and made == []


def test_a_message_from_an_old_topic_lands_in_the_tasks_current_one(rooms):
    b, router, made, created = rooms
    T = _T()
    T.topic_register("t-old", [{"chat": CHAT, "thread": 100}, {"chat": CHAT, "thread": 200}])
    assert b.inbound_thread(str(CHAT), 200) == 100
    b.STATE.setdefault("bindings", {})[b.bkey(CHAT, 200)] = {"conversation_id": "x"}
    assert b.inbound_thread(str(CHAT), 200) == 200                      # a topic that still has a binding is left alone
    assert b.inbound_thread(str(CHAT), 999) == 999


# ----------------------------------------------------------------------------------- b76e8411, replayed

def test_replay_b76e8411_the_relay_the_card_and_the_reviewer_share_one_topic(tmp_path, monkeypatch):
    """poster-gen-01, 2026-10-04/05: the merge card sat in the registry's topic (443), the room's events went
    to the predecessor's binding (880) and the heir's own card file named a third (338, made by a notice that
    raced the lineage write); the reviewer made a fourth. Now the hand-over moves the binding onto the task's
    topic, the strays become aliases, and the reviewer follows the task."""
    from test_ceiling_handover_keeps_one_branch import _base_row, _env, _p, _scratch, _wire_common
    scratch = _scratch(tmp_path)
    cid, heir_id = "predecessor-r", "heir-r"
    env = dict(_env(scratch), TG_ALLOWED_CHATS=str(CHAT))
    b, router = conftest.load_bridge(tmp_path, env=env)
    _wire_common(b, router, scratch, cid, heir_id)
    monkeypatch.setattr(b.requests, "delete", lambda *a, **kw: None)
    made = []
    b.create_topic = lambda chat_id, name: made.append(name) or 9000 + len(made)
    b.is_forum = lambda chat: True
    b.can_manage_topics = lambda chat: True
    b.gate_quiet = lambda: (False, "")
    b.say2 = lambda *a, **kw: None
    b.start_conversation = lambda text, title=None, projects=None, tools_profile=None, tier=None, force=False, \
        needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False, inherit_from=None, **kw: {"id": heir_id}
    b.resume_or_push = lambda c, restore=False: True
    b.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    T = _T()
    row = _base_row(scratch)
    row.update(task="poster-gen-01", title="poster", created="2026-10-02T05:35:29Z")
    b.save_goal(cid, row)
    T.topic_adopt("poster-gen-01", CHAT, 443, "room 4845b05b")                       # where the merge card goes
    b.STATE.setdefault("bindings", {})[b.bkey(CHAT, 880)] = {                         # where the relay goes
        "conversation_id": cid, "last_ts": "", "named": True, "topic_name": "Fix warnings"}
    b.card_update(heir_id, lambda st: st.__setitem__("topic", {"chat": CHAT, "thread": 338, "name": "TASK poster"}))

    got = b.maybe_auto_handover(key=b.bkey(CHAT, 880), cid=cid, chat_id=CHAT, thread=880, status="running")

    assert got == heir_id
    bindings = b.STATE["bindings"]
    assert bindings[b.bkey(CHAT, 443)]["conversation_id"] == heir_id             # the relay moved to the task's topic
    assert b.bkey(CHAT, 880) not in bindings
    assert b.conv_target(heir_id) == (CHAT, 443)                                  # the merge card, the same topic
    assert b.card_load(heir_id)["topic"]["thread"] == 443                          # the stray card file followed
    aliases = {a["thread"] for a in T.registry_load()["poster-gen-01"]["aliases"]}
    assert aliases == {880, 338}                                                  # and the old topics still resolve
    assert T.topic_resolve(CHAT, 880) == (CHAT, 443, "poster-gen-01")
    _goal(b, "rev-1", review_of=heir_id, objective="You review branch x")
    assert b.conv_target("rev-1") == (CHAT, 443)
    assert made == []                                                              # nothing new was made, anywhere
