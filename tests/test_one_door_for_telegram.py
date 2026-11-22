"""One door for Telegram, stages 1 and 2 (docs/research/2026-10-11-one-door-for-telegram.md).

`bridge.tg()` is the one place a message of the rig goes out: it refuses a send into a forum chat that names no topic
(that is its General), reopens or replaces a closed or deleted topic for every send method - files included - and writes
where a send went beside its notice row. About-the-rig messages go to the rig topic, `rig:topic` in the task registry.
The real `tg()` is under test here (conftest's `load_bridge` replaces it with a stub), with `requests.post` faked.
"""
import json
import os
import sys
import threading
import time
import types

import pytest

import conftest

CHAT = -1001234


def _real_bridge(tmp_path):
    state = tmp_path / "bridge-state"
    state.mkdir(exist_ok=True)
    return conftest._load_module_from_path(conftest.BRIDGE_PATH, "bridge", {
        "STATE_PATH": str(state / "state.json"), "RIG_GOAL_DIR": str(state / "run-snapshots"),
        "TG_BOT_TOKEN": "test-token", "TG_ALLOWED_CHATS": str(CHAT), "SK_MCP_URL": ""})


class Post:
    """A fake `requests.post`: answers in order (the last one repeats) and remembers every call."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, json=None, data=None, files=None, timeout=None):
        body = dict(json if json is not None else data)
        seen = {field: (name, handle.read()) for field, (name, handle) in (files or {}).items()}
        self.calls.append((url.rsplit("/", 1)[1], body, seen))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return types.SimpleNamespace(json=lambda: answer)

    def methods(self):
        return [call[0] for call in self.calls]


OK = {"ok": True, "result": {"message_id": 5}}
DEAD = {"ok": False, "error_code": 400, "description": "Bad Request: message thread not found"}
CLOSED = {"ok": False, "error_code": 400, "description": "Bad Request: TOPIC_CLOSED"}


@pytest.fixture
def door(tmp_path, monkeypatch):
    module = _real_bridge(tmp_path)
    module.is_forum = lambda chat: str(chat).startswith("-")
    module._tg_pace = lambda chat: None
    module.notify = sys.modules["rigcore.notify"]
    monkeypatch.setattr(module.time, "sleep", lambda s: None)

    def install(*answers):
        post = Post(*answers)
        monkeypatch.setattr(module.requests, "post", post)
        return post
    module.install = install
    return module


def _where(module, outcome):
    """The lines that say where a send ended up (they carry `chat`), for one outcome."""
    return [r for r in _rows(module) if r.get("telegram") == outcome and "chat" in r]


def _rows(module):
    try:
        with open(module.GATE_NOTICES, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    except OSError:
        return []


# ---------------------------------------------------------------------- a forum's General is not a destination

def test_a_send_with_no_topic_into_a_forum_is_refused_and_recorded(door):
    post = door.install(OK)
    got = door.tg("sendMessage", chat_id=CHAT, text="room said something")
    assert got["no_topic"] and not got["ok"] and post.calls == []
    row = _where(door, "no-topic")
    assert len(row) == 1 and str(row[0]["chat"]) == str(CHAT) and row[0].get("thread") is None


def test_the_same_refusal_is_not_written_again_inside_ten_minutes(door):
    door.install(OK)
    for _ in range(5):
        door.tg("sendMessage", chat_id=CHAT, text="again")
    assert len(_where(door, "no-topic")) == 1


def test_a_thread_a_private_chat_the_owners_own_reply_and_general_on_purpose_go_through(door):
    post = door.install(OK)
    assert door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="in a topic")["ok"]
    assert door.tg("sendMessage", chat_id=42, text="private chat has no threads")["ok"]
    assert door.tg("sendMessage", chat_id=CHAT, general=True, text="meant for General")["ok"]
    door._GATE["reply"] = threading.get_ident()          # the telegram loop answering a person who wrote in General
    try:
        assert door.tg("sendMessage", chat_id=CHAT, text="reply")["ok"]
    finally:
        door._GATE["reply"] = None
    assert post.methods() == ["sendMessage"] * 4


def test_thread_is_the_one_way_to_name_a_topic_and_reaches_telegram_as_the_topic_field(door):
    post = door.install(OK)
    assert door.tg("sendMessage", chat_id=CHAT, thread="7", text="in a topic")["ok"]
    assert door.tg("sendMessage", chat_id=CHAT, thread=None, general=True, text="no topic named")["ok"]
    assert post.calls[0][1]["message_thread_id"] == 7 and "thread" not in post.calls[0][1]
    assert "message_thread_id" not in post.calls[1][1]


def test_a_chat_that_is_not_a_forum_needs_no_thread(door):
    door.is_forum = lambda chat: False
    post = door.install(OK)
    assert door.tg("sendMessage", chat_id=CHAT, text="plain group")["ok"] and post.methods() == ["sendMessage"]


def test_the_forum_answer_is_asked_once_an_hour_not_per_send(tmp_path, monkeypatch):
    module = _real_bridge(tmp_path)
    asked = []
    module.tg = lambda method, **kw: (asked.append(method) or {"ok": True, "result": {"is_forum": True}})
    assert module.is_forum(CHAT) and module.is_forum(CHAT) and module.is_forum(CHAT)
    assert asked == ["getChat"]


# ---------------------------------------------------------------------- a closed or deleted topic

def test_a_dead_topic_is_replaced_and_the_message_arrives_there(door):
    post = door.install(DEAD, OK)
    door.revive_topic = lambda chat, thread: 777
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="hi")
    assert got["ok"] and [c[1].get("message_thread_id") for c in post.calls] == [7, 777]
    # the next message aimed at the old thread follows the topic without asking again
    door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="and again")
    assert post.calls[-1][1]["message_thread_id"] == 777


def test_a_dead_topic_with_nothing_to_revive_fails_visibly_not_into_general(door):
    post = door.install(DEAD)
    door.revive_topic = lambda chat, thread: None
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="hi")
    assert not got["ok"] and post.methods() == ["sendMessage"]
    assert _where(door, "failed")


def test_a_closed_topic_is_reopened_for_a_room_that_is_talking(door):
    post = door.install(CLOSED, OK, OK)
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="relay")
    assert got["ok"] and post.methods() == ["sendMessage", "reopenForumTopic", "sendMessage"]


def test_a_closed_topic_is_not_reopened_for_info_chatter(door, monkeypatch):
    post = door.install(CLOSED, OK)
    monkeypatch.setattr(door.notify, "gate_caller", lambda: ("rooms", "say_conv"))    # the bridge's own mirrored chatter
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="the card already says this")
    assert got["closed"] and not got["ok"] and post.methods() == ["sendMessage"]
    assert _where(door, "closed")


def test_a_closed_topic_that_cannot_be_reopened_is_reported_not_retried(door):
    post = door.install(CLOSED, {"ok": False, "description": "not enough rights"})
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="relay")
    assert got["closed"] and post.methods() == ["sendMessage", "reopenForumTopic"]


# ---------------------------------------------------------------------- files go through the same door

def test_a_document_into_a_deleted_topic_arrives_in_the_revived_one(door, tmp_path):
    path = tmp_path / "diff.patch"
    path.write_bytes(b"--- a\n+++ b\n")
    post = door.install(DEAD, OK)
    door.revive_topic = lambda chat, thread: 777
    assert door.send_document(CHAT, str(path), "a diff", 7) is True
    first, second = post.calls
    assert first[0] == second[0] == "sendDocument"
    assert second[1]["message_thread_id"] == 777
    assert first[2]["document"] == second[2]["document"] == ("diff.patch", b"--- a\n+++ b\n")     # reopened, not a spent handle


def test_a_photo_with_no_topic_in_a_forum_is_refused_and_not_resent_as_a_document(door, tmp_path):
    path = tmp_path / "shot.png"
    path.write_bytes(b"\x89PNG")
    post = door.install(OK)
    assert door.send_file_to_chat(CHAT, str(path), "shot", None) is False
    assert post.calls == []


def test_a_screenshot_from_memory_and_a_rich_table_use_the_same_door(door):
    import base64
    post = door.install(OK)
    door.send_photo(CHAT, base64.b64encode(b"png-bytes").decode(), "cap", 9)
    assert door.send_rich_table(CHAT, [["a", "b"], ["1", "2"]], 9) is True
    assert post.methods() == ["sendPhoto", "sendRichMessage"]
    assert post.calls[0][2]["photo"][1] == b"png-bytes" and post.calls[1][1]["message_thread_id"] == 9
    assert door.send_rich_table(CHAT, [["a"], ["1"]], None) is False                   # no topic in a forum: refused


# ---------------------------------------------------------------------- receipts

def test_a_gated_notice_gets_where_it_went_in_its_row(door, monkeypatch):
    monkeypatch.setattr(door.notify, "gate_caller", lambda: ("reviews", "send_verdict"))
    door.install({"ok": True, "result": {"message_id": 91}})
    door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="a notice about a review")
    last = _rows(door)[-1]
    assert last["telegram"] == "sent" and last["message_id"] == 91 and str(last["thread"]) == "7" and str(last["chat"]) == str(CHAT)


def test_a_relay_that_arrives_leaves_no_row(door):
    door.install(OK)
    door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="relay")
    assert _rows(door) == []


# ---------------------------------------------------------------------- the rig topic

@pytest.fixture
def forum(tmp_path):
    module, router = conftest.load_bridge(tmp_path, env={"TG_ALLOWED_CHATS": str(CHAT)})
    made = []

    def create_topic(chat, name):
        made.append(name)
        return 500 + len(made)
    module.is_forum = lambda chat: True
    module.can_manage_topics = lambda chat: True
    module.create_topic = create_topic
    module.gate_quiet = lambda: (False, "")
    module.tags_recall = lambda cid: {}
    sent = []
    module.tg = lambda method, **kw: (sent.append((method, kw)) or {"ok": True, "result": {"message_id": 1}})
    return module, made, sent


def test_the_rig_topic_is_made_once_under_concurrency_and_registered(forum):
    module, made, _sent = forum
    out = []
    threads = [threading.Thread(target=lambda: out.append(module.gate_destination())) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert made == ["rig"] and set(out) == {(CHAT, 501)}
    topics = sys.modules["rigcore.topics"]
    assert topics.topic_canonical("rig:topic") == (CHAT, 501)


def test_about_the_rig_goes_to_the_rig_topic_never_the_bare_chat(forum):
    module, _made, sent = forum
    module.say_all("a guard has something to say")
    (method, kw), = [s for s in sent if s[0] == "sendMessage"]
    assert kw["chat_id"] == CHAT and kw["thread"] == 501


def test_a_notify_chat_that_is_a_forum_with_no_thread_means_the_rig_topic_there(forum):
    module, made, _sent = forum
    reg = conftest.registry()
    reg.write({"notify_chat": str(CHAT)}, "test")
    assert module.gate_destination() == (CHAT, 501) and made == ["rig"]
    reg.write({"notify_chat": "%d:77" % CHAT}, "test")                      # an explicit topic is respected
    assert module.gate_destination() == (CHAT, 77)


def test_a_chat_with_no_topics_has_no_rig_topic_and_needs_none(forum):
    module, made, _sent = forum
    module.is_forum = lambda chat: False
    assert module.gate_destination() == (CHAT, None) and made == []


def test_when_the_topic_cannot_be_made_the_destination_has_no_thread_and_is_not_asked_again(forum):
    module, _made, _sent = forum
    module.can_manage_topics = lambda chat: False
    assert module.gate_destination() == (CHAT, None)
    module.can_manage_topics = lambda chat: pytest.fail("asked again inside ten minutes")
    assert module.gate_destination() == (CHAT, None)


def test_a_conversation_with_no_task_speaks_in_the_rig_topic_named_by_its_id(forum):
    module, made, sent = forum
    assert module.conv_target("fbe41d35") == (CHAT, 501) and made == ["rig"]
    module.say_conv("fbe41d35", "hello")
    texts = [kw["text"] for method, kw in sent if method == "sendMessage"]
    assert texts and texts[-1].startswith("[fbe41d35] ")


def test_an_exception_while_resolving_is_a_failure_not_a_silent_general(forum, monkeypatch):
    module, _made, sent = forum
    import rigcore.notify as notify
    monkeypatch.setattr(notify, "room_topic_target", lambda cid, row: (_ for _ in ()).throw(RuntimeError("boom")))
    assert module.conv_target("aaaaaaaa") == (None, None)
    assert module.say_conv("aaaaaaaa", "x") is False and not [s for s in sent if s[0] == "sendMessage"]


def test_the_rig_topic_is_not_a_place_to_start_work(forum):
    module, made, _sent = forum
    module.gate_destination()
    assert module.ensure_topic(CHAT, 501, "a new task") != 501 and len(made) == 2          # made a topic, as General would


def test_a_dead_rig_topic_is_made_anew_and_the_message_follows(door):
    door.is_forum = lambda chat: True
    door.can_manage_topics = lambda chat: True
    made = []
    door.create_topic = lambda chat, name: (made.append(name) or 600 + len(made))
    first = door.gate_destination()
    post = door.install(DEAD, OK)
    got = door.tg("sendMessage", chat_id=first[0], message_thread_id=first[1], text="to the rig")
    assert got["ok"] and made == ["rig", "rig"] and post.calls[-1][1]["message_thread_id"] == 602


# ---------------------------------------------------------------------- stalls and files nobody claimed

def test_a_stall_for_a_room_with_no_topic_goes_to_the_rig_topic(forum):
    module, _made, sent = forum
    module.STATE["bindings"] = {}
    module.stall_say("fbe41d35", "it has not moved for an hour")
    (method, kw), = [s for s in sent if s[0] == "sendMessage"]
    assert kw["thread"] == 501 and kw["text"].startswith("[fbe41d35] ")


def test_an_unclaimed_outbox_file_goes_to_the_rig_topic(forum, tmp_path):
    module, _made, sent = forum
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    (outbox / "log.txt").write_text("hello")
    module.OUTBOX = str(outbox)
    given = []
    module.send_file_to_chat = lambda chat, path, caption, thread: (given.append((chat, thread)) or True)
    assert module.drain_outbox() == 1 and given == [(CHAT, 501)]


# ---------------------------------------------------------------------- the repo rule: nothing posts around the door

# Every file that still names api.telegram.org or message_thread_id outside the door, with how many LINES do. A later
# stage of the design deletes an entry and lowers a number; nothing may add one.
DOOR_ALLOWLIST = {
    "devtools-stacks/rig-core/rigcore/telegram/poller.py": (1, "the inbound read of a message's thread"),
    "devtools-stacks/rig-core/rigcore/telegram/callbacks.py": (1, "the inbound read of a button's thread"),
    "devtools-stacks/rig-core/rigcore/telegram/transport.py": (10, "the door itself (tg, _tg_post, its topic answers)"),
    "devtools-stacks/rig-core/rigcore/telegram/topics.py": (1, "create_topic reads the thread Telegram made"),
    "devtools-stacks/rig-core/rigcore/notify.py": (1, "the receipt reads the thread the door sent into"),
    "devtools-stacks/litellm/rig-notify": (3, "its own sender and forum check, for the hosts with no bridge (104, hypervisor, 105): stays; on 109 room and task notices already go through the bridge's spool"),
    "rig/state-backup-apphost.py": (3, "an installer embedding rig-notify (the same three lines); goes when rig-notify's own sender does"),
    "rig/topic-cleanup-20260929.py": (3, "a one-off run (2026-09-29) that deletes dead topics, not a sender; its output file is the input of rig/topic-merge-20261005.py and the proposed task cites it: kept as a record"),
}
SKIP_DIRS = {".git", ".claude", "docs", "tests", "node_modules", "__pycache__", ".scratch"}


def _door_users():
    found = {}
    root = conftest.REPO_ROOT
    for here, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if os.path.relpath(here, root).replace(os.sep, "/") == "rig":
            dirs[:] = [d for d in dirs if d != "applied"]     # applied one-off scripts, archived (rig/applied/INDEX.tsv): the hidden ones were skipped in rig/ before the move
        for name in names:
            if name.endswith(".md") or name == "log.md" or (os.path.basename(here) == "rig" and name.startswith(".")):
                continue
            path = os.path.join(here, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    lines = [line for line in fh if "api.telegram.org" in line or "message_thread_id" in line]
            except (OSError, UnicodeDecodeError):
                continue
            if lines:
                found[os.path.relpath(path, root).replace(os.sep, "/")] = len(lines)
    return found


def test_nothing_posts_to_telegram_or_sets_a_thread_outside_the_door():
    found = _door_users()
    stray = sorted(set(found) - set(DOOR_ALLOWLIST))
    assert not stray, ("%s names api.telegram.org or message_thread_id but is not on the door allowlist: send through "
                       "bridge.tg() / rigcore.notify, or - for a script that cannot - add it WITH a stage that removes it" % stray)
    grown = {path: (n, DOOR_ALLOWLIST[path][0]) for path, n in found.items() if n > DOOR_ALLOWLIST[path][0]}
    assert not grown, "more lines name api.telegram.org or message_thread_id than the allowlist allows (now, cap): %s" % grown
    gone = sorted(set(DOOR_ALLOWLIST) - set(found))
    assert not gone, "%s no longer name either - delete the allowlist entry (that is the point of the list)" % gone
    shrunk = {path: (n, DOOR_ALLOWLIST[path][0]) for path, n in found.items() if n < DOOR_ALLOWLIST[path][0]}
    assert not shrunk, "fewer lines than the allowlist says - lower the cap so the list only ever shrinks (now, cap): %s" % shrunk


# ---------------------------------------------------------------------- rig-notify on every host

NOTIFY_PATH = conftest.REPO_ROOT + "/devtools-stacks/litellm/rig-notify"
GROUP = "-1009"


def _rig_notify(tmp_path, monkeypatch, settings=None, forum=True, hushed=False):
    """(module, [(chat, text)]) with the Telegram send replaced and the forum question answered."""
    (tmp_path / "settings.json").write_text(json.dumps(settings or {}))
    mod = conftest._load_module_from_path(NOTIFY_PATH, "rig_notify", {
        "RIG_NOTIFY_STATE_DIR": str(tmp_path), "RIG_NOTIFY_NOTICES": str(tmp_path / "notices.jsonl"),
        "RIG_NOTIFY_CONF": str(tmp_path / "none"), "RIG_NOTIFY_SETTINGS": str(tmp_path / "settings.json"),
        "RIG_NOTIFY_PACE": "0",
        # the host's own bridge spool holds real outcomes, with real chat ids, and main() copies them into the notices file
        "RIG_NOTIFY_SPOOL": str(tmp_path / "bridge" / "notify-spool")})
    sent = []
    monkeypatch.setattr(mod, "env_value", lambda name: {"TG_BOT_TOKEN": "t", "TG_ALLOWED_CHATS": GROUP}.get(name, ""))
    monkeypatch.setattr(mod, "send", lambda token, chat, text, markdown=False: (sent.append((chat, text)) or ""))
    monkeypatch.setattr(mod, "is_forum", lambda token, chat: forum)
    monkeypatch.setattr(mod, "quiet_status", lambda settings=None, now=None: (hushed, "test window"))
    return mod, sent


def _tell(mod, monkeypatch, text, kind="k"):
    monkeypatch.setattr(sys, "argv", ["rig-notify", "--quiet", "--source", "rig-storage-guard", "--kind", kind,
                                      "--severity", "warning", text])
    return mod.main()


def _notice_lines(tmp_path):
    return [json.loads(line) for line in (tmp_path / "notices.jsonl").read_text().splitlines() if line.strip()]


def test_a_forum_group_with_the_rig_topic_known_gets_the_notice_in_that_topic(tmp_path, monkeypatch):
    mod, sent = _rig_notify(tmp_path, monkeypatch, {"rig_topic": GROUP + ":55"})
    _tell(mod, monkeypatch, "disk is filling")
    assert sent == [(GROUP + ":55", "disk is filling")]
    done = [row for row in _notice_lines(tmp_path) if row.get("telegram") == "sent"][0]
    placed = done["chat"] == GROUP and done["thread"] == "55"
    assert placed, "the notice row names another chat or thread than the stub group's topic"     # never the values: a leak would print a real id


def test_before_the_rig_topic_exists_a_forum_notice_waits_and_goes_out_when_it_arrives(tmp_path, monkeypatch):
    mod, sent = _rig_notify(tmp_path, monkeypatch, {})
    assert _tell(mod, monkeypatch, "first, before the topic") == 0
    assert sent == [] and len(json.loads((tmp_path / "queue.json").read_text())) == 1
    assert [row for row in _notice_lines(tmp_path) if row.get("telegram") == "queued"]
    (tmp_path / "settings.json").write_text(json.dumps({"rig_topic": GROUP + ":55"}))     # the carrier brought it
    _tell(mod, monkeypatch, "second, after", kind="k2")
    assert [chat for chat, _text in sent] == [GROUP + ":55", GROUP + ":55"]
    assert "first, before the topic" in sent[0][1] and sent[1][1] == "second, after"
    assert json.loads((tmp_path / "queue.json").read_text()) == []


def test_a_group_with_no_topics_is_sent_to_bare_as_before(tmp_path, monkeypatch):
    mod, sent = _rig_notify(tmp_path, monkeypatch, {}, forum=False)
    _tell(mod, monkeypatch, "plain group")
    assert sent == [(GROUP, "plain group")]


def test_a_thread_less_notify_chat_that_is_the_rig_topics_chat_means_the_rig_topic(tmp_path, monkeypatch):
    mod, sent = _rig_notify(tmp_path, monkeypatch, {"notify_chat": GROUP, "rig_topic": GROUP + ":55"})
    _tell(mod, monkeypatch, "owner picked the group")
    assert sent == [(GROUP + ":55", "owner picked the group")]
    mod, sent = _rig_notify(tmp_path, monkeypatch, {"notify_chat": GROUP + ":77", "rig_topic": GROUP + ":55"})
    _tell(mod, monkeypatch, "owner picked a topic", kind="k2")
    assert sent == [(GROUP + ":77", "owner picked a topic")]


def test_the_held_queue_is_capped_and_the_overflow_is_one_line_that_says_how_many(tmp_path, monkeypatch):
    mod, _sent = _rig_notify(tmp_path, monkeypatch, {})
    for number in range(mod.QUEUE_MAX + 30):
        mod.queue_add("held %d" % number, "")
    items = json.loads((tmp_path / "queue.json").read_text())
    assert len(items) == mod.QUEUE_MAX
    assert items[0]["dropped"] > 0 and "dropped" in items[0]["text"] and items[-1]["text"] == "held %d" % (mod.QUEUE_MAX + 29)
    assert sum(item.get("dropped") or 1 for item in items) == mod.QUEUE_MAX + 30           # nothing vanished uncounted


# ---------------------------------------------------------------------- the panel carries the rig topic into the settings

def test_the_panel_copies_the_bridges_rig_topic_into_the_settings(tmp_path):
    panel = conftest.load_review_server(tmp_path)
    topics = sys.modules["rigcore.topics"]
    assert panel.rig_topic_sync() == ""                                           # nothing made yet: nothing to carry
    topics.topic_adopt(topics.RIG_KEY, CHAT, 55, name="rig", snap=panel.SNAP_DIR)
    assert panel.rig_topic_sync() == "%d:55" % CHAT
    assert conftest.registry().get("rig_topic") == "%d:55" % CHAT
    assert panel.rig_topic_sync() == "%d:55" % CHAT                               # idempotent


# ---------------------------------------------------------------------- stages 3 and 4: a room's notice reaches its topic, once

def _spool_notify(tmp_path, monkeypatch, bridge=True, **kw):
    """rig-notify as on 109 (`bridge`: the bridge's state directory exists, so the spool is there) or as on 104."""
    if bridge:
        (tmp_path / "bridge").mkdir(exist_ok=True)
    monkeypatch.setenv("RIG_NOTIFY_SPOOL", str(tmp_path / "bridge" / "notify-spool"))
    return _rig_notify(tmp_path, monkeypatch, {"rig_topic": GROUP + ":55"}, **kw)


def _tell_about(mod, monkeypatch, text, *flags, kind=None, severity="warning"):
    argv = ["rig-notify", "--quiet", "--source", "room-outcome-audit", "--severity", severity] + list(flags)
    argv += ["--kind", kind] if kind else []
    monkeypatch.setattr(sys, "argv", argv + [text])
    return mod.main()


def _spooled(tmp_path):
    folder = tmp_path / "bridge" / "notify-spool"
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))] if folder.exists() else []


def test_a_room_notice_on_109_is_left_for_the_bridge_not_posted(tmp_path, monkeypatch):
    mod, sent = _spool_notify(tmp_path, monkeypatch)
    assert _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000", kind="stranded") == 0
    assert sent == []
    (notice,) = _spooled(tmp_path)
    assert notice["dest"] == {"scope": "room", "id": "abcd1234-0000"} and notice["text"] == "room abcd1234 is stranded"
    assert notice["kind"] == "stranded" and notice["severity"] == "warning" and notice["id"]
    assert (tmp_path / "bridge" / "notify-spool").stat().st_mode & 0o777 == 0o755
    done = [row for row in _notice_lines(tmp_path) if row.get("telegram") == "spooled"]
    assert done and done[0]["id"] == notice["id"]


def test_a_host_without_the_bridge_says_a_room_or_task_notice_in_the_rig_topic_named_by_its_subject(tmp_path, monkeypatch):
    mod, sent = _spool_notify(tmp_path, monkeypatch, bridge=False)
    _tell_about(mod, monkeypatch, "scout needs a person", "--task", "pie-js-25-the-desktop-e2e-suite")
    _tell_about(mod, monkeypatch, "a room stopped", "--room", "abcd1234-0000")
    assert sent == [(GROUP + ":55", "[pie-js-25-the-desktop-e2e-suite] scout needs a person"),
                    (GROUP + ":55", "[abcd1234] a room stopped")]
    assert not (tmp_path / "bridge").exists()


def test_a_repeat_inside_a_day_is_counted_not_sent(tmp_path, monkeypatch):
    mod, sent = _spool_notify(tmp_path, monkeypatch)
    for minutes in (10, 25, 40):
        _tell_about(mod, monkeypatch, "room abcd1234 ran %d min on review" % minutes, "--room", "abcd1234-0000")
    assert len(_spooled(tmp_path)) == 1
    (row,) = [r for r in _notice_lines(tmp_path) if "text" in r]
    assert row["repeats"] == 3 and row["last_at"] >= row["at"]
    # not folded: the same words about ANOTHER room, other words about the same room, and an urgent call
    _tell_about(mod, monkeypatch, "room abcd1234 ran 10 min on review", "--room", "ffff5678-0000")
    _tell_about(mod, monkeypatch, "room abcd1234 finished with nothing", "--room", "abcd1234-0000")
    _tell_about(mod, monkeypatch, "room abcd1234 ran 10 min on review", "--room", "abcd1234-0000", "--urgent")
    assert len(_spooled(tmp_path)) == 4


def test_a_forum_repeat_is_folded_before_it_can_wait_in_the_queue(tmp_path, monkeypatch):
    mod, sent = _rig_notify(tmp_path, monkeypatch, {})                        # no rig topic yet: the first one waits
    _tell(mod, monkeypatch, "disk is filling", kind="disk")
    _tell(mod, monkeypatch, "disk is filling", kind="disk")
    assert sent == [] and len(json.loads((tmp_path / "queue.json").read_text())) == 1


def test_a_repeat_a_day_after_the_first_is_told_again(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    row = [r for r in _notice_lines(tmp_path) if "text" in r][0]
    row["at"] = row["last_at"] = time.time() - 25 * 3600
    (tmp_path / "notices.jsonl").write_text(json.dumps(row) + "\n")
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    assert len(_spooled(tmp_path)) == 2


def test_a_problem_that_repeats_every_few_minutes_is_told_again_a_day_after_its_first_not_its_last(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    row = [r for r in _notice_lines(tmp_path) if "text" in r][0]
    row["at"], row["last_at"] = time.time() - 25 * 3600, time.time() - 60          # first a day ago, last a minute ago
    (tmp_path / "notices.jsonl").write_text(json.dumps(row) + "\n")
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    assert len(_spooled(tmp_path)) == 2


def test_a_notice_nobody_heard_is_not_folded_into(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    (notice,) = _spooled(tmp_path)
    folder = tmp_path / "bridge" / "notify-spool"
    (folder / "outcomes.jsonl").write_text(json.dumps({"id": notice["id"], "outcome": "no-topic", "at": time.time(),
                                                       "detail": "refused"}) + "\n")
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")          # the retry
    assert len(_spooled(tmp_path)) == 2
    row = [r for r in _notice_lines(tmp_path) if r.get("id") == notice["id"] and r.get("telegram") == "no-topic"]
    assert row, "the bridge's outcome reached the notice's own row"


def test_the_bridges_outcome_lines_are_copied_onto_the_rows_once(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    (notice,) = _spooled(tmp_path)
    line = {"id": notice["id"], "outcome": "sent", "chat": int(GROUP), "thread": 77, "message_id": 9, "at": time.time()}
    (tmp_path / "bridge" / "notify-spool" / "outcomes.jsonl").write_text(json.dumps(line) + "\n")
    for _ in range(2):
        monkeypatch.setattr(sys, "argv", ["rig-notify", "--flush"])
        mod.main()
    told = [r for r in _notice_lines(tmp_path) if r.get("id") == notice["id"] and r.get("telegram") == "sent"]
    assert len(told) == 1 and told[0]["thread"] == 77 and told[0]["message_ids"] == [9]


def test_the_spool_is_bounded_and_the_overflow_is_one_line_per_destination(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    for number in range(mod.SPOOL_FILES + 30):
        _tell_about(mod, monkeypatch, "word%s about the room" % ("x" * number), "--room", "abcd1234-0000")
    files = _spooled(tmp_path)
    assert len(files) <= mod.SPOOL_FILES
    (dropped,) = [f for f in files if f.get("dropped")]
    assert dropped["dest"]["id"] == "abcd1234-0000" and "dropped" in dropped["text"]
    assert sum(f.get("dropped") or 1 for f in files) == mod.SPOOL_FILES + 30           # nothing vanished uncounted


def test_a_critical_room_notice_goes_through_the_spool_and_keeps_its_hour(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch)
    _tell_about(mod, monkeypatch, "disk at 96%", "--room", "abcd1234-0000", kind="disk", severity="critical")
    _tell_about(mod, monkeypatch, "disk at 97%", "--room", "abcd1234-0000", kind="disk", severity="critical")
    assert len(_spooled(tmp_path)) == 1


def test_quiet_hours_hold_a_room_notice_with_its_label(tmp_path, monkeypatch):
    mod, _sent = _spool_notify(tmp_path, monkeypatch, hushed=True)
    _tell_about(mod, monkeypatch, "room abcd1234 is stranded", "--room", "abcd1234-0000")
    assert _spooled(tmp_path) == []
    assert json.loads((tmp_path / "queue.json").read_text())[0]["text"] == "[abcd1234] room abcd1234 is stranded"


# ---------------------------------------------------------------------- the bridge's side of the spool

def _leave(folder, name, text, scope="room", ident="fbe41d35", at=None, severity="warning", nid="nid-1"):
    folder.mkdir(exist_ok=True)
    (folder / (name + ".json")).write_text(json.dumps({"id": nid, "text": text, "dest": {"scope": scope, "id": ident},
                                                        "kind": "k", "severity": severity, "at": at or time.time()}))


def _outcomes(folder):
    path = folder / "outcomes.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_a_spooled_task_notice_is_said_in_the_tasks_topic_and_its_outcome_recorded(forum, tmp_path):
    module, _made, sent = forum
    sys.modules["rigcore.topics"].topic_adopt("pie-js-25-the-desktop", CHAT, 77, name="pie")
    folder = tmp_path / "spool"
    _leave(folder, "001", "scout needs a person", scope="task", ident="pie-js-25-the-desktop")
    assert module._rigcore_notify.drain_spool(str(folder)) == 1
    (method, kw), = [s for s in sent if s[0] == "sendMessage"]
    assert kw["chat_id"] == CHAT and kw["thread"] == 77 and "scout needs a person" in kw["text"]
    assert not kw["text"].startswith("[")                                  # in its own topic: no label
    (done,) = _outcomes(folder)
    assert done["id"] == "nid-1" and done["outcome"] == "sent" and done["thread"] == 77 and done["message_id"] == 1
    assert not list(folder.glob("*.json")), "the file is settled once its outcome is written"


def test_a_spooled_room_notice_with_no_task_topic_goes_to_the_rig_topic_named_by_its_id(forum, tmp_path):
    module, _made, sent = forum
    folder = tmp_path / "spool"
    _leave(folder, "001", "it stalled")
    module._rigcore_notify.drain_spool(str(folder))
    (method, kw), = [s for s in sent if s[0] == "sendMessage"]
    assert kw["thread"] == 501 and kw["text"].startswith("[fbe41d35] ")


def test_a_refused_spooled_notice_is_retried_for_an_hour_then_given_up_and_said(forum, tmp_path):
    module, _made, sent = forum
    notify = module._rigcore_notify
    module.tg = lambda method, **kw: (sent.append((method, kw)) or {"ok": False, "no_topic": True, "description": "no topic"})
    folder = tmp_path / "spool"
    _leave(folder, "001", "fresh refusal")
    assert notify.drain_spool(str(folder)) == 0 and _outcomes(folder) == [] and len(list(folder.glob("*.json"))) == 1
    notify._SPOOL_TRIED.clear()
    _leave(folder, "002", "an old one", at=time.time() - 2 * 3600, nid="nid-2")
    (folder / "001.json").unlink()
    assert notify.drain_spool(str(folder)) == 1
    (done,) = _outcomes(folder)
    assert done["id"] == "nid-2" and done["outcome"] == "no-topic"
    assert [kw["text"] for m, kw in sent if "given up" in str(kw.get("text"))], "the rig topic is told"


def test_the_spool_pass_says_at_most_ten_files(forum, tmp_path):
    module, _made, sent = forum
    folder = tmp_path / "spool"
    for number in range(14):
        _leave(folder, "%03d" % number, "notice %d" % number, nid="n%d" % number)
    assert module._rigcore_notify.drain_spool(str(folder)) == 10
    assert len(list(folder.glob("*.json"))) == 4


def test_info_chatter_from_a_script_does_not_reopen_a_closed_topic_but_a_warning_does(door):
    sys.modules["rigcore.topics"].topic_adopt("closed-task", CHAT, 7, name="t")
    notify = door.notify
    post = door.install(CLOSED)
    got = notify.spool_say({"dest": {"scope": "task", "id": "closed-task"}, "text": "the card says this", "severity": "info"})
    assert got["outcome"] == "closed" and "reopenForumTopic" not in post.methods()
    post = door.install(CLOSED, OK, OK)
    got = notify.spool_say({"dest": {"scope": "task", "id": "closed-task"}, "text": "a real warning", "severity": "warning"})
    assert got["outcome"] == "sent" and "reopenForumTopic" in post.methods()


# ---------------------------------------------------------------------- stage 2: the settings page's test message uses rig-notify

def test_the_panel_test_message_goes_through_rig_notify_and_reports_its_answer(monkeypatch):
    import rigcore.panel.settings as mod
    seen = {}

    def run(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]
        return types.SimpleNamespace(stdout=json.dumps({"telegram": "sent", "message_ids": [9]}) + "\n", returncode=0)
    monkeypatch.setattr(mod.subprocess, "run", run)
    legacy = types.SimpleNamespace(env_get=lambda path, name: "t0k" if name == "TG_BOT_TOKEN" else "", BRIDGE_ENV="/x/.env",
                                   note_action=lambda *a, **k: None)
    monkeypatch.setattr(mod, "_legacy_panel", legacy)
    answer, status = mod.messenger_test({"chat": "-100:5"})
    assert status == 200 and answer["ok"] and "message 9" in answer["said"]
    assert seen["argv"][0] == mod.NOTIFY_BIN and "--self-test" in seen["argv"] and "-100:5" in seen["argv"]
    assert seen["env"]["LITELLM_ENV"] == legacy.BRIDGE_ENV

    monkeypatch.setattr(mod.subprocess, "run", lambda argv, **kw: types.SimpleNamespace(
        stdout=json.dumps({"telegram": "failed", "detail": "HTTP 403 forbidden t0k"}), returncode=3))
    answer, status = mod.messenger_test({"chat": "-100:5"})
    assert not answer["ok"] and "t0k" not in answer["error"] and "forbidden" in answer["error"]
