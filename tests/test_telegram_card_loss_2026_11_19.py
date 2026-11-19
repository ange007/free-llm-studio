# -*- coding: utf-8 -*-
"""Two automerge cards were logged "не надіслалась - no answer from Telegram" (2026-11-19 19:39 and 19:40 UTC). Telegram was healthy (673 sends, no
failure in the 24 h ledger): the notice gate had folded each into the identical message already in the topic ("repeat x2") and answered "ok, no
message id", which `send_card` read as a lost send. And a connection that did not open ended the call at once, with no second try.

Check: `rig/slot-test <slot> tests/test_telegram_card_loss_2026_11_19.py`.
"""
import importlib

import pytest
import requests

import conftest
from test_one_door_for_telegram import CHAT, OK, Post  # noqa: F401
from test_telegram_rings_only_for_what_needs_the_owner import door  # noqa: F401  (the real Telegram door, requests.post faked)

# This checkout's rigcore, bound per test and not at import: a test collected earlier can put /usr/local/lib/free-llm ahead of the checkout on
# `sys.path` (tests/test_rigcore_move_tool.py does), and a module-level `import rigcore...` made after that is the INSTALLED release, older than
# this change (`AttributeError: module 'rigcore.common.budgets' has no attribute 'TG_CONNECT_RETRIES'`, only in some orders of a --affected run).
cards = budgets = waits = notify = None


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    global cards, budgets, waits, notify
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    cards, budgets, waits, notify = (importlib.import_module(n) for n in (
        "rigcore.cards", "rigcore.common.budgets", "rigcore.common.waits", "rigcore.notify"))
    yield


class Flaky(Post):
    """A fake `requests.post` that raises the given exception for its first `fails` calls, then answers."""

    def __init__(self, error, fails, *answers):
        super().__init__(*answers)
        self.error, self.fails, self.attempts = error, fails, 0

    def __call__(self, *a, **k):
        self.attempts += 1
        if self.attempts <= self.fails:
            raise self.error
        return super().__call__(*a, **k)


def _install(door, monkeypatch, post):
    monkeypatch.setattr(door.requests, "post", post)
    slept = []
    monkeypatch.setattr(door.time, "sleep", slept.append)
    return slept


def test_a_connection_that_did_not_open_is_made_again_with_a_growing_wait(door, monkeypatch):
    post = Flaky(requests.ConnectionError("dns"), budgets.TG_CONNECT_RETRIES, OK)
    slept = _install(door, monkeypatch, post)
    got = door._tg_post("sendMessage", {"chat_id": CHAT, "text": "card"})
    assert got.get("ok") and post.attempts == budgets.TG_CONNECT_RETRIES + 1
    assert slept == [waits.TG_CONNECT_RETRY_S * 2 ** n for n in range(budgets.TG_CONNECT_RETRIES)]


def test_the_tries_are_bounded_and_the_loss_is_reported_not_hidden(door, monkeypatch):
    post = Flaky(requests.ConnectionError("down"), 99, OK)
    _install(door, monkeypatch, post)
    got = door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="card")
    assert got == {"ok": False} and post.attempts == budgets.TG_CONNECT_RETRIES + 1


def test_a_timeout_after_the_request_went_out_is_not_sent_twice(door, monkeypatch):
    post = Flaky(requests.ReadTimeout("slow"), 1, OK)
    slept = _install(door, monkeypatch, post)
    assert door.tg("sendMessage", chat_id=CHAT, message_thread_id=7, text="card") == {"ok": False}
    assert post.attempts == 1 and slept == []


def test_the_gate_folding_a_repeat_answers_with_a_key_send_card_knows(door, monkeypatch):
    post = door.install(OK)
    with door.notify.notice_as("send_card:automerge"):
        first = door.speak("send_card", "Умови автозлиття пройшли: kontrl 520 passed")
    with door.notify.notice_as("send_card:automerge"):
        again = door.speak("send_card", "Умови автозлиття пройшли: kontrl 521 passed")
    assert first["result"]["message_id"] == 5 and not again["result"]["message_id"]
    assert any(again.get(key) for key in notify.GATE_ANSWERS), again
    assert post.methods().count("sendMessage") == 1


@pytest.mark.parametrize("answer, said", [
    ({"ok": True, "result": {"message_id": None}, "merged": 2}, "kept it back: merged=2"),
    ({"ok": True, "result": {"message_id": None}, "held": "quiet hours"}, "kept it back: held=quiet hours"),
    ({"ok": False}, "no answer from Telegram"),
    ({"ok": False, "description": "Bad Request: chat not found"}, "Bad Request: chat not found"),
])
def test_send_card_says_who_kept_the_card_back(monkeypatch, answer, said):
    lines = []
    monkeypatch.setattr(cards._common, "log", lambda *a: lines.append(" ".join(str(x) for x in a)))
    monkeypatch.setattr(cards._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(cards._records, "row_projects", lambda row: [])
    monkeypatch.setattr(cards._records, "card_load", lambda cid: {})
    monkeypatch.setattr(cards._records, "card_update", lambda cid, change: None)
    monkeypatch.setattr(cards._preview, "preview_plan", lambda *a: None)
    monkeypatch.setattr(cards, "card_facts", lambda *a: {})
    monkeypatch.setattr(cards, "card_actions", lambda *a: [])
    monkeypatch.setattr(cards._notify, "conv_target", lambda cid: (CHAT, 7))
    monkeypatch.setattr(cards._notify, "telegram_off", lambda: False)
    monkeypatch.setattr(cards._notify, "say_kb", lambda *a, **k: answer)
    assert cards.send_card("c3c95328-0000", "automerge", "text", None, [])
    assert any(said in line for line in lines), lines
    assert any("no answer from Telegram" in line for line in lines) == (said == "no answer from Telegram")
