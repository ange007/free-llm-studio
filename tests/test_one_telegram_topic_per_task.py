"""rig-bridge-2026-10-03-every-conversation-opens-its-own-telegram-topic: one topic per TASK.

Measured live (72 h of studio-bridge log): 72 'its own topic now' lines for 28 conversations, up to four per
conversation inside the same second (check-then-create with no lock), and reviewers/side conversations with
no goal record opened topics too.
"""
import json
import os
import sys
import threading
import time

import conftest


def _goal(module, cid, **fields):
    os.makedirs(module.SNAP_DIR, exist_ok=True)
    with open(os.path.join(module.SNAP_DIR, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump(dict({"created": "2026-10-03T00:00:00Z"}, **fields), fh)


def _setup(tmp_path, delay=0.0, rig_topic=False):
    module, _router = conftest.load_bridge(tmp_path)
    made = []

    def create_topic(chat_id, name):
        time.sleep(delay)
        made.append(name)
        return 1000 + len(made)

    module.is_forum = lambda chat: True
    module.can_manage_topics = lambda chat: True
    module.create_topic = create_topic
    module.gate_quiet = lambda: (False, "")
    module.tags_recall = lambda cid: {}
    if not rig_topic:
        module.gate_destination = lambda: (1, None)
    return module, made


def test_reviewer_heir_and_redispatch_of_one_task_share_one_topic(tmp_path):
    module, made = _setup(tmp_path)
    _goal(module, "aaaaaaaa", task="kontrl-tariff-34", title="Tariff 34", objective="x")
    _goal(module, "bbbbbbbb", task="kontrl-tariff-34", title="Tariff 34", objective="x")   # re-dispatch
    _goal(module, "cccccccc", review_of="aaaaaaaa")                                          # reviewer
    _goal(module, "dddddddd", inherit_of="bbbbbbbb")                                          # heir
    got = {cid: module.conv_target(cid) for cid in ("aaaaaaaa", "bbbbbbbb", "cccccccc", "dddddddd")}
    assert len(made) == 1, made
    assert len(set(got.values())) == 1 and list(got.values())[0] == (1, 1001)


def test_concurrent_passes_create_one_topic(tmp_path):
    module, made = _setup(tmp_path, delay=0.05)
    _goal(module, "aaaaaaaa", task="t-1", title="T one", objective="x")
    out = []
    threads = [threading.Thread(target=lambda: out.append(module.conv_target("aaaaaaaa"))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(made) == 1, made
    assert set(out) == {(1, 1001)}


def test_side_conversation_without_a_goal_record_opens_no_topic(tmp_path):
    module, made = _setup(tmp_path, rig_topic=True)
    got = module.conv_target("fbe41d35")
    # no topic of its own - it speaks in the rig topic (made once, for the rig), never in a forum's General
    assert made == ["rig"]
    assert got == (1, 1001)
    assert module.conv_target("fbe41d35") == (1, 1001) and made == ["rig"]


def test_an_existing_card_topic_of_a_sibling_attempt_is_reused(tmp_path):
    module, made = _setup(tmp_path)
    _goal(module, "aaaaaaaa", task="t-2", title="T two", objective="x")
    _goal(module, "bbbbbbbb", task="t-2", title="T two", objective="x")
    module.card_update("aaaaaaaa", lambda st: st.__setitem__("topic", {"chat": 1, "thread": 555, "name": "T two"}))
    assert module.conv_target("bbbbbbbb") == (1, 555)
    assert made == []


def test_a_topic_the_chat_reports_gone_is_dropped_once(tmp_path):
    module, made = _setup(tmp_path)
    _goal(module, "aaaaaaaa", task="t-3", title="T three", objective="x")
    assert module.conv_target("aaaaaaaa") == (1, 1001)
    key = module.bkey(1, 1001)
    module.STATE.setdefault("bindings", {})[key] = {"topic_name": "T three"}
    calls = []
    module.tg = lambda method, **kw: (calls.append(method) or
                                      {"ok": False, "error_code": 400,
                                       "description": "Bad Request: TOPIC_ID_INVALID"})
    assert module.rename_topic(1, 1001, "T three") is False
    assert key not in module.STATE["bindings"]
    assert sys.modules["rigcore.topics"].registry_load() == {}
    assert module.card_load("aaaaaaaa").get("topic") is None
    assert calls == ["editForumTopic"]
    # the task's next conversation makes one new topic, not a retry loop
    assert module.conv_target("aaaaaaaa") == (1, 1002)
    assert len(made) == 2
