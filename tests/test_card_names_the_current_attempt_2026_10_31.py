"""A card names the task's current attempt and offers only what the door accepts (owner report 2026-10-31: "fix/merge on the 'needs me'
cards does nothing, the cards come back" - the owner's fix was refused 8 times since 10-28, "room X is not the current attempt of task T,
the current one is Y").

The door (`decide.card_fix`, the mailbox pass) asks `admission.not_current_attempt` over the panel's `/api/tasks`: `taskrows.tasks()`'s fold,
`attemptrank`. The cards and pages chose the room by rules of their own: `dash_tables` fell back to the speaking room that worked last when
the current attempt did not speak (a parked one), the task page took the newest running room, and the fold let a conflict resolver outrank
the attempt it resolved for. Now every one of them reads `taskrows.current_attempts` and compares with `attemptrank.is_current`.

Replayed: vbb-dx-playground-served-...-s1 (row 58150580, the predecessor its heir 5b803737 superseded; the current attempt is the heir,
parked), vbb-api-emits-...-s2 (resolver 5c87b1aa ranked over the attempt 0061c36f), and the door's 120 s cache refusing a card built on a
newer reading.
"""
import time

import conftest
import pytest

PRED = "58150580-b226-4e22-b4cc-dcf21ee435e8"
HEIR = "5b803737-74da-4305-8dff-1997824b283c"
DX = "vbb-dx-playground-served-s1-stories-index-and-generic-section-story-s1-stories-index-list"
OTHER = "21b9673e-1079-4ea9-8da7-5b2428842040"
CUR = "5071ebbe-0000-4000-8000-000000000001"
RT = "vbb-tests-schema-roundtrip-fixtures"


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._purge_rigcore()
    yield


def _iso(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - seconds_ago))


# ---------------------------------------------------------------------------------------------------------------- the one comparison

def test_is_current_is_one_comparison_for_the_door_and_the_cards():
    import rigcore.common.attemptrank as ar
    import rigcore.admission as admission
    assert ar.is_current(HEIR, HEIR[:8]) and ar.is_current(HEIR[:8], HEIR) and ar.is_current(HEIR, HEIR.replace("-", ""))
    assert not ar.is_current(PRED, HEIR) and not ar.is_current("", HEIR)
    assert ar.is_current(PRED, "") and ar.is_current(PRED, None), "nothing names a current attempt: nothing is refused"
    assert admission.not_current_attempt(HEIR, DX, {DX: HEIR[:8]}) == "", "the door accepts the card's short id"
    assert admission.not_current_attempt(PRED, DX, {DX: HEIR}).startswith("not the recommended attempt")


# ------------------------------------------------------------------------------- dash_tasks: the row's room IS the current attempt

def _project(tmp_path, task):
    import subprocess
    root = tmp_path / "projects" / "demo-proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "TASKS" / (task + ".md")).write_text("---\nid: %s\nproject: demo-proj\nseverity: minor\n---\n# t\n" % task, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "safe.directory=*", "-C", str(root)]
    subprocess.run(["git", "init", "-q", "-b", "master", str(root)], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "task"], check=True)
    return root


def _goal(tmp_path, cid, row):
    import json
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    (tmp_path / "run-snapshots" / (cid + ".goal.json")).write_text(json.dumps(row), encoding="utf-8")


def _rooms(*rows):
    return {"items": [{"id": cid, "execution_status": status, "updated_at": _iso(ago),
                       "tags": {"project": "demo-proj", "task": DX, "source": "panel-dispatch"}} for cid, status, ago in rows]}


def _dash(tmp_path, monkeypatch, current, rooms):
    rs = conftest.load_review_server(tmp_path)
    _project(tmp_path, DX)
    import rigcore.panel.dash_tables as dt
    monkeypatch.setattr(dt._taskrows, "current_attempts", lambda cards=None: current)
    rs.canvas = lambda path, timeout=60: rooms
    return next(r for r in rs.dash_tasks()["demo-proj"]["open"] if r["id"] == DX)


def test_the_row_names_the_parked_current_attempt_not_the_predecessor_it_superseded(tmp_path, monkeypatch):
    # live 2026-10-31: /api/tasks named 5b803737 (the heir, `operator_stopped: parked attempts_day`), the row and the gave-up card named
    # 58150580 (the predecessor, `superseded_by` 5b803737) - the speaking room that worked last, because a parked room did not speak.
    # Owner decision 2026-10-31: the current attempt speaks for its task even parked; the predecessor never does.
    _goal(tmp_path, PRED, {"task": DX, "superseded_by": HEIR[:8], "test_green": True})
    _goal(tmp_path, HEIR, {"task": DX, "inherit_of": PRED, "test_green": True, "operator_stopped": {"at": 1.0, "why": "parked attempts_day"}})
    row = _dash(tmp_path, monkeypatch, {("demo-proj", DX): HEIR}, _rooms((PRED, "paused", 60), (HEIR, "paused", 3600)))
    assert row["room"]["cid"] == HEIR[:8] and row["recommended_cid"] == HEIR[:8]


def test_a_current_attempt_the_owner_abandoned_never_speaks(tmp_path, monkeypatch):
    _goal(tmp_path, PRED, {"task": DX})
    _goal(tmp_path, HEIR, {"task": DX, "operator_stopped": {"at": 1.0, "why": "abandoned 12345678"}})
    row = _dash(tmp_path, monkeypatch, {("demo-proj", DX): HEIR}, _rooms((PRED, "finished", 60), (HEIR, "paused", 3600)))
    assert row["room"] == {}, "no room - never the other attempt"


def test_the_gave_up_card_of_a_parked_task_names_its_current_attempt_and_offers_continue_on_it():
    from rigcore.panel import inbox as ib
    room = {"room_id": HEIR, "cid": HEIR[:8], "status": "paused", "updated": "2026-10-30T16:40:00Z"}
    row = {"id": DX, "boxes": 0, "todo": 0, "blocked_on": "", "depends_on": "", "age": 0.5, "room": room, "recommended_cid": HEIR[:8],
           "owner_hold": {"kind": "attempts_day", "reason": "parked for the owner (attempts_day)"}}
    asked = []
    gates = {"room_run": lambda cid: asked.append(cid) or ("", "")}             # the resume door's own predicate (`room_run_check`)
    card = ib.inbox_answer({"demo": {"open": [row]}}, gates=gates)["cards"][0]
    assert (card["kind"], card["room"]) == ("gaveup", HEIR)
    assert "continue" in [a["key"] for a in card["actions"] if a["on"]] and asked == [HEIR]
    shut = ib.inbox_answer({"demo": {"open": [row]}}, gates={"room_run": lambda cid: ("no_tree", "its tree is gone")})["cards"][0]
    assert "continue" not in [a["key"] for a in shut["actions"]], "offered only when its door would take it"


def test_the_row_names_the_current_attempt_over_a_room_that_worked_later(tmp_path, monkeypatch):
    _goal(tmp_path, PRED, {"task": DX, "test_green": True})
    _goal(tmp_path, HEIR, {"task": DX, "inherit_of": PRED, "test_green": True})
    row = _dash(tmp_path, monkeypatch, {("demo-proj", DX): HEIR}, _rooms((PRED, "finished", 60), (HEIR, "paused", 3600)))
    assert row["room"]["cid"] == HEIR[:8] and row["recommended_cid"] == HEIR[:8]


def test_a_current_attempt_the_canvas_does_not_list_leaves_the_row_without_a_room_never_another_attempts(tmp_path, monkeypatch):
    _goal(tmp_path, PRED, {"task": DX})
    row = _dash(tmp_path, monkeypatch, {("demo-proj", DX): HEIR}, _rooms((PRED, "finished", 60)))
    assert row["room"] == {} and row["recommended_cid"] == HEIR[:8]


def test_with_no_current_attempt_known_the_room_that_worked_last_still_stands_in(tmp_path, monkeypatch):
    _goal(tmp_path, PRED, {"task": DX})
    _goal(tmp_path, HEIR, {"task": DX})
    row = _dash(tmp_path, monkeypatch, {}, _rooms((PRED, "finished", 3600), (HEIR, "finished", 60)))
    assert row["room"]["cid"] == HEIR[:8]


# --------------------------------------------------------------------- the inbox card and the door: one rule, both sides

def _row(room_cid, current):
    room = {"room_id": room_cid, "cid": room_cid[:8], "status": "finished", "review_verdict": "changes", "auto_fix_rounds": 1,
            "updated": "2026-10-28T05:00:00Z"}
    return {"id": RT, "boxes": 0, "todo": 0, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5, "room": room,
            "recommended_cid": current[:8]}


def test_a_changes_card_names_the_current_attempt_and_its_fix_is_what_the_door_accepts():
    from rigcore.panel import inbox as ib
    import rigcore.admission as admission
    card = ib.inbox_answer({"demo": {"open": [_row(CUR, CUR)]}})["cards"][0]
    assert card["kind"] == "changes" and card["room"] == CUR
    assert "fix" in [a["key"] for a in card["actions"] if a["on"]]
    assert admission.not_current_attempt(card["room"], RT, {RT: CUR}) == ""


def test_a_card_whose_room_is_another_attempt_never_offers_the_fix_the_door_would_refuse():
    # replay of 21b9673e (vbb-tests-schema-roundtrip-fixtures, 2026-10-28 05:09): the card offered "fix" on 21b9673e, the door answered
    # "not the current attempt, the current one is 5071ebbe"
    from rigcore.panel import inbox as ib
    import rigcore.admission as admission
    card = ib.inbox_answer({"demo": {"open": [_row(OTHER, CUR)]}})["cards"][0]
    assert admission.not_current_attempt(card["room"], RT, {RT: CUR})
    assert "fix" not in [a["key"] for a in card["actions"]], "an action the door is certain to refuse is not offered"
    assert {"overrule", "park"} <= {a["key"] for a in card["actions"]}, "the actions whose door takes any attempt stay"


# --------------------------------------------------------------------------------------- the door: never refused on a stale reading

@pytest.fixture()
def door(monkeypatch):
    from rigcore import decide
    calls = {"notes": []}
    monkeypatch.setattr(decide._admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(decide._revfixround, "review_fix_note", lambda row: "fix these")
    monkeypatch.setattr(decide._room, "deliver_review", lambda cid, branch, text, owner=False: calls["notes"].append(cid) or True)
    monkeypatch.setattr(decide._admission, "parked_hold", lambda projects, task, continuing="": ("", ""))
    monkeypatch.setattr(decide._admission, "may_resume", lambda cid, grant=True, operator=False: (True, ""))
    return decide, calls


def test_a_fix_the_cached_reading_would_refuse_is_asked_again_fresh_and_lands(door, monkeypatch):
    decide, calls = door
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_cached", lambda: {RT: OTHER})     # 120 s old: before the card was built
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_fresh", lambda: {RT: CUR})
    state, _text = decide.card_fix(CUR, {"task": RT}, ["demo"], "task/x")
    assert state == "done" and calls["notes"] == [CUR]


def test_the_fresh_reading_confirms_a_refusal_and_a_panel_that_does_not_answer_changes_nothing(door, monkeypatch):
    decide, calls = door
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_cached", lambda: {RT: CUR})
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_fresh", lambda: {RT: CUR})
    state, text = decide.card_fix(OTHER, {"task": RT}, ["demo"], "task/x")
    assert state == "refused" and CUR[:8] in text
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_fresh", lambda: {})
    assert decide.card_fix(OTHER, {"task": RT}, ["demo"], "task/x")[0] == "refused"
    assert calls["notes"] == []


def test_the_fresh_reading_replaces_the_cache_only_when_the_panel_answered(monkeypatch):
    from rigcore.review import sweeps
    monkeypatch.setattr(sweeps, "recommended_attempt_cids", lambda fresh=False: {RT: OTHER})
    assert sweeps.recommended_attempt_cids_cached() == {RT: OTHER}
    monkeypatch.setattr(sweeps, "recommended_attempt_cids", lambda fresh=False: {RT: CUR})
    assert sweeps.recommended_attempt_cids_fresh() == {RT: CUR} and sweeps.recommended_attempt_cids_cached() == {RT: CUR}
    monkeypatch.setattr(sweeps, "recommended_attempt_cids", lambda fresh=False: {})
    assert sweeps.recommended_attempt_cids_fresh() == {} and sweeps.recommended_attempt_cids_cached() == {RT: CUR}


# ------------------------------------------------------------------------------------ the fold: a helper is never the current attempt

def test_a_conflict_resolver_never_outranks_the_attempt_it_resolves_for(monkeypatch):
    # live 2026-10-31: /api/tasks named resolver 5c87b1aa (`conflict_of` a2a909a1, merge_ok, branch task/konflikt-...) as the current
    # attempt of vbb-api-emits-...-s2 over 0061c36f, the attempt on a2a909a1's branch
    from rigcore.panel import taskrows
    monkeypatch.setattr(taskrows, "attempt_preview_state", lambda cid: "")
    task = "vbb-api-emits-contract-save-and-update-structure-s2"
    attempt = {"cid": "0061c36f-0000-4000-8000-000000000001", "project": "demo", "task": task, "updated": 100, "started": 100.0,
               "execution_status": "paused", "test_green": True, "reviewed": True, "review_verdict": "ok", "conflict_of": "", "review_of": ""}
    resolver = dict(attempt, cid="5c87b1aa-0000-4000-8000-000000000002", updated=200, started=200.0, merge_ok=True,
                    conflict_of="a2a909a1-0b47-42c4-9bba-770093c4cb62")
    cards = [resolver, attempt]
    taskrows.fold_task_attempts(cards)
    assert cards == [attempt] and taskrows.current_attempts(cards) == {("demo", task): attempt["cid"]}
    assert [a["cid8"] for a in attempt["attempts"]] == ["5c87b1aa", "0061c36f"], "the resolver is still listed under the task"


# ------------------------------------------------------------------------------------------- the task page names the same attempt

def test_the_task_page_opens_on_the_current_attempt_and_turns_the_fix_off_on_another():
    from rigcore.panel import taskpage as tp
    rooms = [{"room_id": OTHER, "cid": OTHER, "status": "finished", "created": "2026-10-28T06:00:00Z"},
             {"room_id": CUR, "cid": CUR, "status": "finished", "created": "2026-10-28T04:00:00Z", "review_verdict": "changes"}]
    row = _row(CUR, CUR)
    assert tp.default_room(row, rooms) == CUR, "not the newest room: the current attempt"
    on = tp.task_page("demo", RT, row, rooms, {}, {}, current=CUR)
    assert on["review"]["decide"]["fix"] == {"on": True, "off": None} and on["review"]["current_attempt"] == CUR[:8]
    off = tp.task_page("demo", RT, row, rooms, {}, {}, current=OTHER)
    assert off["review"]["decide"]["fix"] == {"on": False, "off": "not_current"}
    assert off["review"]["decide"]["park"]["on"] is True, "only the fix's door wants the current attempt"
