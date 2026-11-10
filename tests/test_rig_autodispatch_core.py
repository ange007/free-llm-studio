"""rig-autodispatch: BUSY_STATES includes waiting_for_confirmation; LANE_STATES counts only running;
the failure breaker trips on 3 bad rooms and not when one good room is among them
(`scheduler_failure_streak` / `room_ended_badly`).
"""


def test_busy_states_includes_waiting_for_confirmation(autodispatch):
    assert "waiting_for_confirmation" in autodispatch.BUSY_STATES
    assert set(autodispatch.BUSY_STATES) == {"running", "starting", "idle", "paused", "waiting_for_confirmation"}


def test_lane_states_counts_only_running(autodispatch):
    assert autodispatch.LANE_STATES == ("running",)
    assert "waiting_for_confirmation" not in autodispatch.LANE_STATES
    assert "idle" not in autodispatch.LANE_STATES


def _dispatched(*cids):
    return [{"cid": cid, "project": "demo", "task": "t-%s" % cid} for cid in cids]


def _room(status, merged=False, commits=0, calls=0):
    return {"status": status, "merged": merged, "calls": calls, "branch": "task/x" if commits or merged else ""}


def test_failure_breaker_trips_on_three_bad_rooms(autodispatch, monkeypatch):
    rooms_by_cid = {
        "bad1": _room("error"),
        "bad2": _room("finished", commits=0),   # finished, no commit on its branch
        "bad3": _room("error"),
    }
    autodispatch.commits_ahead = lambda project, branch: 0
    judged = autodispatch.scheduler_failure_streak(_dispatched("bad1", "bad2", "bad3"), rooms_by_cid)
    assert len(judged) == 3
    assert all(bad for _cid, _project, _task, bad, _why in judged)


def test_failure_breaker_does_not_trip_with_one_good_room_among_three(autodispatch):
    rooms_by_cid = {
        "bad1": _room("error"),
        "good": _room("finished", merged=True),
        "bad3": _room("error"),
    }
    autodispatch.commits_ahead = lambda project, branch: 0
    judged = autodispatch.scheduler_failure_streak(_dispatched("bad1", "good", "bad3"), rooms_by_cid)
    bads = [bad for _cid, _project, _task, bad, _why in judged]
    assert bads == [True, False, True]
    assert not all(bads)


def test_failure_breaker_skips_a_room_still_busy(autodispatch):
    """A room still in BUSY_STATES is never judged at all - a short history simply cannot trip the
    breaker yet."""
    rooms_by_cid = {"running1": _room("running"), "bad1": _room("error"), "bad2": _room("error")}
    autodispatch.commits_ahead = lambda project, branch: 0
    judged = autodispatch.scheduler_failure_streak(_dispatched("running1", "bad1", "bad2"), rooms_by_cid)
    assert [cid for cid, *_ in judged] == ["bad1", "bad2"]


def test_failure_breaker_reads_only_the_last_three_dispatched(autodispatch):
    rooms_by_cid = {"g1": _room("finished", merged=True), "g2": _room("finished", merged=True),
                    "g3": _room("finished", merged=True), "bad": _room("error")}
    autodispatch.commits_ahead = lambda project, branch: 0
    judged = autodispatch.scheduler_failure_streak(_dispatched("bad", "g1", "g2", "g3"), rooms_by_cid)
    assert [cid for cid, *_ in judged] == ["g1", "g2", "g3"]
    assert all(not bad for *_rest, bad, _why in judged)
