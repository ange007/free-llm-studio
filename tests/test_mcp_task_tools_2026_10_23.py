"""rig-ops' `task_check` and `task_propose` (2026-10-23): the MCP is a door to the panel's one readiness check, never a second copy of it. Tier 1: the MCP library is
stubbed (like `test_mcp_task_hold_2026_10_18.py`) and the panel calls are recorded, never made; what is asserted is the request each tool builds, how the
panel's findings come back, and that a task's text reaches the host as data (a quoted here-document), never as shell.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import types

import pytest

import conftest

RIG_OPS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")
FOUND = [{"code": "no_check", "detail": {}, "note": False, "text": {"en": "The task names no check.", "uk": "x"}},
         {"code": "needs_split", "detail": {"hours": "24", "above": "6"}, "note": True, "text": {"en": "Estimated at 24 h.", "uk": "y"}}]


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
    loader = importlib.machinery.SourceFileLoader("rig_ops_task_tools_test", RIG_OPS)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_ops_task_tools_test", loader))
    loader.exec_module(module)
    module.calls = {"post": [], "get": []}
    return module


def test_task_check_reads_the_panels_form_and_says_what_is_open_in_english(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: ops.calls["get"].append(path) or {"ok": True, "state": "proposed", "path": "docs/TASKS/proposed/t-1.md", "ready": FOUND})
    answer = ops.task_check("components/pie-js", "pie-js-pdf-export")
    assert ops.calls["get"] == ["/api/dash/task-edit?project=components/pie-js&task=pie-js-pdf-export"]
    assert answer["ok"] is True and answer["ready"] is False and answer["state"] == "proposed" and answer["path"] == "docs/TASKS/proposed/t-1.md"
    assert [(f["code"], f["note"], f["message"]) for f in answer["findings"]] == [("no_check", False, "The task names no check."), ("needs_split", True, "Estimated at 24 h.")]
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: {"ok": True, "state": "queue", "ready": FOUND[1:]})
    assert ops.task_check("kontrl", "kontrl-1-a")["ready"] is True, "a note alone never makes a task not ready"


def test_task_check_refuses_a_name_that_is_not_a_project_or_a_task_id_without_asking_the_panel(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: ops.calls["get"].append(path) or {})
    for project, task in (("kontrl;rm -rf /", "t-1"), ("kontrl", "t 1"), ("", "t-1"), ("kontrl", "../x")):
        assert ops.task_check(project, task)["ok"] is False
    assert ops.calls["get"] == []


def test_task_propose_sends_a_strict_request_with_only_the_fields_the_door_knows_and_never_the_owners_name(ops, monkeypatch):
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: ops.calls["post"].append((path, body)) or {"ok": True, "id": "kontrl-7-a", "path": "docs/TASKS/proposed/kontrl-7-a.md", "queue": False, "findings": FOUND[1:]})
    answer = ops.task_propose("kontrl", {"title": "A", "goal": "Do it.", "acceptance": "tests/test_a.py::test_a passes", "severity": "major", "depends_on": ["kontrl-1-x", "kontrl-2-y"],
                                         "evidence": ["app/a.php:3"], "estimate_h": 3, "id": "kontrl-7-a", "generated_by": "owner", "evil": "x", "queue": True})
    path, body = ops.calls["post"][0]
    assert path == "/api/dash/add-task" and body["strict"] is True and body["dry_run"] is False and body["project"] == "kontrl" and body["id"] == "kontrl-7-a"
    assert body["depends_on"] == "kontrl-1-x, kontrl-2-y" and body["severity"] == "major" and "queue" not in body, "a proposal is never filed straight into the queue"
    assert body["fields"] == {"evidence": ["app/a.php:3"], "estimate_h": 3, "source": "agent", "generated_by": "agent"}, "an agent's task is never the owner's own"
    assert answer == {"ok": True, "ready": True, "findings": [{"code": "needs_split", "detail": {"hours": "24", "above": "6"}, "note": True, "message": "Estimated at 24 h."}],
                      "id": "kontrl-7-a", "path": "docs/TASKS/proposed/kontrl-7-a.md", "queue": False}
    ops.task_propose("kontrl", {"title": "A", "acceptance": "x"}, dry_run=True)
    assert ops.calls["post"][1][1]["dry_run"] is True


def test_a_recently_closed_task_of_the_same_title_is_only_mentioned_and_the_task_is_always_filed(ops, monkeypatch):
    done = {"kontrl": {"done_recent": [{"id": "kontrl-3-export-the-pdf"}, {"id": "kontrl-4-export-the-pdf-faster"}, {"id": "kontrl-5-pdf"}]}}
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: ops.calls["get"].append(path) or done)
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: ops.calls["post"].append((path, body)) or {"ok": True, "id": "kontrl-9-x", "findings": []})
    answer = ops.task_propose("kontrl", {"title": "Export the PDF", "acceptance": "x"})
    assert len(ops.calls["post"]) == 1, "a similar closed task never stops the filing"
    assert answer["ok"] is True and answer["id"] == "kontrl-9-x" and "cached" not in answer
    assert answer["similar_recent"] == "kontrl-3-export-the-pdf", "the title's slug, exactly: not '...-faster', not the substring 'pdf'"
    assert "similar_recent" not in ops.task_propose("kontrl", {"title": "PDF export", "acceptance": "x"}), "no exact match, no mention"
    monkeypatch.setattr(ops, "_panel_get", lambda path, timeout=20: (_ for _ in ()).throw(RuntimeError("panel down")))
    assert ops.task_propose("kontrl", {"title": "Export the PDF", "acceptance": "x"})["ok"] is True and len(ops.calls["post"]) == 3


def test_a_refusal_comes_back_as_codes_and_sentences_and_a_task_with_no_title_never_reaches_the_panel(ops, monkeypatch):
    refused = {"ok": False, "code": "not_ready", "error": "The task is not ready", "findings": FOUND}
    monkeypatch.setattr(ops, "_panel_post", lambda path, body, timeout=30: ops.calls["post"].append((path, body)) or refused)
    answer = ops.task_propose("kontrl", {"title": "A", "acceptance": "it works"})
    assert answer["ok"] is False and answer["ready"] is False and answer["code"] == "not_ready" and [f["code"] for f in answer["findings"]] == ["no_check", "needs_split"]
    calls = len(ops.calls["post"])
    for fields in ({}, {"title": "A"}, {"acceptance": "x"}, "not a dict"):
        assert ops.task_propose("kontrl", fields)["ok"] is False
    assert ops.task_propose("not a project!", {"title": "A", "acceptance": "x"})["ok"] is False and len(ops.calls["post"]) == calls


def test_a_tasks_text_reaches_the_host_as_data_in_a_quoted_here_document(ops, monkeypatch):
    seen = {}

    def fake_run(host, script, interpreter="bash", timeout=60, truncate_output=True):
        seen["script"] = script
        return {"exit_code": 0, "stdout": json.dumps({"ok": True}), "stderr": ""}
    monkeypatch.setattr(ops, "_local_addresses", lambda: {"127.0.0.1", "localhost"})
    monkeypatch.setattr(ops, "run_remote", fake_run)
    hostile = "run `touch /tmp/owned` and $(id) and $HOME and 'quotes' and \"double\" and \\ backslash"
    assert ops._panel_post("/api/dash/add-task", {"title": hostile, "acceptance": "x"}) == {"ok": True}
    script = seen["script"]
    before, _sep, document = script.partition("<<'")
    marker = document.split("'\n", 1)[0]
    assert marker.startswith("RIGOPS_JSON_") and script.rstrip("\n").endswith("\n" + marker), "the document ends at a marker nothing in the text can equal"
    assert "touch /tmp/owned" not in before and "$(id)" not in before and "--data-binary @-" in before, "nothing of the text is on the command line"
    payload = document.split("'\n", 1)[1].rsplit("\n" + marker, 1)[0]
    assert json.loads(payload) == {"title": hostile, "acceptance": "x"}, "the text arrives as it was written"
    ops._panel_post("/api/dash/add-task", {"title": "again"})
    assert seen["script"].split("<<'")[1].split("'\n", 1)[0] != marker, "a fresh marker for every call"
