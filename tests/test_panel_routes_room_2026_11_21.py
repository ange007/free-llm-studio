"""The room action POST route lives in `rigcore.panel.routes_room` (2026-11-21), moved out of `do_POST` unchanged: the path is in `routes.ROUTES`, a short
`cid` asks which room, and a conversation the canvas no longer has answers the same sentences the branch answered before the move (a fake request handler,
the canvas call replaced by one that raises the 404)."""
import io
import sys
import urllib.error

import conftest

CID = "aaaaaaaa-1111-2222-3333-444444444444"
LATER = "bbbbbbbb-1111-2222-3333-444444444444"


class Ctx:
    secure = False
    headers = {}

    def __init__(self):
        self.said = []

    def _json(self, body, status=200, **kwargs):
        self.said.append((body, status))


def _routes(tmp_path):
    """The route table of the review-server just loaded: loading it binds the panel's globals the handlers read (and replaces the rigcore modules)."""
    rs = conftest.load_review_server(tmp_path)
    return rs, sys.modules["rigcore.panel.routes"], sys.modules["rigcore.panel.routes_room"]


def _gone(*args, **kwargs):
    raise urllib.error.HTTPError("http://canvas/api/conversations/x", 404, "Not Found", {}, io.BytesIO(b"{}"))


def _ask(tmp_path, data, monkeypatch=None, **replaced):
    rs, routes, _ = _routes(tmp_path)
    for name, value in replaced.items():
        monkeypatch.setattr(rs, name, value)
    ctx = Ctx()
    routes.ROUTES["/api/dash/room"](ctx, data, {})
    assert len(ctx.said) == 1
    return ctx.said[0]


def test_the_room_path_is_in_the_route_table(tmp_path):
    assert "/api/dash/room" in _routes(tmp_path)[1].ROUTES


def test_a_cid_shorter_than_eight_asks_which_room(tmp_path):
    assert _ask(tmp_path, {"action": "stop", "cid": "short"}) == ({"ok": False, "error": "which room?"}, 400)


def test_a_gone_conversation_with_no_later_attempt_says_it_is_gone(tmp_path, monkeypatch):
    for action in ("run", "stop", "continue", "requeue", "message"):
        assert _ask(tmp_path, {"action": action, "cid": CID}, monkeypatch, canvas=_gone, _latest_open_attempt_cid=lambda cid: "") == (
            {"ok": False, "error": "this room's own conversation is gone"}, 409), action


def test_a_gone_conversation_names_the_later_attempt(tmp_path, monkeypatch):
    assert _ask(tmp_path, {"action": "run", "cid": CID}, monkeypatch, canvas=_gone, _latest_open_attempt_cid=lambda cid: LATER) == (
        {"ok": False, "error": "this room's own conversation is gone - the task's own later attempt is bbbbbbbb; act there instead"}, 409)


def test_the_action_table_has_the_four_moved_actions(tmp_path):
    assert {"run", "pause", "stop", "delete"} <= set(_routes(tmp_path)[2]._ACTIONS)


def test_deleting_a_running_room_is_refused_with_the_base_text(tmp_path, monkeypatch):
    running = lambda *a, **kw: {"id": CID, "execution_status": "running", "tags": {}}      # noqa: E731
    assert _ask(tmp_path, {"action": "delete", "cid": CID}, monkeypatch, canvas=running) == (
        {"ok": False, "error": "it is running - the step in flight would be lost"}, 409)


def test_the_action_table_has_all_ten_actions(tmp_path):
    assert set(_routes(tmp_path)[2]._ACTIONS) == {"run", "pause", "stop", "delete", "message", "continue", "requeue", "abandon", "review", "admit"}


def test_post_room_is_a_preflight_and_one_lookup_under_ninety_lines():
    import ast
    path = conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/panel/routes_room.py"
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    room = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "post_room")
    assert room.end_lineno - room.lineno + 1 < 90


def test_an_unknown_action_answers_what_the_base_answered(tmp_path, monkeypatch):
    finished = lambda *a, **kw: {"id": CID, "execution_status": "finished", "tags": {}}      # noqa: E731
    assert _ask(tmp_path, {"action": "bogus", "cid": CID}, monkeypatch, canvas=finished) == (
        {"ok": False, "error": "action must be run, stop, delete, review, continue, requeue, abandon or admit"}, 400)
