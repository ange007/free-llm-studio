"""rig-panel-2026-10-04: a refused "з нуля" dispatch changes nothing - the branch reset is the last step, after every refusal."""


def _wire(rs, calls):
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.dash_tasks = lambda: {"proj": {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
    rs.reset_task_branch = lambda project, task: calls.append((project, task)) or (True, "reset")


def test_a_guard_refusal_does_not_reset_the_branch(review_server):
    rs, calls = review_server, []
    _wire(rs, calls)
    rs.dispatch_project_guard = lambda *a, **k: {"ok": False, "error": "room(s) c262813d already working"}
    for _ in range(2):
        answer, status = rs.dispatch_task("t1", "proj", from_scratch=True)
        assert status == 409 and "already working" in answer["error"]
    assert calls == [], "two refused requests reset (and tag) nothing"


def test_a_preflight_refusal_does_not_reset_the_branch(review_server):
    rs, calls = review_server, []
    _wire(rs, calls)
    rs.dispatch_project_guard = lambda *a, **k: None
    rs.room_preflight = lambda project: (["repo cannot branch"], [])
    answer, status = rs.dispatch_task("t1", "proj", from_scratch=True)
    assert status == 409 and answer["error"] == "repo cannot branch"
    assert calls == []
