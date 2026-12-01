"""Only the explicit temporary create mode registers automatic project cleanup."""
import types

import pytest

import rigconf
from rigcore.common import agentwork, filestore
from rigcore.panel import projectnew


@pytest.fixture
def creator(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    root.mkdir()
    goals = tmp_path / "goals"
    monkeypatch.setattr(projectnew, "_legacy_panel", types.SimpleNamespace(PROJECTS_ROOT=str(root), SNAP_DIR=str(goals), known_projects=lambda: [], _CACHE={}))
    monkeypatch.setattr(projectnew._config, "goal_dir", lambda: str(goals))
    monkeypatch.setattr(projectnew._config, "rig_setting", lambda key, default: default)
    monkeypatch.setattr(projectnew._settings, "get", lambda key: 45)
    conf = tmp_path / "rig.conf"                       # a new project starts on the task store, and the store-projects setting goes through this one
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    for key in ("RIG_TASKS_STORE_PROJECTS", "RIG_TASKS_HISTORY_PROJECTS"):
        monkeypatch.delenv(key, raising=False)
    calls = []
    host = types.SimpleNamespace(record_project=lambda *a: calls.append(a))
    return root, goals, host, calls


def test_temporary_create_registers_owned_directory_without_external_sync(creator):
    root, goals, host, calls = creator
    request = dict(name="agent-fixture-12345678", temporary=True)
    preview, status = projectnew.new_project(dict(request, action="preview"), host=host)
    assert status == 200
    made, status = projectnew.new_project(dict(request, action="create", confirm=preview["plan"]["digest"]), host=host)
    assert status == 200 and made["temporary"] and made["cleanup_minutes"] == 45
    saved = filestore.read_json(str(goals / "agent-work" / "projects.json"), {}, dict)
    assert saved[request["name"]]["path"] == str(root / request["name"])
    assert saved[request["name"]]["inode"] == (root / request["name"]).stat().st_ino
    assert calls == []


def test_prefix_alone_keeps_the_normal_persistent_create_flow(creator):
    root, goals, host, calls = creator
    preview, _ = projectnew.new_project(dict(name="agent-normal", action="preview"), host=host)
    made, status = projectnew.new_project(dict(name="agent-normal", action="create", confirm=preview["plan"]["digest"]), host=host)
    assert status == 200 and not made.get("temporary") and calls
    assert not (goals / "agent-work" / "projects.json").exists()


def test_temporary_invalid_name_is_refused_before_any_directory_is_made(creator):
    root, goals, host, calls = creator
    made, status = projectnew.new_project(dict(name="ordinary", action="create", temporary=True, confirm="anything"), host=host)
    assert status == 400 and list(root.iterdir()) == [] and calls == []
