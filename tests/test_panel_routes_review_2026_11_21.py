"""The ask, comment, comment/drop, viewed, send, decide and confirm POST routes live in `rigcore.panel.routes_review` (2026-11-21), moved out of `do_POST` unchanged:
each path is in `routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler)."""
import sys

import conftest

PATHS = ("/api/ask", "/api/send", "/api/decide", "/api/comment", "/api/comment/drop", "/api/viewed", "/api/confirm")


class Ctx:
    secure = False
    headers = {}

    def __init__(self):
        self.said = []

    def auth_needs_tls(self):
        return False

    def panel_password_set(self):
        return False

    def _json(self, body, status=200, **kwargs):
        self.said.append((body, status))


def _routes(tmp_path):
    """The route table of the review-server just loaded: loading it binds the panel's globals the handlers read (and replaces the rigcore modules)."""
    rs = conftest.load_review_server(tmp_path)
    return rs, sys.modules["rigcore.panel.routes"]


def _ask(tmp_path, path, data, **module_missing):
    rs, routes = _routes(tmp_path)
    for name, value in module_missing.items():
        setattr(rs, name, value)
    ctx = Ctx()
    routes.ROUTES[path](ctx, data, {})
    assert len(ctx.said) == 1
    return ctx.said[0]


def test_every_review_path_is_in_the_route_table(tmp_path):
    assert set(PATHS) <= set(_routes(tmp_path)[1].ROUTES)


def test_ask_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/ask", {}, _rigcore_inbox=None) == ({"ok": False, "error": "rigcore.panel.inbox is not installed on this host"}, 501)


def test_every_card_route_asks_for_a_card_that_exists(tmp_path):
    for path in ("/api/send", "/api/decide", "/api/comment", "/api/comment/drop", "/api/viewed", "/api/confirm"):
        assert _ask(tmp_path, path, {"cid": "nothing-here"}) == ({"ok": False, "error": "no such task"}, 400), path


def test_decide_refuses_an_action_the_card_does_not_offer(tmp_path, monkeypatch):
    card = {"cid": "aaaaaaaa-1111-2222-3333-444444444444", "branch": "task/x", "base": "main", "title": "t"}
    assert _ask(tmp_path, "/api/decide", {"cid": card["cid"], "action": "bogus"}, task_by_cid=lambda cid: card,
                load_draft=lambda cid: {"comments": []}, working_refusal=lambda *a, **kw: None) == ({"ok": False, "error": "unknown action"}, 200)
