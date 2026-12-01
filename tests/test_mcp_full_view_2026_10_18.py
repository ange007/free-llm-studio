"""rig-ops' full view of rooms and tasks (2026-10-18): `rooms` (kind, reviewer link, parent, origin, lane, model, joined with the Now rows),
`now`, `inbox`, `dispatch_why` and `parks`. Tier 1: the MCP library is stubbed and `_panel_get` answers from fixture payloads shaped like the
live panel's (trimmed from a read of `/api/now`, `/api/inbox`, `/api/dash/rooms`, `/api/dash/tasks` on 2026-10-18), so the request paths and the
field mapping are what is tested; no network.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")

WORK = "9437638d-54ba-449b-804a-66a36bdfe568"
LIVE = "596c9dce-aaaa-4bbb-8ccc-000000000001"
REVIEWER = "e17dbca5-aaaa-4bbb-8ccc-000000000002"
SECRET = "sk-abcdefghijklmnopqrstuvwxyz123456"


def _row(cid, **kw):
    base = {"cid": cid, "kind": "task", "review_of": "", "merge_ok": False, "merge_why": "", "status": "finished", "task": "t", "project": "components/pie-js",
            "projects": "components/pie-js", "queue": "code", "model": "m/x", "created": "2026-10-18T10:00:00Z", "updated": "2026-10-18T11:00:00Z",
            "calls": 3, "parent": "", "origin": "panel-dispatch", "lane": "work", "fail_code": "", "verdict": "finished", "working": False,
            "review_verdict": "", "review_rounds": 0, "held": False, "branch": "task/t"}
    base.update(kw)
    return base


ROOMS = {"rows": [
    _row(WORK, task="pie-js-32-s0", verdict="mergeable", merge_why="refused"),
    _row(LIVE, task="kontrl-e2e-61", project="kontrl", projects="kontrl", status="running", working=True, review_rounds=1),
    _row(REVIEWER, kind="review", review_of=LIVE, parent=LIVE, origin="reviewer", lane="machinery", queue="strong", project="", projects="", status="running",
         working=True, task="kontrl-e2e-61"),
    _row("a5a2c17d-0000-0000-0000-000000000003", status="error", task="pie-js-40", fail_code="timeout", parent=WORK, origin="bridge"),
]}

NOW = {
    "at": 1792324885, "errors": {},
    "why": {"code": "dry", "held": True, "detail": "DRY RUN: would dispatch kontrl/x", "age_min": 0.9, "stale": False, "active": 1, "max_active": 4},
    "weather": {"live": 2, "asks": 0, "quiet": 2, "working": 2, "reviews": 1, "stuck": 0, "stuck_rooms": [], "other": {"finished": 4, "error": 1}},
    "health": [{"key": "gateway", "level": "ok"}, {"key": "units", "level": "down", "count": 1}],
    "rooms": [
        {"cid": "9437638d", "task": "pie-js-32-s0", "project": "components/pie-js", "queue": "code", "model": "m/x", "status": "finished", "state": "needs",
         "next_actor": "owner", "reason": {"code": "merge_refused", "vars": {"why": "it merges with the last stage"}}, "live": False, "silent_min": 3564.4,
         "stuck_in_min": None, "steps": 154, "budget": 300, "calls": 36, "rig_owned": False, "review_of": "", "reviews": [], "review_parent": None},
        {"cid": "596c9dce", "task": "kontrl-e2e-61", "project": "", "queue": "strong", "model": "m/y", "status": "running", "state": "waiting", "next_actor": "rig",
         "reason": {"code": "quiet", "vars": {"minutes": 6}}, "live": True, "silent_min": 6.4, "stuck_in_min": 8.6, "steps": 193, "budget": 300, "calls": 46,
         "rig_owned": True, "review_of": "", "reviews": [], "review_parent": None},
        {"cid": "e17dbca5", "task": "kontrl-e2e-61", "project": "", "queue": "strong", "model": "m/y", "status": "running", "state": "reviewing", "next_actor": "rig",
         "reason": {"code": "reviewing", "vars": {}}, "live": True, "silent_min": 1.0, "steps": 20, "rig_owned": True, "review_of": LIVE, "reviews": [],
         "review_parent": {"cid": "596c9dce", "task": "kontrl-e2e-61", "state": "waiting"}},
    ],
    "queue": {"ready": [{"project": "kontrl", "task": "kontrl-api-40"}],
              "held": [{"project": "components/pie-js", "code": "overlap", "category": "held", "line": "room daf6e88a already changes the same files",
                        "unblock": "nothing: wait", "raw": "room daf6e88a already changes x.ts", "count": 2, "tasks": ["pie-js-32-s3", "pie-js-32-s4"]},
                       {"project": "free-llm", "code": "own_repo", "category": "other", "line": "the rig's own repo", "unblock": "start it yourself", "count": 71, "tasks": []}],
              "pool": {"eligible": 1, "held": 5, "open": 89, "other": 81}, "open": {"waiting": 9, "needs": 2}},
    "quotas": [
        {"provider": "mistral", "name": "Mistral", "spent": {"until": 1793491200, "why": "HTTP 402, a budget spent (mistral)"}, "reason": "payment", "held": None,
         "windows": [{"key": "mistral:month", "kind": "month", "unit": "usd", "reset": 1793491200.0, "left": 0.0, "level": "down", "binding": True}]},
        {"provider": "cloudflare", "name": "Cloudflare", "spent": None, "reason": None, "held": None,
         "windows": [{"key": "cloudflare:day", "kind": "day", "unit": "neurons", "reset": 1792368000.0, "left": 9118.7, "limit": 10000.0, "used": 881.2, "level": "ok"}]},
    ],
    "units": {"gateway": ["model-autoroute-apply.service"], "devtools": []},
    "inbox": 2, "inbox_gaveup": 1,
    "day": {"day": "2026-10-17", "summary": ["Merged: 2"]},
    "holds": [{"project": "kontrl", "task": "k-1", "who": "claude", "why": "by hand", "until": 1792330000, "text": "taken by claude"}],
}

INBOX = {
    "cards": [
        {"id": "merge:p/t", "kind": "merge", "group": "merge", "state": "needs", "reason": {"code": "merge_refused", "vars": {"why": "stage 0 does not merge alone"}},
         "project": "components/pie-js", "task": "pie-js-32-s0", "room": WORK, "room_status": "finished", "waiting_min": 3565, "why": "stage 0 does not merge alone...",
         "blocked_on": "", "working": False, "rounds": 0,
         "actions": [{"key": "merge", "on": True, "off": None, "why": ""}, {"key": "park", "on": True}, {"key": "reviewer", "on": False, "off": "a review is running"}]},
        {"id": "gaveup:k", "kind": "gaveup", "group": "gaveup", "state": "gaveup", "reason": {"code": "owner_park", "vars": {"kind": "attempts", "reason": "6 rooms were opened; edit the task file"}},
         "project": "kontrl", "task": "k-2", "room": "", "waiting_min": 10, "why": "", "actions": [{"key": "continue", "on": True}]},
    ],
    "info": [{"id": "assumptions:p/t3", "kind": "assumptions", "group": "info", "state": "waiting", "reason": {"code": "depends_on", "vars": {"on": "t2"}},
              "project": "components/pie-js", "task": "t3", "room": "", "why": "", "actions": [{"key": "open", "on": True}], "assumptions": ["a", "b"]}],
    "rig": [{"project": "components/pie-js", "task": "t4", "state": "queued", "reason": {"code": "queued", "vars": {}}, "room": ""}],
    "groups": {"merge": 1, "gaveup": 1}, "count": 2, "open": {"needs": 2},
}

TASKS = {
    "components/pie-js": {"open": [
        {"id": "pie-js-15", "severity": "major", "owner_hold": None, "blocked_on": "split into stages", "depends_on": "", "cause": {"gate": "", "why": ""}},
        {"id": "pie-js-30-s3", "severity": "minor", "owner_hold": None, "blocked_on": "", "depends_on": "pie-js-30-s2", "cause": {"gate": "", "why": ""}},
        {"id": "pie-js-42", "severity": "minor", "owner_hold": {"kind": "attempts", "reason": "parked for the owner (attempts): 6 rooms"}, "blocked_on": "",
         "depends_on": "", "cause": {"gate": "none", "why": "the review ended with no verdict"}},
        {"id": "pie-js-free", "severity": "minor", "owner_hold": None, "blocked_on": "", "depends_on": "", "cause": {"gate": "", "why": ""}},
    ], "done": 3},
    "kontrl": {"open": [{"id": "kontrl-api-40", "severity": "major", "owner_hold": None, "blocked_on": "", "depends_on": "", "cause": {}}], "done": 1},
}

PARKS = {"parks": [
    {"project": "components/pie-js", "task": "pie-js-42", "kind": "attempts", "why": "6 rooms", "cid": "6a459232", "branch": "task/x", "at": 1792300000.0,
     "active": True, "holds": "attempts", "reason": "parked for the owner (attempts)"},
    {"project": "kontrl", "task": "k-old", "kind": "rejected", "why": "old", "cid": "bbbbbbbb", "branch": "", "at": 1792000000.0, "active": False, "holds": "", "reason": ""},
]}


@pytest.fixture
def ops(monkeypatch):
    class FastMCP:
        def __init__(self, *a, **k):
            pass

        def tool(self, *a, **k):
            return lambda fn: fn
    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    _stub = type("_Stub", (), {"__init__": lambda self, *a, **k: None})
    provider = types.ModuleType("mcp.server.auth.provider")
    provider.TokenVerifier, provider.AccessToken = _stub, _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", provider)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    loader = importlib.machinery.SourceFileLoader("rig_ops_view_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_view_test", loader))
    loader.exec_module(module)
    answers = {"/api/dash/rooms": ROOMS, "/api/now": NOW, "/api/inbox": INBOX, "/api/dash/tasks": TASKS, "/api/dash/task-parks": PARKS}
    calls = []

    def get(path, timeout=20):
        calls.append(path)
        return answers[path]
    monkeypatch.setattr(module, "_panel_get", get)
    module.calls = calls
    module.answers = answers
    return module


def by_id(table, prefix):
    return next(r for r in table["rows"] if r["room_id8"] == prefix)


def test_rooms_reads_the_room_list_and_the_now_rows(ops):
    ops.rooms()
    assert sorted(ops.calls) == ["/api/dash/rooms", "/api/now"]


def test_rooms_keeps_the_old_columns(ops):
    row = by_id(ops.rooms(), "9437638d")
    for key in ("room_id8", "cid", "project", "task", "status", "verdict", "calls", "merge_ok", "merge_why", "fail_code"):
        assert key in row
    assert row["verdict"] == "mergeable" and row["merge_why"] == "refused" and row["cid"] == WORK


def test_rooms_adds_kind_origin_lane_queue_model_and_the_clock(ops):
    row = by_id(ops.rooms(), "9437638d")
    assert (row["kind"], row["origin"], row["lane"], row["queue"], row["model"]) == ("task", "panel-dispatch", "work", "code", "m/x")
    assert row["created"] == "2026-10-18T10:00:00Z" and row["updated"] == "2026-10-18T11:00:00Z"


def test_a_reviewer_names_the_room_it_reads_and_its_task(ops):
    row = by_id(ops.rooms(), "e17dbca5")
    assert row["kind"] == "review" and row["review_of"] == "596c9dce" and row["review_of_task"] == "kontrl-e2e-61"
    assert row["parent"] == "596c9dce" and row["origin"] == "reviewer" and row["lane"] == "machinery"


def test_a_heir_names_its_predecessor(ops):
    assert by_id(ops.rooms(), "a5a2c17d")["parent"] == "9437638d"


def test_the_now_row_adds_state_reason_silence_steps_and_who_started_it(ops):
    row = by_id(ops.rooms(), "596c9dce")
    assert row["state"] == "waiting" and row["reason"] == {"code": "quiet", "vars": {"minutes": 6}}
    assert row["silent_min"] == 6.4 and row["steps"] == 193 and row["live"] is True and row["owner_started"] is False
    owner = by_id(ops.rooms(), "9437638d")
    assert owner["owner_started"] is True and owner["live"] is False and owner["next_actor"] == "owner"


def test_a_room_the_now_view_does_not_list_still_has_a_live_flag_from_the_room_list(ops):
    row = by_id(ops.rooms(), "a5a2c17d")
    assert "state" not in row and row["live"] is False


def test_empty_fields_are_left_out_to_keep_a_room_one_short_dict(ops):
    row = by_id(ops.rooms(), "9437638d")
    assert "review_of" not in row and "parent" not in row and "reviews" not in row and "held" not in row


def test_filters_by_kind_status_project_and_live(ops):
    assert [r["room_id8"] for r in ops.rooms(kind="review")["rows"]] == ["e17dbca5"]
    assert [r["room_id8"] for r in ops.rooms(kind="task", status="error")["rows"]] == ["a5a2c17d"]
    assert sorted(r["room_id8"] for r in ops.rooms(project="pie-js")["rows"]) == ["9437638d", "a5a2c17d"]
    assert [r["room_id8"] for r in ops.rooms(project="components/pie-js", status="finished")["rows"]] == ["9437638d"]
    assert sorted(r["room_id8"] for r in ops.rooms(live_only=True)["rows"]) == ["596c9dce", "e17dbca5"]
    assert ops.rooms(live_only=True)["count"] == 2


def test_a_machinery_room_that_is_no_reviewer_has_that_kind(ops):
    ops.answers["/api/dash/rooms"] = {"rows": [_row("11111111-0", lane="machinery", parent="x")]}
    assert ops.rooms(kind="machinery")["count"] == 1 and ops.rooms(kind="task")["count"] == 0


def test_rooms_still_answers_when_the_now_view_fails(ops):
    ops.answers["/api/now"] = {"_error": "panel request failed"}
    got = ops.rooms()
    assert got["count"] == 4 and got["now_error"] == "panel request failed"
    assert by_id(got, "596c9dce")["live"] is True and "state" not in by_id(got, "596c9dce")


def test_rooms_returns_the_error_when_the_room_list_fails(ops):
    ops.answers["/api/dash/rooms"] = {"_error": "panel request failed"}
    assert ops.rooms() == {"_error": "panel request failed"}


def test_rooms_output_is_redacted(ops):
    ops.answers["/api/dash/rooms"] = {"rows": [_row(WORK, merge_why="leaked " + SECRET)]}
    assert "abcdefghijklmnopqrstuvwxyz123456" not in str(ops.rooms())


def test_now_is_one_read_of_api_now(ops):
    ops.now()
    assert ops.calls == ["/api/now"]


def test_now_lists_only_live_rooms_each_with_its_reviewer_line(ops):
    got = ops.now()
    assert [r["room_id8"] for r in got["rooms"]] == ["596c9dce", "e17dbca5"]
    worker, reviewer = got["rooms"]
    assert worker["reviewer"] == [{"room_id8": "e17dbca5", "state": "reviewing", "reason": {"code": "reviewing", "vars": {}}, "live": True, "silent_min": 1.0}]
    assert reviewer["review_of"] == "596c9dce" and reviewer["review_parent"] == {"room_id8": "596c9dce", "task": "kontrl-e2e-61", "state": "waiting"}


def test_now_carries_weather_the_dispatchers_verdict_health_and_holds(ops):
    got = ops.now()
    assert got["weather"]["live"] == 2 and got["weather"]["other"] == {"finished": 4, "error": 1}
    assert got["why"]["code"] == "dry" and got["why"]["max_active"] == 4
    assert {"key": "units", "level": "down", "count": 1} in got["health"]
    assert got["holds"][0]["who"] == "claude" and got["at"].startswith("2026-10-")
    assert got["queue"]["pool"]["eligible"] == 1 and got["queue"]["held_groups"] == 2 and got["queue"]["ready"] == [{"project": "kontrl", "task": "kontrl-api-40"}]
    assert got["units"]["gateway"] == ["model-autoroute-apply.service"] and got["day"] == ["Merged: 2"]


def test_now_has_one_quota_row_per_account_with_the_reason_text(ops):
    got = ops.now()["quotas"]
    assert [q["provider"] for q in got] == ["mistral", "cloudflare"]
    spent, free = got
    assert spent["level"] == "down" and spent["reason"] == "payment" and "402" in spent["why"] and spent["until"].startswith("2026-")
    assert spent["windows"][0]["binding"] is True and spent["windows"][0]["left"] == 0.0
    assert free["level"] == "ok" and "why" not in free and free["windows"][0]["limit"] == 10000.0


def test_now_passes_the_panels_error_through(ops):
    ops.answers["/api/now"] = {"error": "rigcore.panel.now is not installed on this host"}
    assert ops.now() == {"error": "rigcore.panel.now is not installed on this host"}


def test_inbox_reads_api_inbox_and_names_code_reason_and_actions(ops):
    got = ops.inbox()
    assert ops.calls == ["/api/inbox"]
    merge, gaveup = got["cards"]
    assert merge["task"] == "pie-js-32-s0" and merge["project"] == "components/pie-js" and merge["code"] == "merge_refused"
    assert merge["reason"] == "stage 0 does not merge alone" and merge["room_id8"] == "9437638d" and merge["waiting_min"] == 3565
    assert merge["actions"] == ["merge", "park"] and merge["blocked_actions"] == {"reviewer": "a review is running"}
    assert gaveup["code"] == "owner_park" and gaveup["reason"] == "6 rooms were opened; edit the task file"
    assert got["count"] == 2 and got["groups"] == {"merge": 1, "gaveup": 1}


def test_inbox_info_and_rig_items_are_compact(ops):
    got = ops.inbox()
    assert got["info"][0]["assumptions"] == 2 and got["info"][0]["code"] == "depends_on" and got["info"][0]["reason"] == "t2"
    assert got["rig"] == [{"project": "components/pie-js", "task": "t4", "state": "queued", "code": "queued"}]


def test_dispatch_why_reads_now_and_the_task_board(ops):
    got = ops.dispatch_why()
    assert sorted(ops.calls) == ["/api/dash/tasks", "/api/now"]
    assert got["last"]["code"] == "dry" and got["pool"]["eligible"] == 1 and got["ready"] == [{"project": "kontrl", "task": "kontrl-api-40"}]
    overlap = got["held_groups"][0]
    assert overlap["code"] == "overlap" and overlap["line"].startswith("room daf6e88a") and overlap["tasks"] == ["pie-js-32-s3", "pie-js-32-s4"]
    assert got["held_groups"][1]["count"] == 71 and "tasks" not in got["held_groups"][1]


def test_dispatch_why_lists_each_held_task_with_its_reasons_and_skips_free_ones(ops):
    tasks = {t["task"]: t for t in ops.dispatch_why()["tasks"]}
    assert sorted(tasks) == ["pie-js-15", "pie-js-30-s3", "pie-js-42"]
    assert tasks["pie-js-15"]["why"] == [{"code": "blocked_on", "why": "split into stages"}]
    assert tasks["pie-js-30-s3"]["why"] == [{"code": "depends_on", "why": "pie-js-30-s2"}]
    assert [w["code"] for w in tasks["pie-js-42"]["why"]] == ["attempts", "cause:none"]


def test_dispatch_why_narrows_by_project(ops):
    got = ops.dispatch_why(project="kontrl")
    assert got["tasks"] == [] and got["held_groups"] == [] and got["ready"] == [{"project": "kontrl", "task": "kontrl-api-40"}]
    assert {g["project"] for g in ops.dispatch_why(project="pie-js")["held_groups"]} == {"components/pie-js"}


def test_dispatch_why_still_answers_when_the_task_board_fails(ops):
    ops.answers["/api/dash/tasks"] = {"_error": "panel request failed"}
    got = ops.dispatch_why()
    assert got["tasks"] == [] and got["tasks_error"] == "panel request failed" and got["held_groups"]


def test_parks_reads_the_parks_endpoint_and_lists_only_active_ones(ops):
    got = ops.parks()
    assert ops.calls == ["/api/dash/task-parks"]
    assert [p["task"] for p in got["parks"]] == ["pie-js-42"] and got["count"] == 1
    assert got["parks"][0]["room_id8"] == "6a459232" and got["parks"][0]["at_iso"].startswith("2026-")


def test_parks_can_include_lifted_ones_and_narrow_by_project(ops):
    assert [p["task"] for p in ops.parks(include_lifted=True)["parks"]] == ["pie-js-42", "k-old"]
    assert [p["task"] for p in ops.parks(project="kontrl", include_lifted=True)["parks"]] == ["k-old"]
    assert ops.parks(project="kontrl")["count"] == 0


CLOSED_PARK = {"project": "kontrl", "task": "k-done", "kind": "ladder", "why": "old", "cid": "cccccccc", "branch": "", "at": 1791000000.0, "active": False,
               "holds": "", "reason": "task done", "closed": True, "closed_why": "task done", "closed_at": 1792000000.0}


def test_parks_leaves_out_a_park_whose_task_is_over_unless_asked(ops):
    """rig-panel-2026-10-18-a-park-outlives-its-task: a closed park is neither active nor a lifted one - it is listed only with include_closed, and that
    asks the panel for them (the default read is the panel's own default answer, without them)."""
    ops.answers["/api/dash/task-parks"] = {"parks": PARKS["parks"] + [CLOSED_PARK]}
    ops.answers["/api/dash/task-parks?include_closed=1"] = {"parks": PARKS["parks"] + [CLOSED_PARK]}
    assert [p["task"] for p in ops.parks()["parks"]] == ["pie-js-42"]
    assert [p["task"] for p in ops.parks(include_lifted=True)["parks"]] == ["pie-js-42", "k-old"], "lifted is not closed"
    got = ops.parks(include_closed=True)
    assert ops.calls[-1] == "/api/dash/task-parks?include_closed=1"
    assert [p["task"] for p in got["parks"]] == ["pie-js-42", "k-done"] and got["parks"][1]["closed_why"] == "task done"
    assert [p["task"] for p in ops.parks(include_closed=True, include_lifted=True)["parks"]] == ["pie-js-42", "k-old", "k-done"]


def test_parks_passes_the_panels_error_through(ops):
    ops.answers["/api/dash/task-parks"] = {"_error": "panel returned non-JSON", "body": "no such path"}
    assert ops.parks()["_error"] == "panel returned non-JSON"
