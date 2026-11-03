"""The caps on rooms are the rig's waits, not "the rig gave up" cards (task lifecycle plan, step B, 2026-11-03).

Measured on CT 109: 16 of 20 inbox cards said "gave up", 3 of them a cap (`attempts`, `attempts_day`) - counters a dead room had filled - and 33 of the
48 open park entries no longer held their task but were still listed. Now (`lifecycle.caps_are_waits`, default on): a cap counts only the rooms that
worked (`attempts.worked`), it is a `waiting` hold whose next actor is the rig (`panel.states`), a wait older than `parked.WAIT_DIGEST_DAYS` is in the
inbox's `digest` for the operator and never a card, `cause.decide_end` writes no cap park, and `parkclose.list_parks` lists only parks that hold.
"""
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import cause, editsig, parkclose, parked, roomburn, taskfile
import rigcore.panel.inbox as inbox
import rigcore.panel.states as states

NOW = 2_000_000_000.0
TEXT = "---\nid: t\nacceptance: x\n---\n# T\n\nDo it.\n"


@pytest.fixture(autouse=True)
def _caps_are_waits(monkeypatch):
    monkeypatch.setattr(parked, "caps_wait", lambda: True)


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _room(i, at, worked=True):
    row = {"_cid": "room%04d-x" % i, "task": "t", "project": "p", "created": _iso(at), "branch": "task/t-%d" % i}
    if worked:
        row["checkpoint_heads"] = ["abc%d" % i]
    return row


def hold(folder, rows, parks=None, cleared=None, now=NOW):
    return parked.owner_hold_detail(list(rows), parks or {}, "p", "t", cleared, folder=str(folder), sig=taskfile.brief_sig(TEXT), now=now)


def test_dead_rooms_do_not_fill_the_per_version_cap_and_a_full_one_is_the_rigs_wait(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    for _ in range(cause.ATTEMPTS_PER_SIG):
        editsig.note_room(folder, "p", "t")
    dead = [_room(i, NOW - 5000 + i, worked=i < 2) for i in range(cause.ATTEMPTS_PER_SIG)]
    assert hold(tmp_path, dead) == ("", ""), "two rooms worked, four were made and removed: under the cap"
    kind, why = hold(tmp_path, [_room(i, NOW - 5000 + i) for i in range(cause.ATTEMPTS_PER_SIG)])
    assert kind == cause.PARK_ATTEMPTS and why.startswith("waits (attempts)") and "parked for the owner" not in why


def test_the_day_cap_counts_only_rooms_that_worked_and_says_when_it_lifts(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    rows = []
    for i in range(cause.ATTEMPTS_PER_DAY):
        roomburn.note(folder, "opened", "room%04d-x" % i, "", "p", "t", now=NOW - 3600 + i)
        rows.append(_room(i, NOW - 3600 + i, worked=i > 0))
    assert hold(tmp_path, rows)[0] == "", "one of the four never ran"
    rows[0]["outcome"] = "partial"
    kind, why = hold(tmp_path, rows)
    assert kind == cause.PARK_ATTEMPTS_DAY and "lifts by itself at" in why and time.strftime("%Y-%m-%d %H:%M", time.gmtime(NOW - 3600 + 86400)) in why


def test_a_stored_cap_park_holds_nothing_and_the_switch_off_brings_the_owner_park_back(tmp_path, monkeypatch):
    editsig.observe(str(tmp_path), "p", "t", taskfile.brief_sig(TEXT), now=1)
    parks = {"p/t": {"kind": cause.PARK_ATTEMPTS, "why": "6 rooms", "cid": "aaaaaaaa", "branch": "", "at": NOW - 99}}
    assert hold(tmp_path, [], parks)[0] == "", "a cap is a counter read now, never a park a dead room once filled"
    monkeypatch.setattr(parked, "caps_wait", lambda: False)
    assert hold(tmp_path, [], parks)[0] == cause.PARK_ATTEMPTS


def test_the_cause_rules_write_no_cap_park_when_the_caps_are_waits():
    led = {"version_rooms": cause.ATTEMPTS_PER_SIG, "day_rooms": cause.ATTEMPTS_PER_DAY}
    assert cause.decide_end(cause.EMPTY, cause.NO_GATE, led)["park_kind"] == cause.PARK_ATTEMPTS, "the old rule, the switch off"
    step = cause.decide_end(cause.EMPTY, cause.NO_GATE, dict(led, caps_by_hold=True))
    assert step["action"] == cause.RETRY_RUNG and not step["park_kind"]


def test_a_cap_wait_is_the_rigs_line_and_an_old_one_is_in_the_operator_digest_never_a_card():
    rows = [_room(1, NOW - 600)]
    fresh = dict({"kind": cause.PARK_ATTEMPTS_DAY, "reason": "waits (attempts_day)"}, **parked.wait_fields(cause.PARK_ATTEMPTS_DAY, rows, "p", "t", NOW))
    assert fresh["wait"] and not fresh["old"]
    answer = states.task_state({"id": "t", "owner_hold": fresh}, {"status": "finished"})
    assert (answer["state"], answer["next_actor"], answer["reason"]["code"]) == ("waiting", "rig", "cap_wait")
    old = parked.wait_fields(cause.PARK_ATTEMPTS, [_room(1, NOW - 8 * 86400)], "p", "t", NOW)
    assert old["old"]
    got = inbox.inbox_answer({"p": {"open": [{"id": "t", "owner_hold": dict({"kind": cause.PARK_ATTEMPTS, "reason": "waits"}, **old)}]}}, now=NOW)
    assert got["cards"] == [] and got["gaveup"] == 0
    assert [(line["task"], line["reason"]["code"]) for line in got["digest"]] == [("t", "wait_old")] and got["rig"] == got["digest"]
    assert parked.wait_fields("ladder", rows, "p", "t", NOW) == {}, "a park of the owner's stays the owner's card"


def test_list_parks_lists_only_the_parks_that_hold(tmp_path, monkeypatch):
    folder, root = tmp_path / "goals", tmp_path / "projects"
    (root / "p" / "docs" / "TASKS").mkdir(parents=True)
    folder.mkdir()
    for task in ("held", "lifted"):
        (root / "p" / "docs" / "TASKS" / (task + ".md")).write_text(TEXT.replace("id: t", "id: " + task), encoding="utf-8")
        parked.park(str(folder), "p", task, "same_red", "the reason", "aaaaaaaa", "task/x", now=NOW - 500)
    monkeypatch.setattr(parked, "cleared_since", lambda f, r, p, task: NOW if task == "lifted" else None)
    listed = parkclose.list_parks(str(folder), str(root), rows=[])
    assert [p["task"] for p in listed] == ["held"] and listed[0]["active"]
    assert sorted(p["task"] for p in parkclose.list_parks(str(folder), str(root), include_closed=True, rows=[])) == ["held", "lifted"]
    monkeypatch.setattr(parked, "caps_wait", lambda: False)
    old = {p["task"]: p["active"] for p in parkclose.list_parks(str(folder), str(root), rows=[])}
    assert old == {"held": True, "lifted": False}, "the switch off: listed as inactive, as before"
