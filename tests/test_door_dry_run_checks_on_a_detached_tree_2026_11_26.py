"""The door's dry run runs the readiness check whether or not a write could land (2026-11-26).

`rig-ops task_propose(project="free-llm-studio", fields, dry_run=True)` answered `{"ready": true, "findings": []}` (and an error that the tree is on no
branch) for four task files `task_check` then refused. Two faults: `panel.taskwrite.add_task_write` asked "is the checkout on a branch" BEFORE it ran
`taskready` - the rig's own tree is held on no branch by rig-ship, so a dry run (and a strict refusal) never reached the check - and the MCP's
`_task_answer` read an answer with no findings as "ready" even when the panel said it checked nothing."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")


def _git(cwd, *args):
    return subprocess.run(("git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd)) + args, check=True, capture_output=True, text=True).stdout


def _detached_project(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "app.txt").write_text("1\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "checkout", "-q", "--detach", "HEAD")
    rs.PROJECTS_ROOT = str(root.parent)
    monkeypatch.setattr(rs, "known_projects", lambda: ["kontrl"])
    monkeypatch.setattr(rs, "project_task_prefix_and_next", lambda project: ("kontrl", 1))
    return rs, root


READY = {"check": "pytest tests/test_a.py", "new_files": "tests/test_a.py", "files": "tests/test_a.py", "evidence": ["app.txt:1"]}      # a new test file, as the check wants it


def _ask(rs, **more):
    return rs.add_task_write(dict({"project": "kontrl", "title": "a task", "acceptance": "it works", "severity": "minor", "strict": True}, **more))


def test_a_dry_run_on_a_tree_with_no_branch_reports_what_the_check_finds(tmp_path, monkeypatch):
    rs, root = _detached_project(tmp_path, monkeypatch)
    payload, status = _ask(rs, dry_run=True)
    assert "no_check" in [row["code"] for row in payload["findings"]], payload
    assert "branch" not in str(payload.get("error", "")) and "rig-ship" not in str(payload.get("error", "")), "the answer is the check's, not where a write could land"
    assert not list((root / "docs" / "TASKS" / "proposed").iterdir())


def test_a_ready_task_dry_run_on_a_tree_with_no_branch_is_ok_and_writes_nothing(tmp_path, monkeypatch):
    rs, root = _detached_project(tmp_path, monkeypatch)
    payload, status = _ask(rs, dry_run=True, fields=READY)
    assert status == 200 and payload["ok"] and payload["dry_run"] is True and not [row for row in payload["findings"] if not row.get("note")], payload
    assert not list((root / "docs" / "TASKS" / "proposed").iterdir())


def test_a_real_strict_call_on_a_tree_with_no_branch_says_what_is_open_first_and_the_branch_when_it_is_ready(tmp_path, monkeypatch):
    rs, root = _detached_project(tmp_path, monkeypatch)
    payload, status = _ask(rs)
    assert "no_check" in [row["code"] for row in payload["findings"]], payload
    payload, status = _ask(rs, fields=READY)
    assert status == 409 and "rig-ship" in payload["error"], (status, payload)
    assert not list((root / "docs" / "TASKS" / "proposed").iterdir())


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_dry_run_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_dry_run_test", loader))
    loader.exec_module(module)
    return module


def test_an_answer_that_checked_nothing_is_never_ready(ops):
    refused = ops._task_answer({"ok": False, "error": "kontrl is on no branch"})
    assert refused["ready"] is False and refused["findings"] == [] and refused["ok"] is False
    assert ops._task_answer({"ok": True, "dry_run": True, "findings": []})["ready"] is True
    assert ops._task_answer({"ok": True, "state": "proposed", "ready": []})["ready"] is True
