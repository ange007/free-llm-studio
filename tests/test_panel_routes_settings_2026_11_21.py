"""The settings and mechanism POST routes live in `rigcore.panel.routes_settings` (2026-11-21), moved out of `do_POST` unchanged: each path is in
`routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler)."""
import sys

import conftest

PATHS = ("/api/dash/provider", "/api/dash/messenger", "/api/dash/rigconf", "/api/dash/settings", "/api/dash/mech",
         "/api/dash/room-key", "/api/dash/dispatch-nudge", "/api/run-budget", "/api/dash/room-switch")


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
    return rs, sys.modules["rigcore.panel.routes"]


def _ask(tmp_path, path, data):
    ctx = Ctx()
    _routes(tmp_path)[1].ROUTES[path](ctx, data, {})
    assert len(ctx.said) == 1
    return ctx.said[0]


def test_every_settings_path_is_in_the_route_table(tmp_path):
    assert set(PATHS) <= set(_routes(tmp_path)[1].ROUTES)


def test_provider_refuses_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/provider", {"action": "bogus"}) == (
        {"ok": False, "error": "action must be check, apply, remove, remove_key, set_base, signin_start or signin_forget"}, 400)


def test_messenger_refuses_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/messenger", {"action": "bogus"}) == ({"ok": False, "error": "action must be save or test"}, 400)


def test_rigconf_refuses_a_key_it_does_not_know(tmp_path):
    assert _ask(tmp_path, "/api/dash/rigconf", {"values": {"nope": "x"}}) == (
        {"ok": False, "changed": {}, "refused": {"nope": "not a /etc/rig.conf setting"}}, 400)


def test_settings_refuses_a_key_it_does_not_know(tmp_path):
    assert _ask(tmp_path, "/api/dash/settings", {"values": {"no.such.key": 1}}) == (
        {"ok": False, "changed": {}, "refused": {"no.such.key": "no such setting"}}, 400)


def test_mech_refuses_a_name_the_trail_does_not_list(tmp_path):
    assert _ask(tmp_path, "/api/dash/mech", {"name": "no-such-mechanism"}) == (
        {"ok": False, "error": "not a mechanism of rigcore.mechtrail"}, 400)


def test_room_key_needs_a_room_id(tmp_path):
    assert _ask(tmp_path, "/api/dash/room-key", {}) == ({"ok": False, "error": "a room id is needed"}, 400)


def test_run_budget_needs_a_project_and_a_task(tmp_path):
    assert _ask(tmp_path, "/api/run-budget", {"project": "", "task": ""}) == (
        {"ok": False, "error": "a project and a task name are needed"}, 400)


def test_room_switch_needs_a_room_id(tmp_path):
    assert _ask(tmp_path, "/api/dash/room-switch", {}) == ({"ok": False, "error": "a room id is needed"}, 400)


def test_dispatch_nudge_answers_the_nudge_and_pokes_the_state(tmp_path, monkeypatch):
    # no refusal path: the route takes any body. The nudge and the poke are replaced so no dispatcher pass is scheduled.
    rs, routes = _routes(tmp_path)
    poked = []
    monkeypatch.setattr(rs._nudge, "nudge_action", lambda data: ({"ok": True, "due_in": 0.0, "reason": data.get("reason")}, 200))
    monkeypatch.setattr(rs, "state_poke", lambda: poked.append(1))
    ctx = Ctx()
    routes.ROUTES["/api/dash/dispatch-nudge"](ctx, {"reason": "a room ended"}, {})
    assert ctx.said == [({"ok": True, "due_in": 0.0, "reason": "a room ended"}, 200)] and poked == [1]
