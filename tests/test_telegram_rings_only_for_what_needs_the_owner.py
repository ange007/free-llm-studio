"""Telegram rings only for what needs the owner (owner, 2026-10-20): a card that asks for a decision and a real failure make a
sound; how a room is getting on goes to its topic without one (and stays on the panel); an empty message is not sent; a repeat
is one message that says how many times. The rules are ONE table, `rigcore.common.noticerules.RULES`; a kind that is not in it
is silent.

Measured before (bridge log, 2026-10-18 12:43 - 10-19 22:17, 1.4 days): 422 Telegram sends, every one with a sound -
card_note 199, send_card 101, say_conv 97, announce_orphans 12, nudge_budget 6, report_finished 3...

Pure rules first; then the real `tg()` / `notice_gate` with `requests.post` faked (the `door` of test_one_door_for_telegram).
"""
import json
import os
import re
import sys

import pytest

import conftest
from test_one_door_for_telegram import CHAT, OK, Post, _real_bridge, _rows  # noqa: F401  (fixtures and fakes the real door is tested with)

import rigcore.common.noticerules as rules

SOUND, SILENT = rules.SOUND, rules.SILENT
HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")


# ---------------------------------------------------------------------- the table: every kind lands in sound, silent or dropped

def landing(key, text="something happened", keyboard=False, severity=""):
    v = rules.notice_verdict(key, text, keyboard=keyboard, severity=severity)
    return "dropped" if v.drop else v.ring


# what asks the owner for a decision, and what is a failure he must hear about
SOUND_KINDS = ("send_card:merge", "send_card:verdict", "say_conflict_card", "offer_confirmation", "offer_asked", "offer_answer",
               "push_secrets", "budget_watch")


@pytest.mark.parametrize("key", SOUND_KINDS)
def test_what_needs_the_owner_rings(key):
    assert landing(key) == SOUND


def test_every_speaker_the_gate_knows_is_silent_unless_it_is_in_the_sound_list():
    import rigcore.notify as notify
    speakers = set(notify.GATE_REVIEWS) | set(notify.GATE_ROOMS) | set(notify.GATE_OTHER) | {"nudge_budget", "nudge_stale_build",
                                                                                          "nudge_repeated_tests", "goal-watch"}
    for speaker in sorted(speakers):
        want = SOUND if speaker in SOUND_KINDS else SILENT
        assert landing(speaker) == want, speaker


@pytest.mark.parametrize("key", ("card_note", "say_conv", "send_card", "send_card:automerge", "announce_orphans", "nudge_budget",
                                 "maybe_auto_handover", "report_finished", "report_finished:failed", "rereading", "say_outcome"))
def test_the_progress_of_a_room_is_silent(key):
    assert landing(key) == SILENT


def test_a_card_that_asks_nothing_does_not_ring_but_the_card_that_asks_does():
    assert landing("send_card:automerge") == SILENT          # "conditions passed, merging at 12:40 - stop?": the owner may stop it, nothing is asked
    assert landing("send_card:merge") == SOUND
    assert landing("send_card:verdict") == SOUND
    assert landing("send_card:something-new") == SILENT      # a card kind nobody marked as a decision


def test_a_kind_that_is_not_in_the_table_is_silent():
    assert landing("a_guard_written_next_year") == SILENT
    assert landing("") == SILENT and landing(None) == SILENT


def test_another_hosts_critical_or_urgent_notice_rings_whatever_its_key():
    assert landing("unit-failed:x", severity="critical") == SOUND
    assert landing("unit-failed:x", severity="urgent") == SOUND
    assert landing("unit-failed:x", severity="warning") == SILENT
    assert landing("unit-failed:x", severity="") == SILENT


# ---------------------------------------------------------------------- empty is not sent

@pytest.mark.parametrize("text", ("Передала в задачу 0 зауважень із рев'ю - вона за них узялась.", "0 findings", "Знайшов 0 знахідок.",
                                  "  ", "", "()", "Нічого повідомляти."))
def test_an_empty_message_is_dropped(text):
    assert landing("say_conv", text) == "dropped"
    assert landing("card_note", text) == "dropped"


@pytest.mark.parametrize("text", ("Передала в задачу 3 зауважень із рев'ю - вона за них узялась.", "Передала 10 зауважень",
                                  "(a file)", "Кімната скінчила: 0 коммітів, але робота лежала в дереві"))
def test_a_message_with_something_to_say_is_not_dropped(text):
    assert landing("say_conv", text) == SILENT


def test_a_long_message_that_mentions_a_zero_in_passing_is_not_taken_for_empty():
    text = "Перевірка злиття: " + "рядок про гілку і прогін. " * 12 + "Рев'ю: 0 зауважень."
    assert len(text) > rules.EMPTY_MAX_CHARS and landing("card_note", text) == SILENT


def test_a_decision_is_never_dropped_for_a_zero_in_its_text():
    assert landing("send_card:verdict", "рев'ю приймає, 0 зауважень") == SOUND            # it rings: nobody drops a decision
    assert landing("say_conv", "0 зауважень", keyboard=True) == SILENT                    # buttons: somebody asked for them


# ---------------------------------------------------------------------- repeats merge

def test_the_same_progress_repeated_in_a_topic_folds_into_the_first_and_counts():
    merger = rules.Merger(clock=lambda: 1000.0)
    key = rules.merge_key("card_note", "text", CHAT, 7, "abc")
    assert merger.repeat(key, 3600) == 1                       # nothing sent yet: send it
    merger.remember(key, chat_id=CHAT, message_id=5, text="note")
    assert merger.repeat(key, 3600) == 2 and merger.repeat(key, 3600) == 3
    assert merger.sent(key)["message_id"] == 5


def test_the_window_ends_and_the_message_is_said_again():
    now = [1000.0]
    merger = rules.Merger(clock=lambda: now[0])
    key = rules.merge_key("say_conv", "text", CHAT, 7, "abc")
    merger.remember(key, message_id=1, text="x")
    now[0] += 3601
    assert merger.repeat(key, 3600) == 1


def test_a_message_that_never_arrived_does_not_hide_its_retry():
    merger = rules.Merger()
    key = rules.merge_key("card_note", "text", CHAT, 7, "abc")
    assert merger.repeat(key, 3600) == 1 and merger.repeat(key, 3600) == 1          # nothing was remembered: both go out


def test_the_same_words_in_another_topic_are_not_a_repeat_and_orphans_fold_by_kind():
    a = rules.merge_key("card_note", "text", CHAT, 7, "abc")
    assert a != rules.merge_key("card_note", "text", CHAT, 8, "abc") and a != rules.merge_key("card_note", "text", CHAT, 7, "xyz")
    assert (rules.merge_key("announce_orphans", "kind", CHAT, 7, "one") == rules.merge_key("announce_orphans", "kind", CHAT, 7, "two"))
    assert rules.rule_for("announce_orphans")["merge_by"] == "kind" and rules.rule_for("announce_orphans")["merge_s"] > 0
    assert rules.rule_for("send_card:merge")["merge_s"] == 0 and rules.rule_for("send_card")["merge_s"] > 0    # a decision is never folded


def test_the_folded_text_says_how_many_times():
    import rigcore.common.i18n as i18n
    assert rules.merged_text("note", 3).endswith(i18n.t("notify.merged", n=3)) and rules.merged_text("note", 3).startswith("note")
    assert len(rules.merged_text("x" * 5000, 2)) <= 4096


# ---------------------------------------------------------------------- the real gate: tg() -> notice_gate -> requests.post

@pytest.fixture
def door(tmp_path, monkeypatch):
    module = _real_bridge(tmp_path)
    module.is_forum = lambda chat: str(chat).startswith("-")
    module._tg_pace = lambda chat: None
    module.notify = sys.modules["rigcore.notify"]
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    monkeypatch.setattr(module.notify, "gate_quiet", lambda: (False, ""))
    module.notify._MERGER = rules.Merger()

    def install(*answers):
        post = Post(*answers)
        monkeypatch.setattr(module.requests, "post", post)
        return post

    def speak(speaker, text="hello", category="rooms", **params):
        monkeypatch.setattr(module.notify, "gate_caller", lambda: (category, speaker))
        return module.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text=text, **params)
    module.install, module.speak = install, speak
    return module


def _silent(post, n=0):
    return bool(post.calls[n][1].get("disable_notification"))


def test_room_progress_arrives_in_the_topic_without_a_sound(door):
    post = door.install(OK)
    for speaker in ("say_conv", "card_note", "nudge_budget", "report_finished", "announce_orphans", "maybe_auto_handover"):
        door.speak(speaker, "about " + speaker)
    assert post.methods() == ["sendMessage"] * 6 and all(_silent(post, n) for n in range(6))


def test_a_decision_card_makes_a_sound_and_the_card_that_only_announces_does_not(door):
    post = door.install(OK, {"ok": True, "result": {"message_id": 6}})
    with door.notify.notice_as("send_card:merge"):
        door.speak("send_card", "Задача закрила план: x", reply_markup={"inline_keyboard": [[{"text": "злити", "callback_data": "mrg:1"}]]})
    with door.notify.notice_as("send_card:automerge"):
        door.speak("send_card", "Умови автозлиття пройшли: x", reply_markup={"inline_keyboard": [[{"text": "зупинити", "callback_data": "amstop:1"}]]})
    assert not _silent(post, 0) and _silent(post, 1)


def test_the_senders_of_a_decision_name_it_for_the_table_and_the_name_does_not_leak(door):
    """The card is named where it is sent: `send_card` by its kind, the conflict card by its own name."""
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
    assert 'with _notify.notice_as("send_card:" + kind):' in open(os.path.join(root, "cards.py"), encoding="utf-8").read()
    assert 'with _notify.notice_as("say_conflict_card"):' in open(os.path.join(root, "merge", "conflicts.py"), encoding="utf-8").read()
    local = door.notify._GATE_LOCAL
    with door.notify.notice_as("send_card:merge"):
        assert local.hint == "send_card:merge"
        with door.notify.notice_as("send_card:automerge"):
            assert local.hint == "send_card:automerge"
        assert local.hint == "send_card:merge"
    assert local.hint is None


def test_an_empty_count_is_not_sent_at_all_and_the_panel_row_says_why(door):
    post = door.install(OK)
    got = door.speak("say_conv", "Передала в задачу 0 зауважень із рев'ю - вона за них узялась.")
    assert post.calls == [] and got["ok"] and got.get("dropped") == "empty"
    assert [r for r in _rows(door) if r.get("telegram") == "dropped"] and not [r for r in _rows(door) if r.get("telegram") == "sent"]


def test_a_decision_with_buttons_is_not_dropped_for_a_zero(door):
    post = door.install(OK)
    with door.notify.notice_as("send_card:verdict"):
        door.speak("send_card", "рев'ю приймає - 0 зауважень", reply_markup={"inline_keyboard": [[{"text": "ok", "callback_data": "x"}]]})
    assert post.methods() == ["sendMessage"] and not _silent(post)


def test_a_repeat_is_not_sent_the_first_message_is_edited_to_say_how_many_times(door):
    post = door.install({"ok": True, "result": {"message_id": 41}})
    for _ in range(3):
        door.speak("card_note", "Автозлиття не відбулось: денний ліміт (5 на проект) вичерпано")
    assert post.methods() == ["sendMessage", "editMessageText", "editMessageText"]
    edit = post.calls[2][1]
    assert edit["message_id"] == 41 and edit["text"].endswith(sys.modules["rigcore.common.i18n"].t("notify.merged", n=3)) and str(edit["chat_id"]) == str(CHAT)
    assert [r["telegram"] for r in _rows(door) if r.get("telegram") in ("merged",)] == ["merged", "merged"]


def test_a_changed_wording_is_a_new_message_and_so_is_another_topic(door, monkeypatch):
    post = door.install({"ok": True, "result": {"message_id": 41}})
    door.speak("card_note", "Прев'ю гілки вичерпалось")
    door.speak("card_note", "Прев'ю гілки піднялось")
    monkeypatch.setattr(door.notify, "gate_caller", lambda: ("rooms", "card_note"))
    door.tg("sendMessage", chat_id=CHAT, message_thread_id=8, text="Прев'ю гілки вичерпалось")
    assert post.methods() == ["sendMessage"] * 3


def test_the_orphans_of_one_sweep_are_one_message(door):
    post = door.install({"ok": True, "result": {"message_id": 9}})
    for title in ("Host Discovery Fix", "Canonical tag formats", "Canonical identifier formats"):
        door.speak("announce_orphans", "Знайшлась розмова, яку ніхто тут не веде: " + title)
    assert post.methods() == ["sendMessage", "editMessageText", "editMessageText"]
    assert "× 3" in post.calls[2][1]["text"]


def test_a_decision_card_repeated_is_sent_again_not_folded(door):
    post = door.install(OK)
    for _ in range(2):
        with door.notify.notice_as("send_card:merge"):
            door.speak("send_card", "Задача закрила план: x")
    assert post.methods() == ["sendMessage", "sendMessage"]


def test_a_send_that_failed_does_not_hide_the_one_that_follows_it(door):
    post = door.install({"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities"}, {"ok": True, "result": {"message_id": 3}})
    door.speak("say_conv", "<b>a</b> note")                 # the first answer is a refusal ...
    door.speak("say_conv", "<b>a</b> note")                 # ... so nothing is on the topic yet: this one is not a repeat
    assert post.methods() == ["sendMessage", "sendMessage"]


# ---------------------------------------------------------------------- quiet hours keep their queue

def test_quiet_hours_still_hold_a_message_that_would_ring(door, monkeypatch):
    post = door.install(OK)
    monkeypatch.setattr(door.notify, "gate_quiet", lambda: (True, "22:30-08:00 Europe/Kyiv"))
    with door.notify.notice_as("send_card:merge"):
        got = door.speak("send_card", "Задача закрила план: x")
    assert post.calls == [] and got.get("held") == "quiet hours"
    held = door.notify.gate_held()
    assert len(held) == 1 and "закрила план" in held[0]["text"]
    assert [r["telegram"] for r in _rows(door) if r.get("telegram") == "queued"] == ["queued"]


def test_quiet_hours_do_not_hold_what_makes_no_sound(door, monkeypatch):
    """A silent message needs no morning digest to wake nobody: it goes to its topic at once, silently."""
    post = door.install(OK)
    monkeypatch.setattr(door.notify, "gate_quiet", lambda: (True, "22:30-08:00 Europe/Kyiv"))
    door.speak("say_conv", "the room finished its slice")
    assert post.methods() == ["sendMessage"] and _silent(post) and not door.notify.gate_held()


def test_the_room_relay_is_untouched_and_a_reply_to_the_owner_too(door):
    post = door.install(OK)
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="relay")          # no gate_caller category: the room's own relay
    assert got["ok"] and post.methods() == ["sendMessage"] and not post.calls[0][1].get("disable_notification")


# ---------------------------------------------------------------------- a spooled notice from a host rings only when its sender says so

def test_a_spooled_notice_rings_only_when_critical_or_urgent(door, monkeypatch):
    sent = []
    monkeypatch.setattr(door.notify, "conv_target", lambda cid: (CHAT, 7))
    monkeypatch.setattr(door.notify, "say_plain", lambda chat, text, quiet=False, thread=None: sent.append(quiet) or {"ok": True, "result": {"message_id": 1}})
    for severity in ("warning", "info", "", "critical", "urgent"):
        door.notify.spool_say({"text": "room abcd1234 is stranded", "dest": {"scope": "room", "id": "abcd1234"}, "kind": "k", "severity": severity})
    assert sent == [True, True, True, False, False]


# ---------------------------------------------------------------------- the morning summary (rig-health-daily --morning)

def _health():
    return conftest._load_module_from_path(os.path.join(HOST_SCRIPTS, "rig-health-daily"), "rig_health_daily", {})


RECORD = {"day": "2026-10-19", "merges": {"kontrl": 3, "components/pie-js": 1}, "merges_total": 4,
          "rooms": {"opened": 9, "finished": 6, "errored": 2, "stuck": 1, "empty": 0}, "gateway": {"lane_gave_up": 4}, "missing": []}
INBOX = {"count": 3, "gaveup": 1, "groups": {"merge": 2, "ask": 1, "decide": 0, "gaveup": 1}, "cards": []}


def test_the_morning_message_is_one_short_text_of_three_answers():
    health = _health()
    lines = health.morning_lines(RECORD, health.parse_inbox(json.dumps(INBOX)))
    assert lines == ["Підсумок доби (2026-10-19)",
                     "Чекає на тебе: 3 (злиття 2, питання 1); здалися: 1",
                     "Злито: 4 (components/pie-js 1, kontrl 3)",
                     "Збої: кімнат з помилкою 2, застрягло 1, lane_wait здався 4 разів"]


def test_a_quiet_day_says_so_and_an_unknown_is_never_written_as_zero():
    health = _health()
    quiet = dict(RECORD, merges={}, merges_total=0, rooms={"errored": 0, "stuck": 0, "empty": 0}, gateway={"lane_gave_up": 0})
    lines = health.morning_lines(quiet, {"count": 0, "gaveup": 0, "groups": {}})
    assert lines[1:] == ["Чекає на тебе: нічого", "Злито: 0", "Збої: немає"]
    unknown = health.morning_lines(None, None)
    assert unknown == ["Підсумок доби (?)", "Чекає на тебе: немає даних", "Запису за добу немає: злиття й збої невідомі"]
    assert health.morning_lines(dict(RECORD, merges=None, rooms=None, gateway=None, missing=["merges", "rooms"]), None)[1:] == [
        "Чекає на тебе: немає даних", "Злито: немає даних", "Збої: немає даних", "Не прочиталось: merges, rooms"]


def test_the_newest_record_and_the_inbox_are_read_from_what_the_daily_job_already_wrote():
    health = _health()
    text = json.dumps({"day": "2026-10-18", "merges_total": 1}) + "\nnot json\n" + json.dumps(RECORD) + "\n"
    assert health.last_record(text)["day"] == "2026-10-19" and health.last_record("") is None
    assert health.parse_inbox("<html>") is None and health.parse_inbox(json.dumps({"count": 2}))["count"] == 2


def test_the_morning_job_sends_one_silent_message_through_the_one_notifier(monkeypatch, capsys):
    health = _health()
    ran = []
    answers = {"cat": json.dumps(RECORD) + "\n", "curl": json.dumps(INBOX)}
    monkeypatch.setattr(health, "ct", lambda vmid, *argv, **kw: (0, answers[argv[0]]))
    monkeypatch.setattr(health, "run", lambda argv, **kw: ran.append(argv) or (0, ""))
    assert health.main(["--morning"]) == 0
    (argv,) = ran
    assert argv[0] == health.NOTIFY_BIN and "--silent" in argv and "--severity" in argv and argv[-1].startswith("Підсумок доби")
    assert argv[argv.index("--kind") + 1].startswith("digest:morning:")
    assert health.main(["--morning", "--dry-run"]) == 0 and len(ran) == 1                    # a dry run sends nothing


def test_the_morning_timer_is_one_fixed_hour_after_the_quiet_hours_and_the_daily_script_is_reused():
    timer = open(os.path.join(HOST_SCRIPTS, "rig-health-morning.timer"), encoding="utf-8").read()
    service = open(os.path.join(HOST_SCRIPTS, "rig-health-morning.service"), encoding="utf-8").read()
    assert re.search(r"^OnCalendar=\*-\*-\* 08:30:00 Europe/Kyiv$", timer, re.M)
    assert re.search(r"^ExecStart=/usr/local/bin/rig-health-daily --morning$", service, re.M) and "OnFailure=rig-notify@%n.service" in service
    ship = open(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), encoding="utf-8").read()
    assert "rig-health-morning.service rig-health-morning.timer" in ship


def test_rig_notify_can_deliver_without_a_sound_and_a_critical_notice_cannot_be_silenced(tmp_path, monkeypatch):
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "rig-notify")
    (tmp_path / "settings.json").write_text("{}")
    mod = conftest._load_module_from_path(path, "rig_notify", {
        "RIG_NOTIFY_STATE_DIR": str(tmp_path), "RIG_NOTIFY_NOTICES": str(tmp_path / "notices.jsonl"),
        "RIG_NOTIFY_CONF": str(tmp_path / "none"), "RIG_NOTIFY_SETTINGS": str(tmp_path / "settings.json")})
    sent = []
    monkeypatch.setattr(mod, "env_value", lambda name: {"TG_BOT_TOKEN": "t", "TG_ALLOWED_CHATS": "1"}.get(name, ""))
    monkeypatch.setattr(mod, "quiet_status", lambda settings=None, now=None: (False, ""))
    monkeypatch.setattr(mod, "send", lambda token, chat, text, markdown=False, silent=False: sent.append((text, silent)) or "")
    for flags, text in ((["--silent"], "a summary"), ([], "a warning"), (["--silent", "--severity", "critical"], "the pool is full")):
        monkeypatch.setattr(sys, "argv", ["rig-notify", "--quiet", "--source", "rig-health-daily", "--kind", text] + flags + [text])
        assert mod.main() == 0
    assert sent == [("a summary", True), ("a warning", False), ("the pool is full", False)]
    body = []
    monkeypatch.setattr(mod.urllib.request, "urlopen", lambda request, timeout=0: body.append(request.data.decode()) or (_ for _ in ()).throw(OSError("x")))
    mod._send_one("t", "1", "hi", False, True)
    assert "disable_notification=true" in body[0]
