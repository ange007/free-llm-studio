"""A room that cannot hand its task to an heir must not open an heir an hour (docs/TASKS rig-bridge-2026-10-04-seven-php-
foundation-rooms-in-eight-hours-wrote-no-code).

Measured 2026-10-04 on libs/php-foundation, task pf-03: room 70993e8b outgrew its history, so every pass of the ceiling
handover (and of the clean round) created an heir, found it could not stand on the task's branch, deleted it and went on
as it was. The only memory of the failure was `_HANDOVER_RETRY_AT`, ten minutes, in the bridge's process memory: seven
heirs in eight hours, none with code. `rigcore.common.places` (b4d6ac8) does not see them: an heir replaces its
predecessor inside its place and is deliberately not checked.

The replay drives the real `maybe_auto_handover` against a real scratch repository whose predecessor tree will not let go
(`git worktree lock`, the same shape the live release failure has), once an hour of fake clock, and counts the heirs the
canvas was asked for. Before the fix every pass created one; now the second identical failure holds the handover, in the
predecessor's record, until the reason changes. The rest are the rules themselves and the per-task-per-day count.
"""
import json
import time

import conftest
import pytest
from rigcore.common import handover_hold as hold
from rigcore.common import roomburn
from test_ceiling_handover_keeps_one_branch import _base_row, _env, _git, _p, _scratch, _wire_common

NOW = 1791120000.0
BRANCH = "task/libs-php-foundation-pf-03-92ef9061"


# ------------------------------------------------------------------ the rule, with no I/O

def test_the_first_failure_waits_ten_minutes_and_the_same_one_twice_holds_until_the_branch_changes():
    row = {"branch": BRANCH}
    assert hold.ready(row, NOW) == (True, "")
    assert hold.failed(row, "handover_switch_failed", BRANCH, "stayed on openhands/x", NOW) is False
    assert hold.ready(row, NOW + 599) == (False, "wait") and hold.ready(row, NOW + 601) == (True, "")
    assert hold.failed(row, "handover_switch_failed", BRANCH, "stayed on openhands/y", NOW + 3600) is True
    assert row["handover_hold"]["branch"] == BRANCH and row["handover_hold"]["n"] == 2
    assert hold.ready(row, NOW + 3600 + hold.BRANCH_HOLD_SECONDS - 1) == (False, "held"), "only the hold's own lapse (BRANCH_HOLD_SECONDS) lifts it"
    assert hold.ready(row, NOW + 3600 + hold.BRANCH_HOLD_SECONDS + 1) == (True, "")
    assert hold.failed(row, "handover_switch_failed", BRANCH, "again", NOW + 7000) is False, "the hold is set once"
    row["branch"] = "task/another-branch"                             # the reason changed
    assert hold.ready(row, NOW + 8000) == (True, "")
    hold.cleared(row)
    assert "handover_hold" not in row and "handover_fails" not in row


def test_two_different_failures_do_not_hold_and_a_failure_that_opened_no_room_never_does():
    row = {"branch": BRANCH}
    hold.failed(row, "handover_switch_failed", BRANCH, "", NOW)
    assert hold.failed(row, "handover_release_failed", BRANCH, "", NOW + 700) is False
    for i in range(5):
        assert hold.failed(row, "handover_create_failed", BRANCH, "500", NOW + 1000 * i) is False
    assert "handover_hold" not in row and len(row["handover_fails"]) == hold.FAILS_KEPT


# ------------------------------------------------------------------ the ledger and the count

def test_the_ledger_counts_the_last_day_per_task_and_survives_garbage(tmp_path):
    snaps = str(tmp_path)
    for i in range(4):
        roomburn.note(snaps, "opened", "heir-%d" % i, "pred", "libs/php-foundation", "pf-03", NOW + i)
        roomburn.note(snaps, "empty", "heir-%d" % i, "pred", "libs/php-foundation", "pf-03", NOW + i)
    roomburn.note(snaps, "empty", "old", "pred", "libs/php-foundation", "pf-03", NOW - 2 * 86400)
    roomburn.note(snaps, "empty", "other", "pred", "vicus", "v-1", NOW)
    with open(tmp_path / roomburn.LEDGER, "a", encoding="utf-8") as handle:
        handle.write("not json\n[1]\n{}\n")
    got = roomburn.of_task(snaps, NOW + 60)
    assert got == {("libs/php-foundation", "pf-03"): {"opened": 4, "empty": 4}, ("vicus", "v-1"): {"opened": 0, "empty": 1}}
    assert roomburn.of_task(str(tmp_path / "nowhere"), NOW) == {}, "no ledger, no count, no error"


def test_a_ledger_that_grows_is_cut_to_the_last_two_days(tmp_path, monkeypatch):
    monkeypatch.setattr(roomburn, "KEEP_BYTES", 400)
    for i in range(12):
        roomburn.note(str(tmp_path), "empty", "r%d" % i, "p", "proj", "t", NOW - 3 * 86400 + i)
    roomburn.note(str(tmp_path), "empty", "fresh", "p", "proj", "t", NOW)
    rooms = [e["room"] for e in roomburn.read(str(tmp_path))]
    assert rooms[-1] == "fresh" and len(rooms) < 13 and not any(r.startswith("r") for r in rooms[:-1])


# ------------------------------------------------------------------ the replay of 2026-10-04

def _replay(tmp_path, monkeypatch, passes):
    """`passes` hourly passes of the ceiling handover over a predecessor whose tree will not be released.
    Returns (heirs the canvas was asked for, module, predecessor's cid, scratch)."""
    scratch = _scratch(tmp_path)
    cid = "predecessor-70993e8b"
    _git(scratch["project_root"], "worktree", "lock", str(scratch["predecessor_path"]), "--reason", "still running")
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    _wire_common(module, router, scratch, cid, "heir-0")
    heirs = []

    def start(*args, **kwargs):
        heir = "heir-%d" % len(heirs)
        heirs.append(heir)
        router.routes["oh_get:/conversations/%s" % heir] = {"workspace": {"working_dir": _p(scratch["heir_native_path"])}}
        return {"id": heir}

    module.start_conversation = start
    module.resume_or_push = lambda c, restore=False: True
    module.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    monkeypatch.setattr(module.requests, "delete", lambda url, **kw: None)
    module.save_goal(cid, _base_row(scratch))
    clock = [NOW]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for _ in range(passes):
        module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running")
        clock[0] += 3600                                              # the live cadence: one heir an hour
    return heirs, module, cid, scratch


def test_a_predecessor_that_cannot_let_go_gets_two_heirs_not_one_an_hour(tmp_path, monkeypatch):
    heirs, module, cid, scratch = _replay(tmp_path, monkeypatch, passes=7)
    assert len(heirs) == hold.HOLD_AFTER, "seven hourly passes opened %s" % heirs
    row = module.recall_goal(cid)
    assert row["handover_hold"]["kind"] == "handover_release_failed" and row["handover_hold"]["branch"] == scratch["branch"]
    assert [f["kind"] for f in row["handover_fails"]] == ["handover_release_failed"] * 2
    # the count the panel reads: two rooms thrown away empty, on the task the branch names (the OPENING is recorded by `dispatch.start_conversation`, stubbed here)
    assert roomburn.of_task(module.SNAP_DIR, NOW + 8 * 3600) == {(scratch["project"], "fix-thing"): {"opened": 0, "empty": 2}}
    notices = [json.loads(line).get("telegram") for line in open(module.GATE_NOTICES, encoding="utf-8").read().splitlines() if line.strip()]
    assert notices.count("handover_release_failed") == 1 and notices.count("handover_held") == 1


def test_the_hold_survives_a_bridge_restart_because_it_is_in_the_record(tmp_path, monkeypatch):
    heirs, module, cid, scratch = _replay(tmp_path, monkeypatch, passes=3)
    assert len(heirs) == 2
    fresh, router = conftest.load_bridge(tmp_path, env=_env(scratch))             # a new process: no memory but the record
    _wire_common(fresh, router, scratch, cid, "heir-x")
    fresh.start_conversation = lambda *a, **kw: pytest.fail("a held handover opened a room")
    fresh.second_ceiling_reached = lambda c, row: ("600 головних викликів (>= 600)", "age")
    assert fresh.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") is None
    assert fresh.recall_goal(cid)["handover_hold"]["n"] == 2
