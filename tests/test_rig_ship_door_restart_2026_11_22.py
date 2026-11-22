# -*- coding: utf-8 -*-
"""rig/rig-ship restarts the Task Assessment door when a file it imports changes on 104.

Measured 2026-11-22: a ship wrote /etc/litellm/task_analysis.py, but task-assessment-http (a long-running process that imports its modules once)
kept the old code and answered 400 until someone restarted it by hand. The set of files the door imports is DERIVED from the door's code in the
pinned core (rs.door_modules); this test checks that derivation against an independent walk (the ast module) over the real core, so it cannot drift.
The restart is once per ship, only for an ACTIVE unit (the door is opt-in: a ship never starts it), and keeps the token (only --rotate-token changes it).
"""
import ast
import os

import conftest
from test_rig_ship import rs

CORE_DIRS = ("litellm", "lib")


def _core_sources():
    out = {}
    for d in CORE_DIRS:
        folder = os.path.join(conftest.REPO_ROOT, "core", d)
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    out[name[:-3]] = handle.read()
    return out


def _ast_closure(sources, root):
    """Every sibling module reachable from `root` through import statements at any depth (lazy ones inside functions too)."""
    seen, todo = set(), [root]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        for node in ast.walk(ast.parse(sources[name])):
            found = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else \
                [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
            todo.extend(m for m in found if m in sources and m not in seen)
    return seen


def _live(core_path):
    res = rs.resolve(core_path)
    assert res.kind == "files" and res.targets, (core_path, res)
    return [(t.host, t.live, False) for t in res.targets if t.role == "write"]


def test_the_covered_set_is_the_doors_imports():
    sources = _core_sources()
    covered = rs.door_modules(sources)
    assert covered == _ast_closure(sources, rs.DOOR_MODULE)
    # the ones the door names itself, eager and lazy
    assert {"task_assessment_http", "task_analysis", "task_capabilities", "filestore", "gateway_store", "lane_roles"} <= covered
    assert "litellm-reload" not in covered and "model_guard" not in covered


def test_the_door_module_and_tool_exist_in_the_core():
    assert os.path.isfile(os.path.join(conftest.REPO_ROOT, "core", "litellm", rs.DOOR_MODULE + ".py"))
    assert os.path.isfile(os.path.join(conftest.REPO_ROOT, "core", "litellm", "task-assessment-http"))
    assert rs.DOOR_UNIT == "task-assessment-http"


def test_a_changed_door_module_schedules_one_restart():
    mods = rs.door_modules(_core_sources())
    changed = _live("core/litellm/task_analysis.py") + _live("core/litellm/task_capabilities.py") + _live("core/litellm/task_assessment_http.py")
    assert ("104", "/etc/litellm/task_analysis.py", False) in changed
    act = rs.post_actions(changed, set(), door_mods=mods)
    assert act["restart_if_active"] == [("104", "task-assessment-http")]
    assert act["restart"] == [] and act["litellm"] is False


def test_a_changed_library_module_the_door_imports_schedules_it_too():
    mods = rs.door_modules(_core_sources())
    act = rs.post_actions(_live("core/lib/filestore.py"), set(), door_mods=mods)
    assert act["restart_if_active"] == [("104", "task-assessment-http")]


def test_the_doors_tool_and_unit_file_schedule_it():
    mods = rs.door_modules(_core_sources())
    for path in ("core/litellm/task-assessment-http", "core/litellm/task-assessment-http.service"):
        assert rs.post_actions(_live(path), set(), door_mods=mods)["restart_if_active"] == [("104", "task-assessment-http")], path


def test_an_unrelated_file_does_not():
    mods = rs.door_modules(_core_sources())
    assert "lane_wait" not in mods
    for changed in (_live("core/litellm/lane_wait.py"), _live("core/litellm/model-guard"), [("109", "/etc/litellm/task_analysis.py", False)], []):
        assert rs.post_actions(changed, set(), door_mods=mods)["restart_if_active"] == [], changed


def test_without_a_derived_set_nothing_restarts_the_door_by_a_module():
    assert rs.post_actions(_live("core/litellm/task_analysis.py"), set())["restart_if_active"] == []


def test_the_restart_leaves_an_inactive_door_alone_and_keeps_the_token():
    script = rs.script_restart_if_active("task-assessment-http", 1700000000)
    assert "is-active --quiet" in script and "left alone" in script and "systemctl restart" in script
    assert "token" not in script.lower() and "rotate" not in script.lower()
    unit = os.path.join(conftest.REPO_ROOT, "core", "litellm", "task-assessment-http.service")
    with open(unit, encoding="utf-8") as handle:
        assert "ExecStartPre=/usr/local/bin/task-assessment-http --provision-token" in handle.read()   # creates the token only when missing


def test_verify_asks_the_unit_and_an_unauthenticated_post_and_never_reads_the_token():
    script = rs.script_verify_door()
    assert "DOOR-ACTIVE" in script and "DOOR-HTTP" in script and "/v1/task-assessment" in script
    assert "assessment-token" not in script and "--export-token" not in script and "Authorization" not in script


def test_restart_units_does_not_restart_the_door_a_second_time():
    class Tr:
        def __init__(self):
            self.ran = []

        def run(self, host, script, timeout=0):
            self.ran.append(script)
            return 0, "UNIT task-assessment-http simple active\n" if "systemctl show" in script else "ok\n"

    tr = Tr()
    act = {"restart": [], "restart_if_active": [("104", "task-assessment-http")], "units": [("104", "task-assessment-http")]}
    restarted, failed = rs.restart_changed_units(tr, act, 1700000000)
    assert not failed and restarted == set()
    assert not any("systemctl restart" in s for s in tr.ran)
