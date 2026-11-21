"""The POST route table of the review-server (2026-11-21, `rigcore.panel.routes`): a path maps to one handler, `dispatch_route` is the one lookup
`do_POST` makes, and an unknown path is left to the caller. Later stages add routes; the first three are pinned here."""
import types

import rigcore.panel.routes as routes

FIRST_THREE = ("/api/dash/ide-key", "/api/dash/notices", "/api/state/poke")


class Ctx:
    def __init__(self):
        self.said = []

    def _json(self, body, status=200, **kwargs):
        self.said.append((body, status))


def test_the_first_three_routes_are_registered():
    assert set(FIRST_THREE) <= set(routes.ROUTES)
    assert all(callable(routes.ROUTES[path]) for path in FIRST_THREE)


def test_dispatch_route_is_false_for_an_unknown_path_and_calls_nothing():
    ctx = Ctx()
    assert routes.dispatch_route(ctx, types.SimpleNamespace(path="/api/no-such-route"), {}, {}) is False
    assert ctx.said == []


def test_dispatch_route_calls_the_handler_of_a_known_path_once():
    ctx = Ctx()
    assert routes.dispatch_route(ctx, types.SimpleNamespace(path="/api/dash/notices"), {"action": "delete"}, {}) is True
    assert ctx.said == [({"ok": False, "error": "action must be read"}, 400)]


def test_post_route_registers_the_decorated_function_under_its_path():
    try:
        @routes.post_route("/api/test-only")
        def handler(ctx, data, caller):
            ctx._json({"ok": True})
        ctx = Ctx()
        assert routes.dispatch_route(ctx, types.SimpleNamespace(path="/api/test-only"), {}, {}) and ctx.said == [({"ok": True}, 200)]
    finally:
        routes.ROUTES.pop("/api/test-only", None)
