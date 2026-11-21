"""2026-11-20 (owner): a deleted room takes its Telegram topic with it, and a room of a finished task goes sooner.

`rigcore.telegram.topicgc` (the bridge's tick) deletes the topic the rig made for a room the canvas no longer has: `deleteForumTopic`, `closeForumTopic`
when the bot lacks the right, the binding dropped either way; never the General topic, the rig or owner topic, a topic a live room still speaks in, a
topic the rig did not make, or a room the canvas did not clearly answer a 404 for. A backlog of orphans is taken `GC_PASS_LIMIT` at a time and a Telegram
429 ends the pass. `rooms.done_grace_hours` (6) is the silence of the `task_done` rule alone; the other rules keep `rooms.ended_grace_hours` (24).
Tier 1, no network: Telegram and the canvas are replaced by what a test says.
"""
import datetime
import json
import os
import time

import pytest

import conftest

HOSTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
CHAT = -1001234567890
RIG = (CHAT, 5)                                   # the rig topic
OWNER = (CHAT, 6)                                 # the owner's notify_chat topic
DEAD = "dead0001-aaaa-4000-8000-000000000001"
LIVE = "live0002-aaaa-4000-8000-000000000002"
TASKMATE = "mate0003-aaaa-4000-8000-000000000003"


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    yield


class Tg:
    """`transport.tg`: records `(method, chat, thread)`; `answers[method]` is a dict or a list used one answer per call (the last one repeats)."""

    def __init__(self, **answers):
        self.calls, self.answers = [], answers

    def __call__(self, method, **params):
        self.calls.append((method, params.get("chat_id"), params.get("thread")))
        got = self.answers.get(method, {"ok": True, "result": True})
        if isinstance(got, list):
            got = got.pop(0) if len(got) > 1 else got[0]
        return got

    def methods(self):
        return [c[0] for c in self.calls]


class World:
    def __init__(self, tmp_path, monkeypatch):
        import rigcore.telegram.topicgc as gc
        self.gc, self.tmp = gc, tmp_path
        self.bindings, self.live, self.unknown = {}, [LIVE], set()
        self.cards, self.tasks, self.registry = {}, {}, {}
        self.dropped, self.forgotten = [], []
        self.tg = Tg()
        gc._GC_DUE[0] = 0.0
        gc._GC_FAILED.clear()
        monkeypatch.setattr(gc._transport, "tg", lambda *a, **k: self.tg(*a, **k))
        monkeypatch.setattr(gc._notify, "telegram_off", lambda: False)
        monkeypatch.setattr(gc._notify, "rig_pair", lambda: RIG)
        monkeypatch.setattr(gc._settings, "get", lambda key, project=None: "%d:%d" % OWNER if key == "notify_chat" else "")
        monkeypatch.setattr(gc._canvas, "conversations", lambda limit=None: [{"id": cid} for cid in self.live])
        monkeypatch.setattr(gc._canvas, "oh_get", self._oh_get)
        monkeypatch.setitem(gc._records._state.STATE, "bindings", self.bindings)
        monkeypatch.setattr(gc._records, "card_topic", lambda cid: self.cards.get(cid))
        monkeypatch.setattr(gc._records, "task_key", lambda cid: ("", self.tasks.get(cid)))
        monkeypatch.setattr(gc._registry, "registry_load", lambda snap=None: self.registry)
        monkeypatch.setattr(gc._registry, "grave_load", lambda snap=None: {})
        monkeypatch.setattr(gc._topics, "unbind", lambda chat, thread: self._unbind(chat, thread))
        monkeypatch.setattr(gc._records, "topic_forget", lambda chat, thread: self.forgotten.append((chat, thread)))
        monkeypatch.setattr(gc, "gc_log_path", lambda: str(tmp_path / "topic-gc.jsonl"))

    def _oh_get(self, endpoint, **params):
        cid = endpoint.rsplit("/", 1)[-1]
        if cid in self.unknown:
            raise RuntimeError("GET %s -> 503 busy" % endpoint)
        if cid in self.live:
            return {"id": cid}
        raise RuntimeError("GET %s -> 404 {}" % endpoint)

    def _unbind(self, chat, thread):
        self.bindings.pop("%s:%s" % (chat, thread), None)
        self.dropped.append((chat, thread))

    def bind(self, thread, cid, chat=CHAT, named="room title", **more):
        entry = dict({"conversation_id": cid, "backend": "canvas"}, **more)
        if named:
            entry["topic_name"] = named
        self.bindings["%s:%s" % (chat, thread)] = entry

    def rows(self):
        path = self.tmp / "topic-gc.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# ------------------------------------------------------------------------------------------------ the topic goes with its room
def test_the_topic_of_a_deleted_room_is_deleted_unbound_forgotten_and_logged_once(world):
    world.bind(11, DEAD)
    done = world.gc.gc_sweep()
    assert world.tg.calls == [("deleteForumTopic", CHAT, 11)]
    assert done["deleted"] == 1 and world.dropped == [(CHAT, 11)] and world.forgotten == [(CHAT, 11)] and "%s:11" % CHAT not in world.bindings
    rows = world.rows()
    assert len(rows) == 1 and rows[0]["result"] == "deleted" and rows[0]["why"] == "room-gc" and rows[0]["cid"] == DEAD[:8] and rows[0]["thread"] == 11


def test_a_bot_without_the_right_closes_the_topic_instead_and_the_binding_still_goes(world):
    world.tg.answers["deleteForumTopic"] = {"ok": False, "error_code": 400, "description": "Bad Request: not enough rights to delete the topic"}
    world.bind(11, DEAD)
    done = world.gc.gc_sweep()
    assert world.tg.methods() == ["deleteForumTopic", "closeForumTopic"]
    assert done["closed"] == 1 and done["deleted"] == 0 and world.dropped == [(CHAT, 11)] and world.rows()[0]["result"] == "closed"


def test_a_topic_that_can_be_neither_deleted_nor_closed_keeps_its_binding_and_is_not_retried_for_an_hour(world):
    refuse = {"ok": False, "error_code": 400, "description": "Bad Request: not enough rights"}
    world.tg.answers.update(deleteForumTopic=refuse, closeForumTopic=refuse)
    world.bind(11, DEAD)
    assert world.gc.gc_sweep()["failed"] == 1 and "%s:11" % CHAT in world.bindings and world.dropped == [] and world.rows() == []
    world.tg.calls.clear()
    assert world.gc.gc_sweep()["failed"] == 0 and world.tg.calls == [], "the same topic is not asked of Telegram on every pass"


def test_a_topic_telegram_no_longer_has_is_only_unbound(world):
    world.tg.answers["deleteForumTopic"] = {"ok": False, "error_code": 400, "description": "Bad Request: message thread not found"}
    world.bind(11, DEAD)
    done = world.gc.gc_sweep()
    assert world.tg.methods() == ["deleteForumTopic"] and done["gone"] == 1 and world.dropped == [(CHAT, 11)] and world.rows()[0]["result"] == "gone"


# ------------------------------------------------------------------------------------------------ what is never touched
def test_only_the_topic_of_the_deleted_room_goes_never_general_the_rig_owner_live_or_hand_made_topics(world):
    world.live = [LIVE, TASKMATE]
    world.bind(11, DEAD)                                              # the one that goes
    world.bind(1, DEAD)                                               # General
    world.bind(RIG[1], DEAD)                                          # the rig topic
    world.bind(OWNER[1], DEAD)                                        # the owner's notify topic
    world.bind(12, DEAD, named="")                                    # a topic a person made and bound by hand: no label of the rig's
    world.bind(13, LIVE)                                              # bound to a live room
    world.bind(14, DEAD)                                              # the deleted room's old topic, but its task's registry topic and a live room speaks there
    world.tasks[TASKMATE] = "t-shared"
    world.registry["t-shared"] = {"chat": CHAT, "thread": 14, "aliases": []}
    world.bind(15, DEAD)                                              # an alias of that task's topic
    world.registry["t-shared"]["aliases"] = [{"chat": CHAT, "thread": 15}]
    world.bind(16, DEAD)                                              # a live room's card names it
    world.cards[LIVE] = {"chat": CHAT, "thread": 16, "name": ""}
    world.bind(17, DEAD, chat=424242)                                 # a private chat has no topics
    world.bind(18, "")                                                # bound to no conversation: not a room's topic
    world.gc.gc_sweep()
    assert world.tg.calls == [("deleteForumTopic", CHAT, 11)], world.tg.calls
    assert sorted(world.bindings) == sorted("%s:%s" % (c, t) for c, t in [(CHAT, 1), RIG, OWNER, (CHAT, 12), (CHAT, 13), (CHAT, 14), (CHAT, 15), (CHAT, 16), (424242, 17), (CHAT, 18)])


def test_a_room_the_canvas_did_not_clearly_call_gone_keeps_its_topic(world):
    world.unknown = {DEAD}                                            # a 503: the canvas is busy, that is not "deleted"
    world.bind(11, DEAD)
    world.gc.gc_sweep()
    assert world.tg.calls == [] and "%s:11" % CHAT in world.bindings


def test_nothing_is_deleted_when_the_canvas_list_cannot_be_read(world, monkeypatch):
    world.bind(11, DEAD)

    def broken(limit=None):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(world.gc._canvas, "conversations", broken)
    assert world.gc.gc_sweep()["deleted"] == 0 and world.tg.calls == [] and "%s:11" % CHAT in world.bindings


def test_nothing_is_deleted_while_telegram_is_off(world, monkeypatch):
    world.bind(11, DEAD)
    monkeypatch.setattr(world.gc._notify, "telegram_off", lambda: True)
    assert world.gc.gc_sweep()["deleted"] == 0 and world.tg.calls == []


# ------------------------------------------------------------------------------------------------ the backlog, in steps
def test_a_backlog_of_orphan_topics_is_taken_twenty_a_pass(world):
    for n in range(30):
        world.bind(100 + n, "gone%04d-aaaa-4000-8000-000000000000" % n)
    first = world.gc.gc_sweep()
    assert first["deleted"] == 20 == world.gc.GC_PASS_LIMIT and len(world.tg.calls) == 20 and len(world.bindings) == 10
    second = world.gc.gc_sweep()
    assert second["deleted"] == 10 and len(world.bindings) == 0 and len(world.rows()) == 30


def test_a_429_ends_the_pass_keeps_that_topic_and_the_next_pass_waits_its_retry_after(world):
    limited = {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 120", "parameters": {"retry_after": 120}}
    world.tg.answers["deleteForumTopic"] = [{"ok": True}, {"ok": True}, limited]
    for n in range(5):
        world.bind(100 + n, "gone%04d-aaaa-4000-8000-000000000000" % n)
    before = time.time()
    done = world.gc.gc_tick()
    assert done["deleted"] == 2 and done["limited"] == 120 and len(world.tg.calls) == 3 and len(world.bindings) == 3
    assert world.gc._GC_DUE[0] >= before + 121, "the next pass is after Telegram's retry_after"
    world.tg.calls.clear()
    assert world.gc.gc_tick() is None and world.tg.calls == [], "a tick before then does nothing"


# ------------------------------------------------------------------------------------------------ the done grace
NOW = 1_800_000_000.0


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def _room(cid, idle_h, task="t1", status="paused"):
    return {"id": cid, "execution_status": status, "created_at": _stamp(100), "updated_at": _stamp(idle_h), "tags": {"task": task, "project": "p"}}


def _stale(rooms, goals=None, done=lambda r: "", recommended=None, done_hours=None):
    import rigcore.superseded as sup
    return sorted((r["id"], rule) for r, rule, _ in sup.stale_candidates(rooms, goals or {}, NOW, 24.0, done, recommended or {}, set(), done_hours=done_hours))


def test_a_room_of_a_done_task_goes_after_six_hours_every_other_rule_after_twenty_four():
    done_room, superseded = _room("done1111", 7, task="t-done"), _room("sups2222", 7, task="t2")
    newer = dict(_room("newr3333", 1, task="t2", status="finished"), created_at=_stamp(10))
    goals = {"sups2222": {"superseded_by": "newr3333"}}
    rooms = [done_room, superseded, newer]

    def done(room):
        return "in done/" if (room["tags"]["task"] == "t-done") else ""
    assert _stale(rooms, goals, done=done, done_hours=6) == [("done1111", "task_done")], "7 h: the done one goes, the superseded one does not"
    assert _stale(rooms, goals, done=done) == [], "without the shorter grace both wait the 24 h as before"
    later = [_room("done1111", 25, task="t-done"), _room("sups2222", 25, task="t2"), newer]
    assert _stale(later, goals, done=done, done_hours=6) == [("done1111", "task_done"), ("sups2222", "superseded")]
    assert _stale([_room("done1111", 5, task="t-done")], done=done, done_hours=6) == [], "5 h is inside the six"


def test_a_reviewer_of_a_done_task_and_a_room_the_rig_ended_keep_the_long_grace(tmp_path):
    parent = _room("parn1111", 1, task="t-done", status="finished")
    reviewer = dict(_room("rev22222", 7, task=""), tags={"reviewof": "parn1111", "project": "p"})
    goals = {"parn1111": {"merged": True}, "rev22222": {"review_of": "parn1111"}}
    assert _stale([parent, reviewer], goals, done_hours=6) == [], "a reviewer is not the room whose task is done: 24 h"
    assert _stale([parent, dict(reviewer, updated_at=_stamp(25))], goals, done_hours=6) == [("rev22222", "reviewer")]


def test_the_registry_row_says_six_by_default_and_has_both_labels():
    import rigcore.common.settings as settings
    import rigcore.common.i18n as i18n
    row = settings.BY_KEY["rooms.done_grace_hours"]
    assert row.default == 6 and settings.BY_KEY["rooms.ended_grace_hours"].default == 24
    base = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n")
    for lang in ("en", "uk"):
        with open(os.path.join(base, lang + ".json"), encoding="utf-8") as handle:
            catalogue = json.load(handle)
        assert catalogue["common.settings.rooms.done_grace_hours.label"] and catalogue["common.settings.rooms.done_grace_hours.hint"]
    assert i18n is not None


def test_the_sweep_hands_the_done_grace_to_the_stale_rules(tmp_path, monkeypatch, capsys):
    module = conftest._load_module_from_path(os.path.join(HOSTS, "room-superseded-close"), "room_superseded_close_1120", {})
    seen = {}
    module.panel_get = lambda path, token=False: {"rooms": []} if path == "/api/now" else []
    module.task_done_probe = lambda cache: (lambda room: "")
    module.canvas_rooms = lambda: []
    monkeypatch.setattr(module._records, "iter_goals", lambda: iter([]))
    module.REFUSED_FILE = str(tmp_path / "stale-delete-refused.json")
    values = {"rooms.ended_grace_hours": 24, "rooms.done_grace_hours": 6, "rooms.stale_sweep_live": True, "rooms.stale_delete_tries": 3}
    monkeypatch.setattr(module._settings, "get", lambda key, project=None: values[key])
    monkeypatch.setattr(module._superseded, "run_stale", lambda *a, **k: seen.update(k, hours=a[3]) or ([], []))
    module.close_stale(True)
    assert seen["done_hours"] == 6.0 and seen["hours"] == 24.0
    assert "(6 h when the task is done)" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------ the daily summary
def test_the_daily_summary_counts_the_topics_deleted_in_the_day_and_not_the_closed_ones():
    module = conftest._load_module_from_path(os.path.join(HOSTS, "rig-health-daily"), "rig_health_daily_topics", {})
    now = 1_800_000_000
    ledger = "\n".join(json.dumps(row) for row in (
        {"at": now - 100, "result": "deleted"}, {"at": now - 200, "result": "closed"}, {"at": now - 90000, "result": "deleted"},
        {"at": now - 300, "result": "deleted"})) + "\nnot json\n"
    assert module.parse_topics(ledger, now) == 2
    assert module.parse_topics("", now) == 0


# ------------------------------------------------------------------------------------------------ the bridge releases the binding first
def test_a_room_the_bridge_sees_gone_queues_its_own_topic_without_a_notice_and_the_pass_deletes_it(world, monkeypatch):
    import rigcore.room as room
    graves = {}
    world.bind(11, DEAD)                                              # the rig made it
    world.bind(12, DEAD, named="")                                    # a person's own topic bound by hand
    said = []
    monkeypatch.setattr(room, "_GONE_TOLD", set())
    monkeypatch.setattr(room._records, "drop_room_entries", lambda cid: 0)
    monkeypatch.setattr(room._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(room._state, "save_state", lambda st: None)
    monkeypatch.setattr(room._notify, "say", lambda chat, text, **kw: said.append(kw.get("thread")))
    monkeypatch.setattr(room._registry, "grave_add", lambda chat, thread, cid: graves.__setitem__("%s:%s" % (chat, thread), {"chat": int(chat), "thread": int(thread), "cid": cid}))
    monkeypatch.setattr(room._registry, "grave_load", lambda snap=None: graves)
    monkeypatch.setattr(room._registry, "grave_drop", lambda chat, thread, snap=None: graves.pop("%s:%s" % (chat, thread), None))
    monkeypatch.setattr(room._state, "STATE", {"bindings": world.bindings}, raising=False)
    room.conversation_gone(DEAD)
    assert said == [12], "a hand-made topic still gets the old message, the rig's own topic gets none"
    assert list(graves) == ["%s:11" % CHAT] and world.bindings == {}
    done = world.gc.gc_sweep()
    assert world.tg.calls == [("deleteForumTopic", CHAT, 11)] and done["deleted"] == 1 and graves == {}
    assert world.rows()[0]["thread"] == 11


def test_a_queued_topic_that_a_live_room_speaks_in_is_forgotten_not_deleted(world, monkeypatch):
    graves = {"%s:14" % CHAT: {"chat": CHAT, "thread": 14, "cid": DEAD}, "%s:1" % CHAT: {"chat": CHAT, "thread": 1, "cid": DEAD}}
    world.cards[LIVE] = {"chat": CHAT, "thread": 14, "name": ""}
    monkeypatch.setattr(world.gc._registry, "grave_load", lambda snap=None: graves)
    monkeypatch.setattr(world.gc._registry, "grave_drop", lambda chat, thread, snap=None: graves.pop("%s:%s" % (chat, thread), None))
    world.gc.gc_sweep()
    assert world.tg.calls == [] and "%s:14" % CHAT not in graves


# ------------------------------------------------------------------------------------------------ topics left bound to no conversation
def test_a_rig_topic_bound_to_no_conversation_goes_after_the_grace_and_not_before(world, monkeypatch):
    world.bind(11, "")
    world.bind(12, "", prev_conversation_id=LIVE)                     # its previous room is alive: not an orphan
    world.bind(13, "", named="")                                      # not the rig's
    assert world.gc.gc_sweep()["deleted"] == 0 and world.tg.calls == [], "first sight: nothing yet"
    first = world.gc._GC_IDLE["%s:11" % CHAT]
    monkeypatch.setattr(world.gc.time, "time", lambda: first + world.gc.GC_IDLE_GRACE + 1)
    done = world.gc.gc_sweep()
    assert world.tg.calls == [("deleteForumTopic", CHAT, 11)] and done["deleted"] == 1


def test_an_idle_topic_a_live_task_still_uses_is_not_deleted(world, monkeypatch):
    world.live = [LIVE, TASKMATE]
    world.tasks[TASKMATE] = "t-shared"
    world.registry["t-shared"] = {"chat": CHAT, "thread": 11, "aliases": []}
    world.bind(11, "")
    world.gc.gc_sweep()
    first = world.gc._GC_IDLE.get("%s:11" % CHAT, 0)
    monkeypatch.setattr(world.gc.time, "time", lambda: first + world.gc.GC_IDLE_GRACE + 1)
    world.gc.gc_sweep()
    assert world.tg.calls == []
