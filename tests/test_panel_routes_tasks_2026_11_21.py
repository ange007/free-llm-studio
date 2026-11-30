"""The task, task-hold, task-edit, agent-work, task-fix-suggest and add-task POST routes live in `rigcore.panel.routes_tasks` (2026-11-21), moved out of `do_POST` unchanged:
each path is in `routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler)."""
import subprocess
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


def test_a_dry_run_of_add_task_wakes_no_dispatcher_and_a_real_one_does(tmp_path, monkeypatch):
    """A dry run writes nothing, so it schedules no pass (2026-11-30): the route answered `ok` for `dry_run` and nudged the
    dispatcher on it - it woke, read the same pool and went back to sleep, every time the owner pressed the button."""
    rs, routes = _routes(tmp_path)
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "app.txt").write_text("1\n", encoding="utf-8")
    for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-qm", "base")):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root)] + list(args),
                       check=True, capture_output=True)
    rs.PROJECTS_ROOT = str(root.parent)
    monkeypatch.setattr(rs, "known_projects", lambda: ["kontrl"])
    nudges = []
    monkeypatch.setattr(rs._nudge, "schedule_pass", lambda why: nudges.append(why))
    ask = {"project": "kontrl", "title": "a task", "acceptance": "it works", "severity": "minor"}

    ctx = Ctx()
    routes.ROUTES["/api/dash/add-task"](ctx, dict(ask, dry_run=True), {})
    assert ctx.said[-1][0].get("dry_run") is True and not nudges, (ctx.said[-1], nudges)

    ctx = Ctx()
    routes.ROUTES["/api/dash/add-task"](ctx, ask, {})
    assert ctx.said[-1][0].get("ok") and nudges == ["task added"], (ctx.said[-1], nudges)
