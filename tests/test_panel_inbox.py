"""`GET /api/inbox` is assembled by `rigcore.panel.inbox`: exactly the items whose next actor is the owner (the one
rule is `rigcore.panel.states`), one card each, with the actions each kind offers and whether each can be used now.

The answer path is tested end to end on the bridge's side: the panel leaves `<cid>.ask.json`, `take_reviews()` delivers
it through the code the Telegram buttons run, and the Telegram message is EDITED to say it was answered in the panel
(the `tg` call is mocked: nothing is sent to a real chat and no real room is answered).
"""
import calendar
import json
import os
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import inbox as ib
from rigcore.panel import now as pn
from rigcore.common import scrub as sc
from rigcore.panel import states as st

NOW = calendar.timegm(time.strptime("2026-10-04 12:00:00", "%Y-%m-%d %H:%M:%S"))
CID_A = "aaaaaaaa-1111-2222-3333-444444444444"
CID_B = "bbbbbbbb-1111-2222-3333-444444444444"


def iso(minutes_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes_ago * 60))


def row(task_id, room=None, **fields):
    return dict({"id": task_id, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None,
                 "age": 0.5}, room=room or {}, **fields)


def tasks_of(*rows, project="demo"):
    return {project: {"open": list(rows)}}


def ask_of(cid=CID_A, options=("Чекати", "Активувати", "Залежить"), multi=False, **fields):
    return dict({"cid": cid, "question": "Активувати тариф одразу?", "options": list(options), "multi": multi,
                 "default": "Залежить", "wait_minutes": 30, "asked_at": NOW - 12 * 60, "chosen": []}, **fields)


def by_task(out):
    return {c["task"]: c for c in out["cards"]}


# ------------------------------------------------------------------ the owner's items, and only those

def test_the_inbox_holds_exactly_the_tasks_whose_next_actor_is_the_owner():
    tasks = tasks_of(
        row("verdict", todo=0),                                                          # every box ticked
        row("split", blocked_on="wants a split by a person: too big"),
        row("contradiction", blocked_on="needs a person: step 2 contradicts the acceptance"),
        row("decision", kind="decision"),
        row("owner-block", blocked_on="two reboots that only the owner can schedule"),
        row("gone", owner_hold={"kind": "empty", "reason": "другий порожній прогін - потрібна людина"}),
        row("merge", room={"room_id": CID_A, "status": "finished", "merge_ok": True, "updated": iso(180)}),
        row("working", room={"room_id": CID_B, "status": "running"}),                     # the rig's
        row("waiting", depends_on="working"),                                              # waiting on a task
        row("queued"))                                                                     # queued
    out = ib.inbox_answer(tasks, now=NOW)
    cards = by_task(out)
    assert set(cards) == {"verdict", "split", "contradiction", "decision", "owner-block", "gone", "merge"}
    assert out["count"] == 6 and out["gaveup"] == 1 and out["count"] + out["gaveup"] == len(out["cards"]) == 7, "the badge is the decisions"
    assert all(st.task_state(row_, row_["room"], [], False)["next_actor"] == "owner"
               for row_ in tasks["demo"]["open"] if row_["id"] in cards), "one rule: states.py"
    assert {k: c["kind"] for k, c in cards.items()} == {
        "verdict": "verdict", "split": "split", "contradiction": "contradiction", "decision": "decision",
        "owner-block": "decision", "gone": "gaveup", "merge": "merge"}


def test_the_badge_number_is_the_length_of_the_list_and_now_asks_the_same_function(tmp_path):
    tasks = tasks_of(row("v", todo=0), row("g", owner_hold={"kind": "empty", "reason": "gave up"}), row("run", room={"status": "running"}))
    (tmp_path / "mirror").mkdir()
    (tmp_path / "state").mkdir()
    now = pn.now_answer({"tasks": lambda: tasks, "asks": lambda: {CID_A: ask_of()}},
                        str(tmp_path / "mirror"), str(tmp_path / "state"), NOW)
    assert now["inbox"] == ib.inbox_answer(tasks, {CID_A: ask_of()}, now=NOW)["count"] == 2, "the question and the verdict"
    assert now["inbox_gaveup"] == 1, "the given-up task is counted apart"


def test_a_merge_is_the_owners_only_where_auto_merge_is_off():
    tasks = tasks_of(row("m", room={"room_id": CID_A, "status": "finished", "merge_ok": True}))
    assert ib.inbox_answer(tasks, now=NOW)["count"] == 1
    assert ib.inbox_answer(tasks, automerge={"demo"}, now=NOW)["count"] == 0
    assert ib.automerge_projects({"demo": "auto-merge", "x": {"level": "auto-merge", "parallel_rooms": 2},
                                  "y": "auto-review", "z": {"level": "off"}}) == {"demo", "x"}


def test_the_scouts_assumptions_are_shown_but_nobody_waits_for_them():
    tasks = tasks_of(row("scouted", assumptions=["manual -> wait for the admin"]),
                     row("started", assumptions=["x -> y"], room={"room_id": CID_B, "status": "running"}))
    out = ib.inbox_answer(tasks, now=NOW)
    assert out["count"] == 0 and out["cards"] == []
    assert [c["task"] for c in out["info"]] == ["scouted"], "once a room has started, an assumption is history"
    assert out["info"][0]["assumptions"] == ["manual -> wait for the admin"]


# ------------------------------------------------------------------ room questions

def test_a_room_question_is_a_card_with_its_options_and_the_time_left_for_its_default():
    tasks = tasks_of(row("vicus-47", room={"room_id": CID_A, "status": "idle", "updated": iso(5)}))
    out = ib.inbox_answer(tasks, {CID_A: ask_of()}, now=NOW)
    card = by_task(out)["vicus-47"]
    assert card["kind"] == "ask" and card["group"] == "ask" and card["state"] == "needs"
    assert card["ask"]["options"] == ["Чекати", "Активувати", "Залежить"] and card["ask"]["default"] == "Залежить"
    assert card["ask"]["left_min"] == 18, "30 minutes asked 12 minutes ago"
    assert card["waiting_min"] == 12 and card["room"] == CID_A


def test_a_question_whose_task_is_closed_is_still_a_card_named_from_the_room():
    out = ib.inbox_answer(tasks_of(), {CID_A: ask_of()}, rooms=[{"cid": CID_A, "project": "demo", "task": "gone-1"}], now=NOW)
    assert [(c["kind"], c["project"], c["task"]) for c in out["cards"]] == [("ask", "demo", "gone-1")]


def test_a_question_without_options_is_not_a_card_it_is_a_message():
    state = {"bindings": {"1:2": {"conversation_id": CID_A, "ask_open": {"options": [], "question": "q"}},
                          "1:3": {"conversation_id": CID_B, "ask_open": {"options": ["a", "b"], "question": "pick",
                                                                          "multi": True, "default": "a",
                                                                          "wait_minutes": 20, "asked_at": NOW - 60}},
                          "1:4": {"conversation_id": "cccccccc"}}}
    asks = ib.asks_from_state(state)
    assert list(asks) == [CID_B] and asks[CID_B]["multi"] is True and asks[CID_B]["question"] == "pick"


def test_an_answer_is_taken_only_for_an_open_question_and_an_option_it_offered():
    asks = {CID_A: ask_of(), CID_B: ask_of(CID_B, multi=True)}
    assert ib.ask_request(asks, CID_A, [1]) == ({"cid": CID_A, "choice": [1]}, "")
    assert ib.ask_request(asks, CID_A, text="  свою   відповідь ") == ({"cid": CID_A, "text": "свою відповідь"}, "")
    assert ib.ask_request(asks, CID_B, [2, 0]) == ({"cid": CID_B, "choice": [0, 2]}, "")
    for args, why in (((CID_A, [3]), "no such option"), ((CID_A, [-1]), "no such option"),
                      ((CID_A, [0, 1]), "one answer"), ((CID_A, []), "pick an option"),
                      ((CID_A, [0], "и текст"), "not both"), (("dddddddd", [0]), "no open question")):
        request, error = ib.ask_request(asks, *args)
        assert request is None and why in error, (args, error)


# ------------------------------------------------------------------ actions: the ones that exist, and honest ones that do not yet

def actions(card):
    return {a["key"]: (a["on"], a["off"]) for a in card["actions"]}


def test_a_given_up_task_offers_from_scratch_continue_clear_split_open_the_file_and_close():
    tasks = tasks_of(row("gone", owner_hold={"kind": "empty", "reason": "x"}, room={"room_id": CID_A, "status": "error", "fail_code": "x"}))
    card = by_task(ib.inbox_answer(tasks, now=NOW))["gone"]
    assert actions(card) == {"scratch": (True, None), "continue": (True, None), "clear": (True, None), "split": (True, None),
                             "open": (True, None), "close": (True, None)}


def test_an_action_that_does_not_fit_the_room_now_is_off_with_the_reason_and_one_that_never_can_is_not_offered():
    live = row("busy", owner_hold={"kind": "empty", "reason": "x"}, room={"room_id": CID_A, "status": "running", "held_gave_up": True})
    none = row("nobody", owner_hold={"kind": "empty", "reason": "x"})
    out = by_task(ib.inbox_answer(tasks_of(live, none), now=NOW))
    assert actions(out["busy"])["continue"] == (False, "room_busy"), "a passing reason stays a greyed-out button"
    assert "continue" not in actions(out["nobody"]), "no room to continue: the button is not drawn (2026-10-25)"
    merge = by_task(ib.inbox_answer(tasks_of(row("m", room={"merge_ok": True})), now=NOW))["m"]
    assert actions(merge) == {"scratch": (True, None), "open": (True, None), "close": (True, None)}, \
        "a merge card with no room to name offers the task's own way out, never a card of dead buttons"


def test_every_action_the_panel_does_not_build_yet_is_left_out_and_every_other_is_on():
    tasks = tasks_of(row("split", blocked_on="wants a split by a person: x"), row("v", todo=0),
                     row("c", blocked_on="needs a person: a vs b"), row("d", kind="decision"))
    out = by_task(ib.inbox_answer(tasks, now=NOW))
    assert actions(out["split"]) == {"resplit": (True, None), "open": (True, None), "whole": (True, None)}
    assert actions(out["v"]) == {"accept": (True, None), "reopen": (True, None)}
    assert actions(out["c"]) == {"open": (True, None)}, "the scout's questions are a later slice: no button until it is built"
    assert actions(out["d"]) == {"note": (True, None), "close": (True, None)}, "a decision is the owner's: a room is never offered on it"


def test_a_permission_is_a_card_with_allow_and_refuse_and_the_command():
    tasks = tasks_of(row("pf-03", room={"room_id": CID_A, "status": "waiting_for_confirmation",
                                        "pending_action": "composer require --dev mockery/mockery:^1.6"}))
    card = by_task(ib.inbox_answer(tasks, now=NOW))["pf-03"]
    assert card["kind"] == "confirm" and card["pending"].startswith("composer require")
    assert actions(card) == {"allow": (True, None), "refuse": (True, None)}


def test_cards_are_ordered_by_group_then_by_how_long_they_have_waited():
    tasks = tasks_of(row("old-gone", owner_hold={"kind": "empty", "reason": "x"}, age=5), row("new-gone", owner_hold={"kind": "empty", "reason": "x"}, age=1),
                     row("m", room={"room_id": CID_B, "status": "finished", "merge_ok": True}), row("v", todo=0))
    out = ib.inbox_answer(tasks, {CID_A: ask_of()}, rooms=[{"cid": CID_A, "project": "demo", "task": "asking"}], now=NOW)
    assert [c["task"] for c in out["cards"]] == ["asking", "m", "v", "old-gone", "new-gone"]
    assert out["groups"] == {"ask": 1, "merge": 1, "decide": 1, "gaveup": 2}


# ------------------------------------------------------------------ the answer reaches the room as the Telegram button does

def _bridge(tmp_path, options=("Чекати", "Активувати", "Залежить"), multi=False):
    module, router = conftest.load_bridge(tmp_path, env={"TG_ALLOWED_CHATS": "-1001"})
    key = "-1001:77"
    module.STATE.setdefault("bindings", {})[key] = {"conversation_id": CID_A, "ask_open": {
        "msg": 555, "options": list(options), "question": "Активувати тариф?", "multi": multi, "chosen": [],
        "src": "tool", "default": "", "wait_minutes": 0, "asked_at": time.time()}}
    sent, edits = [], []
    module.send_message = lambda cid, text: sent.append((cid, text))
    module.poll_now = lambda key_: None
    router.routes["tg"] = lambda method, **kw: edits.append((method, kw)) or {"ok": True}
    os.makedirs(module.REVIEW_DIR, exist_ok=True)
    return module, key, sent, edits


def _leave(module, name, body):
    with open(os.path.join(module.REVIEW_DIR, "%s.ask.json" % CID_A), "w", encoding="utf-8") as handle:
        json.dump(dict({"cid": CID_A, "id": "1-abc"}, **body), handle)


def _result(module):
    with open(os.path.join(module.REVIEW_DIR, "%s.decision.result" % CID_A), encoding="utf-8") as handle:
        return json.load(handle)


def test_an_option_picked_in_the_panel_is_sent_to_the_room_and_telegram_is_edited(tmp_path):
    module, key, sent, edits = _bridge(tmp_path)
    _leave(module, "ask", {"choice": [1]})
    assert module.take_reviews() == 1
    assert sent == [(CID_A, "Активувати")], "the room gets the option text, as the `r:` button sends it"
    assert edits == [("editMessageText", {"chat_id": -1001, "message_id": 555,
                                          "text": "🖥 відповіли в панелі: Активувати"})], "EDITED, not deleted"
    assert "ask_open" not in module.STATE["bindings"][key], "the question is closed"
    assert _result(module)["state"] == "answered" and _result(module)["id"] == "1-abc"
    assert not os.path.exists(os.path.join(module.REVIEW_DIR, "%s.ask.json" % CID_A)), "the request is consumed"


def test_a_text_answer_goes_to_the_room_as_typed_and_telegram_says_so(tmp_path):
    module, _key, sent, edits = _bridge(tmp_path)
    _leave(module, "ask", {"text": "ні, лишити як є"})
    module.take_reviews()
    assert sent == [(CID_A, "ні, лишити як є")]
    assert edits[0][1]["text"] == "🖥 відповіли в панелі: ні, лишити як є"


def test_several_options_reach_the_room_numbered_as_the_done_button_sends_them(tmp_path):
    module, _key, sent, edits = _bridge(tmp_path, multi=True)
    _leave(module, "ask", {"choice": [0, 2]})
    module.take_reviews()
    assert sent == [(CID_A, "1) Чекати; 3) Залежить")]
    assert edits[0][1]["text"].endswith("1) Чекати; 3) Залежить")


def test_the_panel_and_the_telegram_button_deliver_through_the_same_function(tmp_path):
    module, key, sent, edits = _bridge(tmp_path)
    module.handle_callback({"id": "q1", "data": "r:0", "message": {"chat": {"id": -1001}, "message_thread_id": 77,
                                                                   "message_id": 555}})
    assert sent == [(CID_A, "Чекати")]
    assert [kw["text"] for method, kw in edits if method == "editMessageText"] == ["🧑 ти: Чекати"]
    assert "ask_open" not in module.STATE["bindings"][key]


def test_an_answer_to_a_question_that_was_already_answered_in_telegram_is_refused_and_sends_nothing(tmp_path):
    module, key, sent, edits = _bridge(tmp_path)
    module.STATE["bindings"][key].pop("ask_open")
    module._ASKED.pop(key, None)
    _leave(module, "ask", {"choice": [0]})
    module.take_reviews()
    assert sent == [] and edits == []
    assert _result(module)["state"] == "refused" and "закрите" in _result(module)["text"]


def test_an_option_the_question_never_had_is_refused_and_sends_nothing(tmp_path):
    module, _key, sent, edits = _bridge(tmp_path)
    _leave(module, "ask", {"choice": [9]})
    module.take_reviews()
    assert sent == [] and edits == [] and _result(module)["state"] == "refused"


def test_the_question_text_is_kept_with_the_open_question_so_the_panel_can_show_it(tmp_path):
    module, router = conftest.load_bridge(tmp_path)
    key = "-1001:77"
    module.STATE.setdefault("bindings", {})[key] = {"conversation_id": CID_A}
    router.routes["tg"] = lambda method, **kw: {"ok": True, "result": {"message_id": 9}}
    module.say_kb = lambda chat_id, text, kb, thread: {"ok": True, "result": {"message_id": 9}}
    module.offer_asked(key, -1001, 77, "Активувати тариф?", ["a", "b"], False)
    saved = module.STATE["bindings"][key]["ask_open"]
    assert saved["question"] == "Активувати тариф?" and saved["options"] == ["a", "b"]
    assert ib.asks_from_state(module.STATE)[CID_A]["question"] == "Активувати тариф?"


# ------------------------------------------------------------------ the page says what the server can say

PANEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "review-panel")


def _dict_keys(source, language):
    """The keys of one language's table in a page's `addDict({uk: {...}, en: {...}})`."""
    start = source.index("  %s: {" % language)
    other = source.index("  en: {" if language == "uk" else "\n});", start + 1)
    return set(__import__("re").findall(r'(?m)(?:^|[ ,{])([A-Za-z_][A-Za-z0-9_]*):\s+"', source[start:other]))


def test_the_page_has_a_word_for_every_card_kind_action_reason_and_off_code_in_both_languages():
    page = open(os.path.join(PANEL, "cards.js"), encoding="utf-8").read()       # the card is shared by /inbox and /task
    panel = open(os.path.join(PANEL, "panel.js"), encoding="utf-8").read()
    uk, en = _dict_keys(page, "uk"), _dict_keys(page, "en")
    assert uk == en, "the two languages differ: %s" % sorted(uk ^ en)
    kinds = {kind for kind, _group in ib.KIND_OF.values()} | {"gaveup", "assumptions"}
    reasons = set(ib.KIND_OF) - {"ask"} | {"owner_park", "out_of_steps", "gave_up", "review_exhausted", "room_error", "room_stuck", "empty_rooms"}
    actions = {key for rows in ib.ACTIONS.values() for key, _style, _needs in rows}
    ended = {"e_error", "e_error_rig", "e_error_other", "e_earlier", "e_review", "e_partial", "e_blocked", "e_red", "i_roomSays", "i_staleAsk",
             "i_taskSays", "tr_umbrella", "tr_umbrella_stuck"}
    wanted = ended | {"i_k_" + k for k in kinds} | {"r_" + r for r in reasons} | {"a_" + a for a in actions} | {"c_" + c for c in ("split", "whole", "clear")}
    assert wanted <= uk, "no word for: %s" % sorted(wanted - uk)
    off = {"off_later", "off_no_room", "off_room_busy", "off_no_task", "off_no_tree", "off_room_over", "off_held"}
    assert all(("%s:" % key) in panel for key in off) and panel.count("off_later:") == 2, "both languages, in panel.js"


def test_every_enabled_action_a_card_can_offer_has_a_request_behind_it_in_the_page():
    page = open(os.path.join(PANEL, "cards.js"), encoding="utf-8").read()
    sendable = set(__import__("re").findall(r"(?m)^\s+(\w+): (?:c|\(c(?:, \w+)*\)) =>", page[page.index("const SEND"):page.index("const CONFIRM")]))
    local = {"text", "open"}
    promised = {key for rows in ib.ACTIONS.values() for key, _style, needs in rows if needs != "later"}
    assert promised - local - sendable - {"allow", "refuse"} == set(), "offered with nothing behind them"
    assert {"allow", "refuse"} <= sendable
    assert not [needs for rows in ib.ACTIONS.values() for _k, _s, needs in rows if needs not in
                ("", "task", "room", "decide", "continue", "answer", "dispatch", "later")], "an unknown precondition would never be checked"


# ------------------------------------------------------------------ the 2026-10-04 live review

def test_a_question_with_no_text_says_so_and_a_question_of_a_stopped_room_says_what_an_answer_does():
    out = ib.inbox_answer({}, {CID_A: ask_of(question=""), CID_B: ask_of(cid=CID_B)},
                          rooms=[{"cid": CID_A, "project": "demo", "task": "a", "status": "running"},
                                 {"cid": CID_B, "project": "demo", "task": "b", "status": "finished"}], now=NOW)
    by = {c["task"]: c["ask"] for c in out["cards"]}
    assert by["a"]["missing"] is True and by["a"]["room_on"] is True
    assert by["b"]["missing"] is False and by["b"]["room_on"] is False and by["b"]["question"].startswith("Активувати")


def test_a_failed_rooms_text_is_a_kind_plus_scrubbed_text_and_the_why_is_cut_at_a_word():
    secret = "nvapi-FAKEFAKEFAKEFAKE12345678"
    room = {"room_id": CID_A, "status": "error", "fail_code": "x", "fail_detail": "429 rate limit, key " + secret,
            "outcome_note": "слово " * 80}
    card = by_task(ib.inbox_answer(tasks_of(row("gone", owner_hold={"kind": "empty", "reason": "(told as 1)"}, room=room)), now=NOW))["gone"]
    assert card["error"]["kind"] == "rate_limit" and secret not in str(card)
    assert len(card["why"]) <= 201 and card["why"].endswith("…") and not card["why"].endswith("сло…")


def test_a_room_running_for_the_task_wins_over_the_old_audit_mark_and_the_rest_is_listed_as_the_rigs():
    tasks = tasks_of(row("s1", owner_hold={"kind": "empty", "reason": "(told as 15dc6fc6)"}, room={"room_id": CID_B, "status": "paused"}),
                     row("q"), row("gone", owner_hold={"kind": "empty", "reason": "(told as 1)"}))
    rooms = [{"cid": CID_A, "project": "demo", "task": "s1", "status": "running", "updated": "2026-10-04T11:59:00Z"}]
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    assert [c["task"] for c in out["cards"]] == ["gone"], "s1 is alive: no give-up card"
    assert {r["task"]: r["state"] for r in out["rig"]} == {"s1": "working", "q": "queued"}
    assert out["count"] == 0 and out["gaveup"] == 1 and len(out["cards"]) == 1, "the rig's own work is listed, never counted"


# ------------------------------------------------------------------ the 2026-10-04 live review 2

def _room_row(cid, task, status, **fields):
    return dict({"cid": cid, "project": "demo", "task": task, "status": status, "updated": iso(30)}, **fields)


def test_busy_means_the_room_is_running_a_finished_room_is_continued_not_refused():
    """continue was off with 'the room is working now' on five cards whose room had finished."""
    def card_of(status):
        tasks = tasks_of(row("t", owner_hold={"kind": "empty", "reason": "(told as 1)"}, room={"room_id": CID_A, "status": status}))
        return by_task(ib.inbox_answer(tasks, now=NOW))["t"]
    for status in ("finished", "error", "stuck", "paused", ""):
        assert actions(card_of(status))["continue"] == (True, None), status
    busy = tasks_of(row("t", owner_hold={"kind": "empty", "reason": "(told as 1)"}, room={"room_id": CID_A, "status": "running", "held_gave_up": True}))
    assert actions(by_task(ib.inbox_answer(busy, now=NOW))["t"])["continue"] == (False, "room_busy")
    assert set(st.BUSY_STATUSES) == {"running"} and set(st.HANDS_ON_STATUSES) == {"running", "starting", "waiting_for_confirmation"}, "the one definition the host script reads too (`places.HANDS_ON`)"


def test_a_question_with_no_text_from_a_room_that_has_stopped_is_closed_not_a_decision():
    tasks = tasks_of(row("t", room={"room_id": CID_A, "status": "finished"}))
    asks = {CID_A: ask_of(question=""), CID_B: ask_of(cid=CID_B, question="")}
    rooms = [{"cid": CID_B, "project": "demo", "task": "orphan", "status": "finished"}]
    out = ib.inbox_answer(tasks, asks, rooms=rooms, now=NOW)
    assert not [c for c in out["cards"] if c["kind"] == "ask"], "no card with two buttons and no question"
    stale = {i["task"]: i for i in out["info"] if i["kind"] == "ask_stale"}
    assert set(stale) == {"t", "orphan"} and stale["t"]["options"] == ["Чекати", "Активувати", "Залежить"]
    assert out["groups"]["ask"] == 0


def test_a_question_with_no_text_from_a_room_that_still_works_stays_a_card_marked_missing():
    tasks = tasks_of(row("t", room={"room_id": CID_A, "status": "idle", "updated": iso(5)}))
    card = by_task(ib.inbox_answer(tasks, {CID_A: ask_of(question="")}, now=NOW))["t"]
    assert card["kind"] == "ask" and card["ask"]["missing"] is True


def test_a_question_that_has_its_text_is_always_a_card_even_of_a_finished_room():
    tasks = tasks_of(row("t", room={"room_id": CID_A, "status": "finished"}))
    out = ib.inbox_answer(tasks, {CID_A: ask_of()}, now=NOW)
    card = by_task(out)["t"]
    assert card["kind"] == "ask" and card["ask"]["question"].startswith("Активувати") and card["ask"]["room_on"] is False
    assert not [i for i in out["info"] if i["kind"] == "ask_stale"]


def test_the_counts_are_one_function_decisions_the_given_up_and_every_open_task_by_state():
    tasks = tasks_of(row("v", todo=0), row("m", room={"room_id": CID_B, "status": "finished", "merge_ok": True}),
                     row("g", owner_hold={"kind": "empty", "reason": "(told as 1)"}), row("w", room={"status": "running"}), row("q"))
    out = ib.inbox_answer(tasks, now=NOW)
    assert (out["count"], out["gaveup"]) == (2, 1), "a mergeable task the owner decides is a decision"
    assert out["open"] == {"needs": 2, "gaveup": 1, "working": 1, "queued": 1} == ib.counts(out["cards"], out["rig"])["open"]
    by_rig = ib.inbox_answer(tasks, automerge={"demo"}, now=NOW)
    assert by_rig["open"]["mergeable"] == 1 and by_rig["count"] == 1, "auto-merge makes it the rig's"


def test_a_given_up_task_says_how_its_last_room_died_when_it_died_and_nothing_second_guessed_otherwise():
    """vicus-prod-47-no-checkout: every park card said the same stock sentence, including the one whose last room died on the gateway
    (`model=reasoning` unknown). Since retry-by-cause a park carries its own reason; only a room that DIED adds its end to the card."""
    mark = "кімната вже працювала (told as c8959f9b, retried as 15dc6fc6)"
    empty = "c8959f9b" + "0" * 24
    tasks = tasks_of(row("died", owner_hold={"kind": "empty", "reason": mark}, room={"room_id": CID_A, "status": "error"}),
                     row("empty", owner_hold={"kind": "empty", "reason": mark}, room={"room_id": empty, "status": "finished"}),
                     row("later", owner_hold={"kind": "empty", "reason": mark}, room={"room_id": CID_B, "status": "finished"}))
    rooms = [_room_row(CID_A, "died", "error", fail_detail="litellm.BadRequestError: Invalid model name passed in model=reasoning"),
             _room_row(empty, "empty", "finished"), _room_row(CID_B, "later", "finished")]
    cards = by_task(ib.inbox_answer(tasks, rooms=rooms, now=NOW))
    assert cards["died"]["ended"] == {"code": "error", "vars": {"kind": "model", "fault": "rig", "status": "error"}}
    assert cards["died"]["error"]["kind"] == "model", "the card says it in words too; the raw text is folded and scrubbed"
    assert cards["empty"]["ended"] is None and cards["later"]["ended"] is None, "the park's own reason says it: nothing is second guessed"
    assert cards["died"]["reason"]["code"] == "owner_park", "the state's own reason is untouched: the pages agree on it"


def test_the_gave_up_end_names_a_quota_as_the_providers_and_only_a_park_or_a_dead_room_is_read():
    import rigcore.panel.ending as ending
    answer = {"state": "gaveup", "reason": {"code": "owner_park", "vars": {"kind": "empty", "reason": "x"}}}
    quota = ending.ended({"status": "error", "fail_detail": "429 You exceeded your current quota"}, answer)
    assert quota["vars"] == {"kind": "quota", "fault": "", "status": "error"}
    assert ending.ended({"status": "stuck"}, answer)["vars"]["kind"] == "other"
    assert ending.ended({"status": "error"}, {"state": "gaveup", "reason": {"code": "out_of_steps", "vars": {}}}) is None
    assert ending.ended({}, {"state": "working", "reason": {"code": "room", "vars": {}}}) is None


def test_owner_text_has_no_markdown_and_a_git_quoted_path_is_decoded():
    assert sc.plain("У vicus **немає жодного виклику** `app/` [x](http://y)", 80) == "У vicus немає жодного виклику app/ x"
    assert sc.git_path('"test-results/visual-\\320\\262.png"') == "test-results/visual-в.png"
    assert sc.git_path("plain/path.txt") == "plain/path.txt" and sc.git_path(None) == ""
    assert sc.fail_kind("litellm.BadRequestError: Invalid model name passed in model=reasoning") == "model"


# ------------------------------------------------------------------ the question text reaches the panel

def test_a_question_guessed_from_the_rooms_last_message_keeps_the_message_so_the_card_has_a_question(tmp_path):
    """offer_answer() kept the options but never the text: every card of a question guessed from prose had no question."""
    module, router = conftest.load_bridge(tmp_path, env={"TG_ALLOWED_CHATS": "-1001"})
    key = "-1001:77"
    module.STATE.setdefault("bindings", {})[key] = {"conversation_id": CID_A}
    module.say_kb = lambda chat_id, text, kb, thread: {"ok": True, "result": {"message_id": 9}}
    message = "Усе зроблено. Тести пройшли.\nЧи почати тестування зараз?\nПочати зараз\nВідкласти"
    events = [{"kind": "MessageEvent", "source": "agent", "timestamp": "2026-10-04T10:00:00"}]
    module.message_text = lambda e: message
    module.offer_answer(key, -1001, 77, CID_A, "finished", events)
    saved = module.STATE["bindings"][key]["ask_open"]
    assert saved["src"] == "prose" and saved["question"] == " ".join(message.split()) and saved["asked_at"] > 0
    asks = ib.asks_from_state(module.STATE)
    assert asks[CID_A]["question"].startswith("Усе зроблено") and asks[CID_A]["options"] == ["Почати зараз", "Відкласти"]
    long = module.prose_question("слово " * 300)
    assert long.startswith("…слово") and len(long) <= 602
