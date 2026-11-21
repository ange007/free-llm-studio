"""I2 round 7: the ledger never reads a room by an alias its key was never minted under, a resumed room's spend is read afresh, and the owner can let a run
held for an unreadable spend go on.

Pinned here (offline, no gateway, no canvas):
  * a room of no task whose mint FAILED carries the refusal in a record field (`ladder.KEY_REFUSED`, no tag); given a task later (its branch name) it is
    keyless to the ledger - no derived alias reads $0 for it. A record a stamping rig made (`ladder.KEY_STAMP`) is never given a derived alias either;
    an older record still is
  * an operator's resume: a settled total of a room that is live again is not merged back from the record - settle $5, resume, spend to $8, end, and the
    next read counts $8, not $5
  * the owner's `cleared_on`, first seen AFTER the run was first held for an unreadable spend, lifts that hold for the run (recorded with its reason);
    a clearance already in the file when the hold began lifts nothing
  * a `null` canvas answer is an unknown room (its task is not known to be none), never "read, no tags"
  * the set-aside records' memo is keyed by the folder without a trailing slash, forgets a file that went and stays bounded
"""
import json
import time

import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.i18n as i18n
import rigcore.common.ladder as ladder
import rigcore.common.runstate as runstate
import rigcore.dispatch as dispatch
import rigcore.roomtask as roomtask

TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"
CLEARED = "---\ntitle: T\nlane: code\nscout: skip\ncleared_on: 2026-11-19\n---\nbody\n"
PAID = lambda lane: False                                           # noqa: E731


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "100")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    budget._TOLD.clear()
    runstate.ensure_run("P", "T", TEXT)
    return tmp_path


def _post(spends, seen=None):
    def post(url, token, alias, since, timeout):
        if seen is not None:
            seen.append(alias)
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[spends.get(alias, 0.0), alias]]}, ""
    return post


def _ask(world, rows, post, task="T", text=TEXT):
    return budget.admit_run("P", task, rows, text=text, post=post, lane_free=PAID, records_dir=str(world / "goals"))


def _usage(task="T"):
    return runstate.read_run("P", task)["usage"]


# ---------------------------------------------------------------------------------------------- 1: a refused key is never guessed

def test_a_taskless_room_whose_mint_failed_and_later_got_a_task_is_keyless_not_read_by_a_guessed_alias(world):
    fields = dispatch.room_keyed_fields("", {"keyed": "", "key_why": "the gateway did not answer"})
    assert fields == {ladder.KEY_STAMP: ladder.KEY_STAMP_VERSION, ladder.KEY_REFUSED: "no: the gateway did not answer"}
    assert "keyed" not in fields                                                   # no `no: ...` tag on an owner's chat
    record = dict(fields, _cid="abcdef12-3456-7890", project="P", created=time.time() + 1)
    record["task"] = "T"                                                           # later: `handover.backfill_task_from_branch` / `gate.check.task_facts`
    seen = []
    hold, why = _ask(world, [record], _post({}, seen))
    assert hold is True and "could not be read" in why and "abcdef12" in why       # keyless: its spend cannot be told
    assert "room-abcdef12-T" not in seen                                           # never read by an alias its key was never minted under


def test_a_stamped_record_without_a_key_is_never_given_a_derived_alias_and_an_older_one_still_is():
    old = {"_cid": "abcdef12-3456", "task": "T", "project": "P"}
    stamped = dict(old, _cid="12345678-9abc", **{ladder.KEY_STAMP: 1})
    out = budget._with_keys([old, stamped], {})
    assert out[0]["keyed"] == "room-abcdef12-T" and "_derived" not in out[0]      # made before every record carried `keyed`
    assert not out[1].get("keyed") and budget._keyless(out[1])                     # made by a rig that writes it: none was minted
    refused_on_rung = {"_cid": "c", ladder.KEY_REFUSED: "no: " + ladder.RUNG_KEY_WHY}
    assert budget._keyless(refused_on_rung) is False and budget._rung_rooms([refused_on_rung]) == {"c"}


def test_the_stamp_is_written_before_the_create_with_the_lineage():
    source = open(dispatch.__file__, encoding="utf-8").read()
    start = source.index("def _create_canvas_room")   # start_conversation is cut into phases: the create is in this one
    body = source[start:source.index("\ndef ", start + 10)]
    assert "_ladder.KEY_STAMP: _ladder.KEY_STAMP_VERSION" in body and "room_keyed_fields(room_task, created)" in body


# ---------------------------------------------------------------------------------------------- 2: an operator's resume

def test_settle_five_resume_spend_to_eight_end_and_the_next_read_counts_eight(world, monkeypatch):
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)
    ended = {"_cid": "c1", "task": "T", "project": "P", "created": time.time() + 1, "keyed": "room-c1-T", "closed": "true"}
    live = {k: v for k, v in ended.items() if k != "closed"}
    assert _ask(world, [ended], _post({"room-c1-T": 5.0})) == (False, "")
    assert _usage()["settled"]["keys"]["room-c1-T"][0] == pytest.approx(5.0)
    assert _ask(world, [live], _post({"room-c1-T": 8.0})) == (False, "")         # the operator resumed it: read live
    usage = _usage()
    assert usage["spend"] == pytest.approx(8.0) and usage["reopened"] == ["room-c1-T"]
    assert "room-c1-T" not in (usage.get("settled") or {}).get("keys", {})        # the old $5 is not merged back under the record's lock
    assert _ask(world, [ended], _post({"room-c1-T": 8.0})) == (False, "")        # it ended again
    assert _usage()["spend"] == pytest.approx(8.0)
    seen = []
    assert _ask(world, [ended], _post({"room-c1-T": 999.0}, seen)) == (False, "")
    assert seen == [] and _usage()["spend"] == pytest.approx(8.0)                 # the next read counts the kept $8, not $5


def test_merge_drops_a_reopened_total_and_keeps_the_rest():
    old = {"since": 100.0, "settled": {"since": 100.0, "keys": {"a": [5.0, 3, 1.0], "b": [0.2, 1, 1.0]}}}
    new = {"since": 100.0, "reopened": ["a"]}
    assert budget._merge_usage(old, new)["settled"]["keys"] == {"b": [0.2, 1, 1.0]}
    again = {"since": 100.0, "reopened": ["a"], "settled": {"since": 100.0, "keys": {"a": [8.0, 4, 2.0]}}}
    assert budget._merge_usage(old, again)["settled"]["keys"]["a"] == [8.0, 4, 2.0]      # a total the new read itself kept stands


# ---------------------------------------------------------------------------------------------- 3b: the owner lifts an unread hold

def _keyless_room():
    return {"_cid": "dead0000-1", "task": "T", "project": "P", "created": time.time() + 1, "keyed": "no: the shared key"}


def test_the_owners_cleared_on_lifts_an_unread_spend_hold_for_the_run(world):
    hold, why = _ask(world, [_keyless_room()], _post({}))
    assert hold is True and "could not be read" in why and i18n.t("budget.unread_hint") in why      # the hold says how the owner lifts it
    held_at = _usage()["unread_held"]["at"]
    assert _ask(world, [_keyless_room()], _post({}))[0] is True                   # nothing cleared: still held
    time.sleep(0.01)
    assert _ask(world, [_keyless_room()], _post({}), text=CLEARED) == (False, "")   # the owner wrote a dated `cleared_on:` after the hold began
    lifted = _usage()["unread_lifted"]
    assert lifted["cleared"] > held_at and "no key of its own" in lifted["why"]
    assert lifted["said"] == i18n.t("budget.unread_lifted", project="P", task="T", why=lifted["why"][:160])
    assert _ask(world, [_keyless_room()], _post({}), text=CLEARED) == (False, "")   # ...for the run: the next ask too
    assert _usage()["unread_held"]["at"] == held_at                                # the first hold of the window is kept


def test_a_clearance_already_in_the_file_when_the_hold_began_lifts_nothing(world):
    runstate.ensure_run("P", "T2", CLEARED)
    room = dict(_keyless_room(), task="T2")
    assert _ask(world, [room], _post({}), task="T2", text=CLEARED)[0] is True
    time.sleep(0.01)
    assert _ask(world, [room], _post({}), task="T2", text=CLEARED)[0] is True       # the same value: dated before the hold
    assert "unread_lifted" not in _usage("T2")


def test_a_proven_spend_over_the_ceiling_is_not_lifted_by_the_unread_path(world, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "1")
    rooms = [_keyless_room(), {"_cid": "c2", "task": "T", "project": "P", "created": time.time() + 2, "keyed": "room-c2-T"}]
    _ask(world, rooms, _post({}))
    time.sleep(0.01)
    hold, why = _ask(world, rooms, _post({"room-c2-T": 2.0}), text=CLEARED)
    assert hold is True and "reached" in why                                       # the proven part reached the ceiling: the park's own lift applies, not this one


# ---------------------------------------------------------------------------------------------- 6: a null canvas answer

def test_a_null_canvas_answer_is_an_unknown_room(monkeypatch):
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: None)
    assert admission._room_tags("cid") is None
    monkeypatch.setattr(roomtask._records, "lineage_task", lambda cid, row=None: "")
    assert roomtask.room_task_or_tag("cid", {}) is roomtask.UNKNOWN
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: None)
    assert admission.room_task_subject("cid") == (None, [])
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(admission._budget, "reads_locally", lambda: True)
    assert admission.room_budget_hold("cid", lane="last-chance") == admission.NO_TASK      # not known to be none: held


# ---------------------------------------------------------------------------------------------- 7: the set-aside records' memo

def test_the_gone_memo_is_keyed_without_a_trailing_slash_forgets_a_file_that_went_and_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "_GONE_MEMO", {"/elsewhere/x.goal.json.gone": (1.0, {}), "/elsewhere/y.goal.json.gone": (1.0, {})})
    folder = tmp_path / "goals"
    folder.mkdir()
    for name in ("a", "b"):
        (folder / (name + budget.GONE_SUFFIX)).write_text(json.dumps({"task": "T", "project": "P"}), encoding="utf-8")
    monkeypatch.setattr(budget, "GONE_MEMO_MAX", 3)
    assert {r["_cid"] for r in budget._gone_rows(str(folder) + "/")} == {"a", "b"}
    assert set(budget._GONE_MEMO) == {str(folder / ("a" + budget.GONE_SUFFIX)), str(folder / ("b" + budget.GONE_SUFFIX))}   # bounded: the other folder's went
    (folder / ("a" + budget.GONE_SUFFIX)).unlink()
    assert [r["_cid"] for r in budget._gone_rows(str(folder) + "/")] == ["b"]
    assert list(budget._GONE_MEMO) == [str(folder / ("b" + budget.GONE_SUFFIX))]             # a file that went is forgotten, whatever the spelling
