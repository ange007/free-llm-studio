"""Reviewers write nothing: they never take one of a project's parallel places (four paused reviewers of one task held
pie-js shut on 2026-10-15; on 2026-10-17 the endpoint and the bridge still counted them: "already working in pie-js (limit 3)")."""
import time

import conftest


def test_only_reviewers_leave_the_project_usable(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    busy = {"p": [{"cid": "r%d" % i, "task": "t", "reviewer": True} for i in range(4)]}
    ok, why, _ = ad.project_usable("p", busy, {}, {}, policy={"p": {"level": "auto-merge", "parallel_rooms": 2, "parallel_safe": True}})
    assert "working there (limit" not in why, why


def _row(cid, task, reviewer=False, project="p"):
    return {"cid": cid, "task": task, "projects": [project], "reviewer": reviewer, "status": "running", "review_of": "x" if reviewer else "",
            "holds": True, "lane": False}


def test_live_reviewers_fill_no_place_in_the_one_gate():
    """75390744 and 3ee1f248 were reviewers, d6005d4e too (limit 1): the gate counted them."""
    from rigcore.common import places
    policy = {"p": {"parallel_rooms": 3, "parallel_safe": True}}
    rooms = [_row("75390744", "t1", True), _row("3ee1f248", "t2", True), _row("a4094f83", "t3")]
    assert places.admit(rooms, ["p"], "t9", policy, None) is None
    assert places.admit(rooms + [_row("w2", "t4"), _row("w3", "t5")], ["p"], "t9", policy, None)["code"] == "limit"
    assert places.admit([_row("d6005d4e", "t1", True)], ["p"], "t9", {}, None) is None, "limit 1, held only by a reviewer"


def test_a_reviewer_start_is_not_refused_by_the_places():
    from rigcore.common import places
    assert places.admit([_row("w", "t1")], ["p"], "t1", {}, None, reviewer=True) is None


def test_the_fix_round_place_check_ignores_reviewers():
    import rigcore.admission as admission
    policy = {"p": {"parallel_rooms": 1}}
    entry = {"cid": "f1", "task": "t7", "projects": ["p"]}
    assert admission.fix_round_startable(entry, rooms=[_row("r1", "t1", True)], policy=policy)[0]
    assert not admission.fix_round_startable(entry, rooms=[_row("w", "t1")], policy=policy)[0]


def test_the_live_refusals_are_occupied_and_start_no_cool_off(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    for text in ("room(s) 75390744, 3ee1f248, a4094f83 already working in components/pie-js (limit 3)",
                 "room(s) d6005d4e already working in libs/@foundation (limit 1)"):
        state = {"last_attempt": time.time()}
        assert ad.apply_dispatch_refusal(state, "p", 409, text)[0] == "occupied"       # by its words alone, with no code
        assert "last_attempt" not in state and not state.get("project_backoff")
