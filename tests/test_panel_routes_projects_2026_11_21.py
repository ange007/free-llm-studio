"""The packs, demo, project, new-project and sync POST routes live in `rigcore.panel.routes_projects` (2026-11-21), moved out of `do_POST` unchanged:
each path is in `routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler)."""
import sys

import conftest

PATHS = ("/api/packs", "/api/dash/demo", "/api/dash/project", "/api/dash/new-project", "/api/sync")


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


def test_every_projects_path_is_in_the_route_table(tmp_path):
    assert set(PATHS) <= set(_routes(tmp_path)[1].ROUTES)


def test_packs_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/packs", {}, _rigcore_packforms=None, RIGCORE_PACKFORMS_WHY="gone") == (
        {"ok": False, "error": "rigcore.panel.packforms is not installed on this host: gone"}, 501)


def test_demo_refuses_a_bad_name_a_bad_kind_and_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/demo", {"action": "up", "name": "bad name!"}) == ({"ok": False, "error": "bad demo name"}, 400)
    assert _ask(tmp_path, "/api/dash/demo", {"action": "up", "name": "shop", "kind": "ruby"}) == (
        {"ok": False, "error": "kind must be static or php"}, 400)
    assert _ask(tmp_path, "/api/dash/demo", {"action": "sideways", "name": "shop"}) == ({"ok": False, "error": "action must be up or down"}, 400)


def test_project_refuses_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/project", {"action": "bogus"}) == (
        {"ok": False, "error": "action must be hold, release, automerge_reset or to_base"}, 400)


def test_new_project_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/dash/new-project", {}, _rigcore_projectnew=None, RIGCORE_CONTROLS_WHY="gone") == (
        {"ok": False, "error": "this rigcore release cannot create a project: gone"}, 501)


def test_sync_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/sync", {}, _rigcore_projsync=None, RIGCORE_PROJSYNC_WHY="gone") == (
        {"ok": False, "error": "rigcore.panel.projsync is not installed on this host: gone"}, 501)
