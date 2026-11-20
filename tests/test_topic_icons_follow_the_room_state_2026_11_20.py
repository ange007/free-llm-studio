"""2026-11-20 (owner): the icon of a room's Telegram topic says the room's state (`rigcore.telegram.topicicons`).

The panel's states map to a small fixed set of icons through ONE table; an icon is looked up in the set Telegram allows (`getForumTopicIconStickers`, fetched once and
cached) and a state with no emoji in it leaves the topic alone; an icon is set only when it changes; a 429 ends the pass and the next waits `retry_after`; at most
`PASS_LIMIT` edits a pass. Tier 1, no network.
"""
import time

import pytest

import conftest

CHAT = -1001234567890
RIG = (CHAT, 5)
LIVE = ["%d%d%d%d%d%d%d%d-0000-4000-8000-000000000000" % ((n,) * 8) for n in range(1, 9)]
# the allowed set of a test: emoji -> id (the lightning carries a variation selector, as Telegram spells it)
SET = {"⚡️": "id-bolt", "❓": "id-q", "\U0001F440": "id-eyes", "✅": "id-ok", "\U0001F3C1": "id-flag", "\U0001F4A4": "id-zzz", "❗️": "id-bang"}


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    yield


class Tg:
    def __init__(self, stickers=None):
        self.calls, self.edit_answers = [], [{"ok": True}]
        self.stickers = SET if stickers is None else stickers

    def __call__(self, method, **params):
        self.calls.append((method, params.get("chat_id"), params.get("thread"), params.get("icon_custom_emoji_id")))
        if method == "getForumTopicIconStickers":
            return {"ok": True, "result": [{"emoji": e, "custom_emoji_id": i} for e, i in self.stickers.items()]}
        got = self.edit_answers.pop(0) if len(self.edit_answers) > 1 else self.edit_answers[0]
        return got

    def edits(self):
        return [c for c in self.calls if c[0] == "editForumTopic"]


class World:
    def __init__(self, tmp_path, monkeypatch, stickers=None):
        import rigcore.telegram.topicicons as ic
        self.ic, self.tmp = ic, tmp_path
        self.tg = Tg(stickers)
        self.bindings, self.now_rows, self.dash_rows = {}, [], []
        ic._ICON_DUE[0] = 0.0
        ic._ICON_FAILED.clear()
        ic._SET.update(at=0.0, icons={})
        monkeypatch.setattr(ic._transport, "tg", lambda *a, **k: self.tg(*a, **k))
        monkeypatch.setattr(ic._notify, "telegram_off", lambda: False)
        monkeypatch.setattr(ic._gc, "protected_pairs", lambda: {RIG})
        monkeypatch.setattr(ic._canvas, "conversations", lambda limit=None: [{"id": c} for c in LIVE])
        monkeypatch.setitem(ic._records._state.STATE, "bindings", self.bindings)
        monkeypatch.setattr(ic._records, "recall_goal", lambda cid: {})
        monkeypatch.setattr(ic, "icon_store_path", lambda: str(tmp_path / "topic-icons.json"))
        monkeypatch.setattr(ic, "icon_panel_json", self._panel)

    def _panel(self, path, token=True):
        return {"rooms": self.now_rows} if path == "/api/now" else {"rows": self.dash_rows}

    def room(self, n, thread, state, **more):
        cid = LIVE[n - 1]
        self.bindings["%s:%s" % (CHAT, thread)] = {"conversation_id": cid, "topic_name": "room %d" % n}
        self.now_rows.append(dict({"cid": cid[:8], "state": state, "project": "p", "task": "t%d" % n}, **more))
        return cid


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# ------------------------------------------------------------------------------------------------ the mapping
def test_every_state_of_the_panel_has_an_icon_key_and_every_key_has_candidates():
    import rigcore.panel.states as states
    import rigcore.telegram.topicicons as ic
    assert set(states.STATES) == set(ic.STATE_ICON), "a new panel state must say which icon it takes (or be listed here on purpose)"
    assert set(ic.STATE_ICON.values()) <= set(ic.ICONS) and all(ic.ICONS[key] for key in ic.ICONS)


def test_the_chosen_icon_is_the_first_emoji_of_the_key_the_allowed_set_has(world):
    allowed = world.ic.allowed_icons(100.0)
    assert world.ic.icon_for("working", allowed) == "id-bolt", "a variation selector does not matter"
    assert world.ic.icon_for("owner", allowed) == "id-q" and world.ic.icon_for("merged", allowed) == "id-flag" and world.ic.icon_for("failed", allowed) == "id-bang"
    assert world.ic.icon_for("queued", allowed) is None, "no clock, hourglass or inbox in the set"


def test_the_allowed_set_is_fetched_once_and_cached_for_a_day(world):
    world.ic.allowed_icons(100.0)
    world.ic.allowed_icons(100.0 + 3600)
    assert [c[0] for c in world.tg.calls].count("getForumTopicIconStickers") == 1
    world.ic.allowed_icons(100.0 + 90000)
    assert [c[0] for c in world.tg.calls].count("getForumTopicIconStickers") == 2


# ------------------------------------------------------------------------------------------------ what a pass does
def test_each_topic_gets_the_icon_of_its_rooms_state_and_the_name_is_not_sent(world):
    world.room(1, 11, "working")
    world.room(2, 12, "needs")
    world.room(3, 13, "reviewing")
    world.room(4, 14, "queued")                                       # no emoji in the set: left alone
    world.room(5, 15, "gaveup")
    done = world.ic.icon_sweep()
    assert sorted(world.tg.edits()) == sorted([("editForumTopic", CHAT, 11, "id-bolt"), ("editForumTopic", CHAT, 12, "id-q"),
                                               ("editForumTopic", CHAT, 13, "id-eyes"), ("editForumTopic", CHAT, 15, "id-bang")])
    assert done["set"] == 4 and done["skipped"] == 1


def test_an_icon_is_set_only_when_the_state_changes(world):
    world.room(1, 11, "working")
    world.ic.icon_sweep()
    assert len(world.tg.edits()) == 1
    world.ic.icon_sweep()
    assert len(world.tg.edits()) == 1, "the same state on the next tick: no edit"
    world.now_rows[0]["state"] = "mergeable"
    world.ic.icon_sweep()
    assert world.tg.edits()[-1] == ("editForumTopic", CHAT, 11, "id-ok") and len(world.tg.edits()) == 2


def test_a_state_with_no_icon_in_the_set_keeps_the_icon_the_topic_has(world):
    world.room(1, 11, "working")
    world.ic.icon_sweep()
    world.now_rows[0]["state"] = "queued"                             # nothing in the set for it
    world.ic.icon_sweep()
    assert len(world.tg.edits()) == 1, "no call to clear or change the icon"


def test_a_merged_room_the_panel_no_longer_lists_still_gets_the_merged_icon(world):
    cid = LIVE[0]
    world.bindings["%s:11" % CHAT] = {"conversation_id": cid, "topic_name": "x"}
    world.dash_rows.append({"cid": cid[:8], "merged": "True"})
    world.ic.icon_sweep()
    assert world.tg.edits() == [("editForumTopic", CHAT, 11, "id-flag")]


def test_a_reviewer_row_is_not_the_state_of_the_room_it_reads(world):
    world.room(1, 11, "working")
    world.now_rows.append({"cid": LIVE[0][:8], "state": "needs", "review_of": "x"})
    world.ic.icon_sweep()
    assert world.tg.edits() == [("editForumTopic", CHAT, 11, "id-bolt")]


def test_only_the_rigs_own_topics_of_live_rooms_are_touched(world):
    world.room(1, 11, "working")
    world.room(2, 1, "working")                                       # General
    world.room(3, RIG[1], "working")                                  # the rig topic
    world.room(4, 14, "working")
    del world.bindings["%s:14" % CHAT]["topic_name"]                  # a topic a person made
    world.bindings["%s:16" % CHAT] = {"conversation_id": "gone0001-aaaa-4000-8000-000000000000", "topic_name": "dead room"}   # the canvas no longer lists it
    world.bindings["424242:17"] = {"conversation_id": LIVE[5], "topic_name": "private"}
    world.ic.icon_sweep()
    assert world.tg.edits() == [("editForumTopic", CHAT, 11, "id-bolt")]


def test_nothing_is_set_without_the_panels_states_or_the_allowed_set_or_with_telegram_off(world, monkeypatch):
    world.room(1, 11, "working")
    monkeypatch.setattr(world.ic, "icon_panel_json", lambda path, token=True: None)
    assert world.ic.icon_sweep()["set"] == 0
    monkeypatch.setattr(world.ic, "icon_panel_json", world._panel)
    world.tg.stickers = {}
    world.ic._SET.update(at=0.0, icons={})
    assert world.ic.icon_sweep()["set"] == 0
    world.tg.stickers = SET
    monkeypatch.setattr(world.ic._notify, "telegram_off", lambda: True)
    assert world.ic.icon_sweep()["set"] == 0 and world.tg.edits() == []


def test_a_pass_makes_at_most_pass_limit_edits_and_the_next_takes_the_rest(world):
    for n in range(1, 9):
        world.room(n, 20 + n, "working")
    first = world.ic.icon_sweep(limit=3)
    assert first["set"] == 3 and len(world.tg.edits()) == 3
    world.ic.icon_sweep(limit=3)
    world.ic.icon_sweep(limit=3)
    assert len(world.tg.edits()) == 8 and len({c[2] for c in world.tg.edits()}) == 8


def test_a_429_ends_the_pass_keeps_that_topic_for_later_and_the_next_pass_waits_retry_after(world):
    limited = {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 90}}
    world.tg.edit_answers = [{"ok": True}, limited, {"ok": True}]
    for n in range(1, 5):
        world.room(n, 20 + n, "working")
    before = time.time()
    done = world.ic.icon_tick()
    assert done["set"] == 1 and done["limited"] == 90 and len(world.tg.edits()) == 2
    assert world.ic._ICON_DUE[0] >= before + 91
    world.tg.calls.clear()
    assert world.ic.icon_tick() is None and world.tg.calls == []
    world.ic._ICON_DUE[0] = 0.0
    world.ic.icon_sweep()
    assert len(world.tg.edits()) == 3 and {c[2] for c in world.tg.edits()} == {22, 23, 24}, "the limited topic and the rest go on; the first is not edited again"


def test_a_topic_telegram_refuses_is_not_asked_again_for_an_hour(world):
    world.tg.edit_answers = [{"ok": False, "error_code": 400, "description": "Bad Request: not enough rights"}]
    world.room(1, 11, "working")
    world.ic.icon_sweep()
    world.ic.icon_sweep()
    assert len(world.tg.edits()) == 1
