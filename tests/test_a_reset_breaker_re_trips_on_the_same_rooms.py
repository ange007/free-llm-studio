"""a-reset-breaker-re-trips-on-the-same-rooms.

Measured 2026-09-29 00:10 UTC on devtools 109. The breaker tripped at 2026-09-28 21:57 on three rooms,
each finished with 0 commits. The documented manual reset (dropping "breaker" from the state file) was
followed by the very next run refusing again with the same three rooms, because
scheduler_failure_streak() re-reads state["dispatched"], which still ends with them. The fix: every
clear sets state["breaker_floor"], and the streak ignores dispatches from before it.
"""


def _dispatched(*pairs):
    return [{"cid": cid, "project": "demo", "task": "t-%s" % cid, "at": at} for cid, at in pairs]


def _bad_rows(*cids):
    return {cid: {"status": "error", "merged": False, "calls": 50, "cid": cid, "branch": ""} for cid in cids}


def test_without_a_floor_the_last_three_bad_rooms_are_judged(autodispatch):
    autodispatch.infra_fault = None
    judged = autodispatch.scheduler_failure_streak(_dispatched(("a", 10), ("b", 20), ("c", 30)),
                                                   _bad_rows("a", "b", "c"))
    assert [j[0] for j in judged] == ["a", "b", "c"]
    assert autodispatch.streak_all_bad(judged)


def test_a_floor_after_the_bad_rooms_leaves_nothing_to_trip_on(autodispatch):
    autodispatch.infra_fault = None
    judged = autodispatch.scheduler_failure_streak(_dispatched(("a", 10), ("b", 20), ("c", 30)),
                                                   _bad_rows("a", "b", "c"), floor=40)
    assert judged == []
    assert not autodispatch.streak_all_bad(judged)


def test_a_floor_counts_only_rooms_dispatched_after_it(autodispatch):
    autodispatch.infra_fault = None
    judged = autodispatch.scheduler_failure_streak(
        _dispatched(("a", 10), ("b", 20), ("c", 30), ("d", 50)), _bad_rows("a", "b", "c", "d"), floor=40)
    assert [j[0] for j in judged] == ["d"]
    assert not autodispatch.streak_all_bad(judged)


def test_the_patch_sets_the_floor_on_every_clearing_path(autodispatch):
    import inspect
    src = inspect.getsource(autodispatch)
    assert src.count('state["breaker_floor"] = time.time()') == 3      # by hand, off -> on, self-clear
    assert 'state["breaker_seen"] = state["breaker"]["at"]' in src
