"""Tier 2: the POST routes of the review-server are pinned (2026-11-21), the characterization test of the `do_POST` route-table refactor.

It runs green on the base and after every stage that moves a route out of `do_POST` into `rigcore.panel.routes`:

  - the inventory: every path `do_POST` compares `parts.path` to (and, once it exists, every key of `rigcore.panel.routes.ROUTES`) is in one
    frozen tuple, so a route lost or invented by a move shows here and not on a page;
  - through the real server: an unknown path, a write without the token, a bad `action`, a short `cid` and an oversized body each answer the
    same status and the same JSON body as before.
"""
import ast
import json
import os
import urllib.error
import urllib.request

from conftest import add_conversation

CID = "aaaaaaaa-1111-2222-3333-444444444444"

# Read from do_POST on origin/future at 2026-11-21 (32 distinct paths; `/api/run-budget` and the pair `/api/send`, `/api/decide` are named twice).
FROZEN = tuple(sorted((
    "/api/auth/login", "/api/dash/ide-key", "/api/dash/notices", "/api/packs", "/api/dash/demo", "/api/dash/provider", "/api/dash/messenger",
    "/api/dash/rigconf", "/api/dash/settings", "/api/dash/mech", "/api/dash/room-key", "/api/dash/dispatch-nudge", "/api/state/poke",
    "/api/run-budget", "/api/dash/room-switch", "/api/dash/project", "/api/dash/task", "/api/dash/task-hold", "/api/dash/task-edit",
    "/api/dash/agent-work", "/api/dash/task-fix-suggest", "/api/dash/new-project", "/api/sync", "/api/dash/add-task", "/api/dash/room",
    "/api/ask", "/api/send", "/api/decide", "/api/comment", "/api/comment/drop", "/api/viewed", "/api/confirm",
    "/api/base-pin",
)))

REVIEW_SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "devtools-stacks", "host-scripts", "review-server")


def _is_parts_path(node):
    return isinstance(node, ast.Attribute) and node.attr == "path" and isinstance(node.value, ast.Name) and node.value.id == "parts"


def _paths_compared_in_do_post():
    with open(REVIEW_SERVER, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    found = set()
    for function in ast.walk(tree):
        if isinstance(function, ast.FunctionDef) and function.name == "do_POST":
            for node in ast.walk(function):
                if isinstance(node, ast.Compare) and _is_parts_path(node.left):
                    for comparator in node.comparators:
                        for literal in ast.walk(comparator):
                            if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
                                found.add(literal.value)
    return found


def _post(base_url, path, body, token=None, raw_length=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    if raw_length is not None:
        headers["Content-Length"] = str(raw_length)
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def test_the_post_route_inventory_is_frozen():
    found = _paths_compared_in_do_post()
    try:
        import importlib
        import pkgutil
        import rigcore.panel
        import rigcore.panel.routes as routes
    except ImportError:                                   # before the stage that creates it
        routes = None
    if routes is not None:
        for module in pkgutil.iter_modules(rigcore.panel.__path__):       # the route modules register their paths when imported (the review-server imports them)
            if module.name.startswith("routes_"):
                importlib.import_module("rigcore.panel." + module.name)
        found |= set(routes.ROUTES)
    assert tuple(sorted(found)) == FROZEN, "added: %s, lost: %s" % (sorted(found - set(FROZEN)), sorted(set(FROZEN) - found))


def test_an_unknown_path_is_a_404_with_the_same_body(review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    # the card routes at the end of do_POST are reached only for a real card, so the unknown path is asked for one that resolves
    assert _post(base_url, "/api/nothing-here", {}, token) == (400, {"ok": False, "error": "no such task"})
    monkeypatch.setattr(rs, "task_by_cid", lambda cid: {"cid": CID, "branch": "task/x", "base": "main", "title": "t"} if cid else None)
    assert _post(base_url, "/api/nothing-here", {"cid": CID}, token) == (404, {"error": "no such path"})


def test_a_write_without_the_panel_token_is_refused_on_three_routes(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    for path in ("/api/dash/notices", "/api/dash/task", "/api/dash/room"):
        status, body = _post(base_url, path, {"action": "read", "cid": CID})
        assert status == 403 and body["ok"] is False and body["error"], path


def test_notices_take_only_the_read_action(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    assert _post(base_url, "/api/dash/notices", {"action": "delete"}, token) == (400, {"ok": False, "error": "action must be read"})


def test_a_room_action_without_a_whole_cid_asks_which_room(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    add_conversation(CID)
    assert _post(base_url, "/api/dash/room", {"action": "stop", "cid": "short"}, token) == (400, {"ok": False, "error": "which room?"})


def test_the_run_budget_body_is_bounded_before_it_is_read(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = _post(base_url, "/api/run-budget", {}, token, raw_length=5000)
    assert (status, body) == (413, {"ok": False, "error": "the body is too large"})
