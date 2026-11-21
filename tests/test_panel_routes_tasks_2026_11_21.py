"""The task, task-hold, task-edit, agent-work, task-fix-suggest and add-task POST routes live in `rigcore.panel.routes_tasks` (2026-11-21), moved out of `do_POST` unchanged:
each path is in `routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler)."""
import sys

import conftest

PATHS = ("/api/dash/task", "/api/dash/task-hold", "/api/dash/task-edit", "/api/dash/agent-work", "/api/dash/task-fix-suggest", "/api/dash/add-task")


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


def test_every_tasks_path_is_in_the_route_table(tmp_path):
    assert set(PATHS) <= set(_routes(tmp_path)[1].ROUTES)


def test_task_dispatch_and_task_hold_ask_which_task(tmp_path):
    which = ({"ok": False, "error": "which task, in which project?"}, 400)
    assert _ask(tmp_path, "/api/dash/task", {"action": "dispatch"}) == which
    assert _ask(tmp_path, "/api/dash/task-hold", {"action": "clear"}) == which


def test_task_edit_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/dash/task-edit", {}, _rigcore_taskedit=None, RIGCORE_CONTROLS_WHY="gone") == (
        {"ok": False, "error": "this rigcore release has no task editor: gone"}, 501)


def test_agent_work_refuses_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/agent-work", {"action": "bogus"}) == ({"ok": False, "error": "action must be upload, result or download"}, 400)


def test_task_fix_suggest_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/dash/task-fix-suggest", {}, _rigcore_taskfix=None, RIGCORE_TASKFIX_WHY="gone") == (
        {"ok": False, "error": "this rigcore release cannot suggest a fix: gone"}, 501)


def test_add_task_refuses_an_unknown_project(tmp_path):
    assert _ask(tmp_path, "/api/dash/add-task", {}) == ({"ok": False, "error": "невідомий проєкт"}, 400)
