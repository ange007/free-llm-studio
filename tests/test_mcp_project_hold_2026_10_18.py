"""rig-ops' `project_hold` and `project_release` (2026-10-18): they post to the panel's `/api/dash/project` (`hold`, `release`); `task_holds` reads the
same listing that now carries the project holds. Tier 1: the MCP library is stubbed and the panel calls are recorded, never made (the `ops` fixture of
`test_mcp_task_hold_2026_10_18`).
"""
from test_mcp_task_hold_2026_10_18 import ops   # noqa: F401 - the same stubbed module


def test_project_hold_posts_the_hold_action_with_who_hours_why_and_pause_rooms(ops):    # noqa: F811
    assert ops.project_hold("pie-js", "claude", hours=6, why="freezing it", pause_rooms=True) == {"ok": True}
    assert ops.calls["post"] == [("/api/dash/project", {"action": "hold", "project": "pie-js", "who": "claude", "hours": 6, "why": "freezing it",
                                                        "pause_rooms": True})]


def test_project_hold_defaults_to_four_hours_no_reason_and_running_rooms_left_alone(ops):    # noqa: F811
    ops.project_hold("components/poster-gen", "codex")
    assert ops.calls["post"] == [("/api/dash/project", {"action": "hold", "project": "components/poster-gen", "who": "codex", "hours": 4, "why": "",
                                                        "pause_rooms": False})]


def test_project_release_posts_the_release_action(ops):    # noqa: F811
    ops.project_release("pie-js")
    assert ops.calls["post"] == [("/api/dash/project", {"action": "release", "project": "pie-js"})]


def test_task_holds_still_reads_the_one_listing_which_has_the_project_holds_too(ops):    # noqa: F811
    assert ops.task_holds() == {"holds": []}
    assert ops.calls["get"] == ["/api/dash/task-holds"] and ops.calls["post"] == []


def test_a_call_without_a_holder_or_a_project_posts_nothing(ops):    # noqa: F811
    assert "_error" in ops.project_hold("pie-js", "")
    assert "_error" in ops.project_hold("", "claude")
    assert "_error" in ops.project_release("")
    assert ops.calls["post"] == []


def test_the_panels_own_error_comes_back_unchanged_and_redacted(ops, monkeypatch):    # noqa: F811
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: {"ok": False, "error": "pie-js/* is held by claude: key sk-abcdefghijklmnopqrstuvwxyz123456"})
    got = ops.project_hold("pie-js", "codex")
    assert got["ok"] is False and "held by claude" in got["error"] and "abcdefghijklmnopqrstuvwxyz123456" not in got["error"]


def test_automerge_reset_posts_the_breaker_reset_to_the_project_endpoint(ops):    # noqa: F811
    assert ops.automerge_reset("components/pie-js", who="claude") == {"ok": True}
    ops.automerge_reset("pie-js")
    assert ops.calls["post"] == [("/api/dash/project", {"action": "automerge_reset", "project": "components/pie-js", "who": "claude"}),
                                 ("/api/dash/project", {"action": "automerge_reset", "project": "pie-js", "who": "owner"})]
    assert "_error" in ops.automerge_reset("") and len(ops.calls["post"]) == 2
