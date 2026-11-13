"""2026-10-20/21, CT 109, the bridge's log: 9,877 "events: stopped at 4 pages", 2,385 "теку задачі ... не запитав ... 404" (a reviewer's, for a deleted task: rooms 390b9585 and
9211a2a2, 456 and 429 times in 24 h), 1,636 "кімнату зупинив оператор" and 685 "ціль не вертаю" - the same few dead rooms (finished, errored or stopped by the operator, a
conversation the canvas had deleted) walked on every poll, each walk up to four pages of canvas events, each refusal logged again. The signals the owner needs sat in that
noise. A room nothing moves is asked again after a growing wait, a refusal that stands is said when its reason changes, and a deleted conversation's 404 is said once.
Tier 1, no network."""
import types

import pytest

import rigcore.canvas as canvas
import rigcore.git as rig_git
import rigcore.loop as loop
import rigcore.supervise.stall as stall


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(loop, "time", fake)                          # the loop's own reference only: nothing else in the process sees the fake
    loop._ACTIVE.clear(), loop._LAST_EVENT.clear(), loop._QUIET_SINCE.clear()
    yield fake
    loop._ACTIVE.clear(), loop._LAST_EVENT.clear(), loop._QUIET_SINCE.clear()


def test_a_settled_room_is_asked_after_half_the_time_it_has_been_quiet_between_the_base_and_the_cap():
    assert loop.settled_gap(0, 15, 900) == 15
    assert loop.settled_gap(100, 15, 900) == 50
    assert loop.settled_gap(10_000, 15, 900) == 900


def test_default_settled_poll_cap_is_fifteen_minutes():
    assert loop._config.POLL_SETTLED_CAP == 900


@pytest.mark.parametrize("status", ["finished", "error", "stuck", "paused"])
def test_a_room_nothing_moves_is_polled_less_and_less(clock, status):
    gaps = []
    for _ in range(14):
        gaps.append(loop.poll_backoff("room:aaaa", status, fresh=False))
        clock.now += gaps[-1]
    assert gaps[0] == loop._config.POLL_DONE and gaps == sorted(gaps), gaps
    assert gaps[-1] == loop._config.POLL_SETTLED_CAP, "a webhook still wakes it at once; the poll is only the net"
    assert gaps[-1] > gaps[0] * 5


def test_a_new_event_or_a_room_that_works_again_starts_the_wait_over(clock):
    for _ in range(6):
        clock.now += loop.poll_backoff("room:aaaa", "finished", fresh=False)
    assert loop.poll_backoff("room:aaaa", "finished", fresh=False) > loop._config.POLL_DONE
    assert loop.poll_backoff("room:aaaa", "finished", fresh=True) == max(loop._config.POLL_RUNNING, loop._config.POLL_PER_ACTIVE)
    assert "room:aaaa" not in loop._QUIET_SINCE
    assert loop.poll_backoff("room:aaaa", "finished", fresh=False) == loop._config.POLL_DONE, "a fresh event cleared the quiet clock"
    clock.now += 600
    loop.poll_backoff("room:aaaa", "running", fresh=False)
    assert "room:aaaa" not in loop._QUIET_SINCE and loop.poll_backoff("room:aaaa", "paused", fresh=False) == loop._config.POLL_DONE


def test_a_running_room_is_still_polled_at_the_running_pace(clock):
    assert loop.poll_backoff("room:bbbb", "running", fresh=False) == max(loop._config.POLL_RUNNING, loop._config.POLL_PER_ACTIVE)


# ---- the page cap is said once, the 404 of a deleted conversation is said once

def test_the_four_page_stop_is_said_once_per_room_and_kinds_not_every_five_minutes(monkeypatch):
    said, now = [], [5_000_000.0]
    monkeypatch.setattr(canvas, "events_target", lambda cid: cid)
    monkeypatch.setattr(canvas, "oh_get", lambda path, **kw: {"items": [{"timestamp": "2026-10-21T00:00:00", "kind": "MessageEvent"}], "next_page_id": "more"})
    monkeypatch.setattr(canvas._common, "log", lambda *a, **kw: said.append(a))
    monkeypatch.setattr(canvas, "time", types.SimpleNamespace(time=lambda: now[0]))
    canvas._PAGE_TOLD.clear()
    for _ in range(3):
        canvas.fetch_events("227e5ba4-0000-0000-0000-000000000000", limit=100)
        now[0] += 301                                               # the old window: it was said again each time
    assert len([a for a in said if a[0] == "events:"]) == 1
    now[0] += canvas.PAGE_TOLD_TTL_S
    canvas.fetch_events("227e5ba4-0000-0000-0000-000000000000", limit=100)
    assert len([a for a in said if a[0] == "events:"]) == 2, "said again after the long window"
    canvas._PAGE_TOLD.clear()


def test_the_404_of_a_deleted_conversation_is_asked_and_said_once(monkeypatch):
    said, asked, now = [], [], [6_000_000.0]

    def gone(path, **kw):
        asked.append(path)
        raise RuntimeError("GET %s -> 404 {\"detail\":\"Not Found\"}" % path)
    monkeypatch.setattr(rig_git._canvas, "oh_get", gone)
    monkeypatch.setattr(rig_git._common, "log", lambda *a, **kw: said.append(a))
    monkeypatch.setattr(rig_git, "time", types.SimpleNamespace(time=lambda: now[0]))
    rig_git._HOME_GONE.clear()
    for _ in range(5):
        assert rig_git.task_home("390b9585-e7e9-4e9c-9c95-e4caaba2b743", row={}) == ""
        now[0] += 60
    assert len(asked) == 1 and len(said) == 1, (asked, said)
    now[0] += rig_git.HOME_GONE_TTL_S
    rig_git.task_home("390b9585-e7e9-4e9c-9c95-e4caaba2b743", row={})
    assert len(asked) == 2 and len(said) == 1, "asked again once the window passed (it may only have been restarting), still said once"
    rig_git._HOME_GONE.clear()


def test_a_connection_error_is_still_said_every_time_it_happens(monkeypatch):
    said = []

    def down(path, **kw):
        raise RuntimeError("GET %s -> ConnectionError" % path)
    monkeypatch.setattr(rig_git._canvas, "oh_get", down)
    monkeypatch.setattr(rig_git._common, "log", lambda *a, **kw: said.append(a))
    rig_git._HOME_GONE.clear()
    rig_git.task_home("390b9585-0000-0000-0000-000000000000", row={})
    rig_git.task_home("390b9585-0000-0000-0000-000000000000", row={})
    assert len(said) == 2, "only a 404 (the conversation is gone) is cached: a canvas that is down is news every time"


# ---- a goal that cannot be returned is asked again after a growing wait and said when its reason changes

def _redrive_world(monkeypatch, refusal):
    said, reads = [], []
    monkeypatch.setattr(stall._records, "recall_goal", lambda cid: {"objective": "do it", "projects": ["p"], "redrives": 0})
    monkeypatch.setattr(stall._records, "plan_names", lambda objective: ["a"])
    monkeypatch.setattr(stall._records, "open_plan_items", lambda projects, names: 3)
    monkeypatch.setattr(stall._room, "fatal_stop", lambda evs: "")
    monkeypatch.setattr(stall._canvas, "fetch_events", lambda cid, **kw: reads.append(cid) or [])
    monkeypatch.setattr(stall._admission, "may_resume", lambda cid: (False, refusal))
    monkeypatch.setattr(stall._common, "log", lambda *a, **kw: said.append(a))
    stall._REDRIVE_WAIT._rows.clear()
    stall._REDRIVE_WAIT._said.clear()
    return said, reads


def test_a_room_the_operator_stopped_is_not_read_and_not_logged_on_every_poll(monkeypatch):
    said, reads = _redrive_world(monkeypatch, stall._admission.OPERATOR_STOPPED)
    for _ in range(6):
        assert stall.maybe_redrive_goal("room:52577c4c", "52577c4c-0000-0000-0000-000000000000", 1, 2) is False
    assert len(reads) == 1, "the 4-page read of its events happened once, then the wait"
    assert len([a for a in said if a[0] == "ціль не вертаю:"]) == 1


def test_a_refusal_that_changes_is_said_again_and_a_free_place_clears_the_wait(monkeypatch):
    said, _reads = _redrive_world(monkeypatch, stall._admission.OPERATOR_STOPPED)
    cid = "52577c4c-0000-0000-0000-000000000000"
    stall.maybe_redrive_goal("room:x", cid, 1, 2)
    monkeypatch.setattr(stall._admission, "may_resume", lambda c: (False, "лейни зайняті: 4 з 4"))
    stall._REDRIVE_WAIT._rows.clear()                                # the wait of the first reason is over
    stall.maybe_redrive_goal("room:x", cid, 1, 2)
    assert [a[1] for a in said if a[0] == "ціль не вертаю:"] == ["52577c4c: %s" % stall._admission.OPERATOR_STOPPED, "52577c4c: лейни зайняті: 4 з 4"]
    stall._REDRIVE_WAIT.miss(cid, "x")
    monkeypatch.setattr(stall._admission, "may_resume", lambda c: (True, ""))
    monkeypatch.setattr(stall._records, "set_goal", lambda c, note: True)
    monkeypatch.setattr(stall._records, "bump_goal", lambda c, row: None)
    stall._REDRIVE_WAIT._rows[cid]["next"] = 0                      # due
    stall.maybe_redrive_goal("room:x", cid, 1, 2)
    assert stall._REDRIVE_WAIT.due(cid) and cid not in stall._REDRIVE_WAIT._rows


# ---- an errored room the operator stopped is not resumed on every poll

def _poll(status="error"):
    return types.SimpleNamespace(status=status, evs=[], ids=("room:abcd1234", "abcd1234-0000-0000-0000-000000000000", 1, 2))


@pytest.mark.parametrize("held, tried", [({"operator_stopped": {"at": 1, "why": "panel stop"}}, False), ({}, True), (None, True)])
def test_recovery_is_not_tried_for_a_room_the_operator_stopped(monkeypatch, held, tried):
    calls = []
    monkeypatch.setattr(loop._records, "peek_goal", lambda cid, *a: held)
    monkeypatch.setattr(loop._stall, "recover_conversation", lambda *a: calls.append("recover") or True)
    monkeypatch.setattr(loop._canvas, "find_conversation", lambda short: {})
    monkeypatch.setattr(loop._stall, "report_finished", lambda *a, **kw: calls.append("report"))
    loop._recover_failed(_poll())
    assert ("recover" in calls) is tried
    assert tried or calls == ["report"], "the owner still gets the failure notice"
