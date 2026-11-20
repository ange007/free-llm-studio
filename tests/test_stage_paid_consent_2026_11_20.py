"""Owner, 2026-11-20: under the one-cut bound a first-level stage is past its last cut, so its ladder holds the one paid last-chance rung a stage of a
stage had. That rung is taken only with the owner's yes on the room's card (`ladder.consent_needed`, `lanes.paid_consent_gate`, card kind `paid_consent`,
actions `paid_yes` / `paid_no` - `decide.card_act`, the panel and Telegram alike). No answer within `waits.PAID_CONSENT_WAIT_S`, a no, or a card that
cannot be sent parks the stage; setting `lifecycle.stage_paid_needs_consent` off restores the money rules alone. A whole task and a stage of a stage keep
their rules. Tier 1: the ladder's own fixtures (tests/test_rejected_task_ladder.py), no host."""
import json
import time

import pytest

import conftest
from test_rejected_task_ladder import STAGE_ROW, go, stage_rot  # noqa: F401 - the fixture

import rigcore.common.ladder as ladder

FIRST = "pf-03-s2-the-step"                     # a first-level stage: one cut above it
DEEPER = FIRST + "-s1-a-part"                   # a stage of a stage


def test_the_money_rung_of_a_first_level_stage_is_the_owners_to_allow():
    assert ladder.consent_needed(FIRST, 1) and not ladder.consent_needed(DEEPER, 2) and not ladder.consent_needed("pf-03", 0)
    assert not ladder.money_rung(FIRST, 1) and not ladder.money_rung(FIRST, 1, consent=False) and ladder.money_rung(FIRST, 1, consent=True)
    assert ladder.money_rung(DEEPER, 2) and not ladder.money_rung("pf-03", 0, consent=True), "a stage of a stage and a whole task: as before"
    lad = ["code", "strong", "last-chance"]
    assert ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), FIRST, depth=1)["rung"] == "park", "no yes: parked"
    assert ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), FIRST, depth=1, consent=True)["lane"] == "last-chance"


def test_the_setting_off_or_two_cuts_restore_the_rules_before(monkeypatch):
    conftest.pin_setting("lifecycle.stage_paid_needs_consent", False)
    assert not ladder.consent_needed(FIRST, 1) and ladder.money_rung(FIRST, 1)
    conftest.pin_setting("lifecycle.stage_paid_needs_consent", True)
    conftest.pin_setting("lifecycle.cut_depth_max", 2)
    assert not ladder.consent_needed(FIRST, 1) and not ladder.money_rung(FIRST, 1), "a stage that can still be cut is cut first, nothing to ask"


@pytest.fixture
def first(stage_rot, monkeypatch):          # noqa: F811 - the fixture imported above
    L, store = stage_rot
    store["row"] = dict(STAGE_ROW, task=FIRST)
    store["cards"] = []
    monkeypatch.setattr(L, "task_cut_depth", lambda row: 1)
    monkeypatch.setattr(L, "paid_switch_hold", lambda cid, name, rows=None: "")

    def update(cid, fn, light=False):
        row = fn(json.loads(json.dumps(store["row"])))
        store["row"] = row
        return row
    monkeypatch.setattr(L._records, "update_goal", update)
    import rigcore.cards as cards

    def send(cid, kind, text, keyboard, projects=None, facts=None):
        if store.get("unsendable"):
            raise RuntimeError("no transport")
        store["cards"].append((kind, text, [b["callback_data"] for b in keyboard["inline_keyboard"][0]]))
    monkeypatch.setattr(cards, "send_card", send)
    return L, store


def test_no_answer_waits_once_asked_and_the_owners_yes_takes_the_paid_rung(first):
    L, store = first
    assert go(L, store, 0) == ("switched", "strong")
    status, why = go(L, store, 1)
    assert status == "wait" and why == L._i18n.t("lanes.paid_consent_waiting") and store["switches"] == ["strong"], "nothing paid is switched"
    assert [c[0] for c in store["cards"]] == ["paid_consent"] and store["cards"][0][2] == ["paidok:cid", "paidno:cid"]
    assert FIRST in store["cards"][0][1] and store["row"][L.CONSENT_KEY]["asked_at"]
    assert go(L, store, 1)[0] == "wait" and len(store["cards"]) == 1, "asked once: the sweep waits for the answer"
    store["row"][L.CONSENT_KEY]["answer"] = "yes"
    assert go(L, store, 1) == ("switched", "last-chance") and store["switches"] == ["strong", "last-chance"]


def test_a_no_parks_the_stage(first):
    L, store = first
    go(L, store, 0)
    go(L, store, 1)
    store["row"][L.CONSENT_KEY]["answer"] = "no"
    assert go(L, store, 1) == ("park", "") and store["switches"] == ["strong"]
    assert store["row"]["ladder_state"]["rung"] == "park"


def test_no_answer_in_time_or_a_card_that_cannot_be_sent_parks_the_stage(first):
    import rigcore.common.waits as waits
    L, store = first
    go(L, store, 0)
    go(L, store, 1)
    store["row"][L.CONSENT_KEY]["asked_at"] = time.time() - waits.PAID_CONSENT_WAIT_S - 1
    assert go(L, store, 1) == ("park", "") and store["row"][L.CONSENT_KEY]["answer"] == "none"
    assert store["row"]["ladder_state"]["why"] == L._i18n.t("lanes.paid_consent_unanswered", hours=12)
    store["row"] = dict(STAGE_ROW, task=FIRST, model_failures={"code": 1}, model_attributed=1)
    store["model"], store["unsendable"], store["cards"] = "strong", True, []
    store["row"]["model_ladder"] = {"own": "code", "lanes": ["code", "strong", "last-chance"]}
    assert go(L, store, 1) == ("park", "") and store["cards"] == [] and store["row"][L.CONSENT_KEY]["answer"] == "none"
    assert store["row"][L.CONSENT_KEY]["why"].startswith("unsent: no transport")


def test_with_the_setting_off_the_paid_rung_is_taken_without_a_card(first):
    L, store = first
    conftest.pin_setting("lifecycle.stage_paid_needs_consent", False)
    assert go(L, store, 0) == ("switched", "strong")
    assert go(L, store, 1) == ("switched", "last-chance") and store["cards"] == []


def test_the_cards_buttons_record_the_answer_once(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.decide as D
    import rigcore.lanes as L
    row = {"task": FIRST}
    monkeypatch.setattr(D._records, "update_goal", lambda cid, fn, light=False: row.update(fn(json.loads(json.dumps(row)))) or row)
    assert D.card_paid_consent("c1", dict(row), True, "panel")[0] == "refused", "nobody asked: nothing to answer"
    row[L.CONSENT_KEY] = {"asked_at": 1.0}
    assert D.card_paid_consent("c1", json.loads(json.dumps(row)), True, "telegram") == ("done", L._i18n.t("decide.paid_consent.yes"))
    assert row[L.CONSENT_KEY]["answer"] == "yes" and row[L.CONSENT_KEY]["by"] == "telegram"
    assert D.card_paid_consent("c1", json.loads(json.dumps(row)), False, "panel")[0] == "refused" and row[L.CONSENT_KEY]["answer"] == "yes"
    assert "paid_yes" in D.CARD_ACTIONS and "paid_no" in D.CARD_ACTIONS
    import rigcore.cards as cards
    import rigcore.panel.working as working
    import rigcore.telegram.callbacks as callbacks
    assert cards.card_actions("paid_consent", {}) == ["paid_yes", "paid_no"]
    assert callbacks.CARD_BUTTONS["paidok"] == "paid_yes" and callbacks.CARD_BUTTONS["paidno"] == "paid_no"
    assert working.PANEL_KEY_ACTION["paid_yes"] == ("/api/decide", "paid_yes") and working.ACTION_INVENTORY["/api/decide"]["paid_no"]
