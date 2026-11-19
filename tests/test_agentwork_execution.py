"""Temporary project cleanup and the real room-creation entry share the execution guard."""
import importlib
import types

import pytest

from rigcore.common import agentwork as work
from rigcore.common import config
from rigcore import dispatch


NAME = "agent-execution-fixture"


@pytest.fixture(autouse=True)
def _the_modules_in_force():
    """The code under test imports `rigcore.*` at call time; another test of the same worker may have purged `sys.modules`, so the
    module objects bound at collection would be stale ones that the code under test never reads. Bind the ones now in force."""
    global work, config, dispatch
    work = importlib.import_module("rigcore.common.agentwork")
    config = importlib.import_module("rigcore.common.config")
    dispatch = importlib.import_module("rigcore.dispatch")


@pytest.mark.parametrize("surface", ["host", "container"])
def test_result_store_defaults_to_the_process_snapshot_directory(monkeypatch, tmp_path, surface):
    snapshots = tmp_path / surface / "run-snapshots"
    monkeypatch.setattr(config, "SNAP_DIR", str(snapshots))
    monkeypatch.setattr(config, "goal_dir", lambda *a: str(tmp_path / "unrelated-goals"))
    monkeypatch.setattr(config, "rig_setting", lambda name, default: default)
    assert work.store_dir() == str(snapshots / "agent-work")


def test_result_store_explicit_setting_overrides_process_snapshot_default(monkeypatch, tmp_path):
    override = tmp_path / "configured-store"
    monkeypatch.setenv("AGENT_WORK_DIR", str(override))
    assert work.store_dir() == str(override)


@pytest.fixture
def store(monkeypatch, tmp_path):
    folder = tmp_path / "store"
    monkeypatch.setattr(work, "store_dir", lambda: str(folder))
    return folder


@pytest.mark.parametrize("marker", ["removed_at", "deleting_at"])
def test_execution_guard_refuses_cleaned_or_deleting_project(store, marker):
    work.fs.write_json(str(store / "projects.json"), {NAME: {marker: 100}})
    entered = False
    with pytest.raises(OSError, match="cleaned up"):
        with work.project_execution([NAME]):
            entered = True
    assert entered is False


def test_execution_guard_does_not_infer_ownership_from_prefix(store):
    with work.project_execution([NAME]):
        assert not (store / "projects.json").exists()


def test_actual_create_room_delegates_under_guard_and_stops_after_cleanup(store, monkeypatch):
    work.fs.write_json(str(store / "projects.json"), {NAME: {"created_at": 100}})
    spec = types.SimpleNamespace(projects=[NAME])
    calls = []
    response = {"id": "fixture-room"}
    monkeypatch.setattr(dispatch, "_create_room", lambda passed, **kwargs: calls.append((passed, kwargs)) or response)
    post, get, keys, settings, on_retry, verify = [object() for _ in range(6)]
    assert dispatch.create_room(spec, post, get, keys, settings, on_retry, verify, True, 2) is response
    assert calls == [(spec, dict(post=post, get=get, keys=keys, settings=settings,
                                 on_retry=on_retry, verify=verify, verify_landed=True, attempts=2))]
    work.fs.write_json(str(store / "projects.json"), {NAME: {"removed_at": 200}})
    with pytest.raises(OSError, match="cleaned up"):
        dispatch.create_room(spec)
    assert len(calls) == 1


def test_actual_create_room_does_not_delegate_during_deletion(store, monkeypatch):
    work.fs.write_json(str(store / "projects.json"), {NAME: {"deleting_at": 100}})
    monkeypatch.setattr(dispatch, "_create_room", lambda *a, **kw: pytest.fail("removed project must never reach Canvas"))
    with pytest.raises(OSError, match="cleaned up"):
        dispatch.create_room(types.SimpleNamespace(projects=[NAME]))
