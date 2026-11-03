"""A park ends with its task (rig-panel-2026-10-18-a-park-outlives-its-task).

Live, 2026-10-18: 6 parks read `active: true`, five of them on tasks in their project's `docs/TASKS/done/` or with no task file left, while the inbox (which
builds its cards from open task files) showed one. `rigcore.common.parkclose` is the one rule: a task is OPEN while its file is in `docs/TASKS/` (or
`proposed/`), DONE in `done/`, GONE in none of them, UNKNOWN when the directory cannot be told. The hourly `rig-stale-holds --lift` closes a park of a
done task at once and of a gone one on the second look; the parks list (`list_parks`) and the MCP `parks` leave closed parks out unless asked.
Tier 1: files in `tmp_path`, no panel, no model.
"""
import importlib
import importlib.machinery
import importlib.util
import json
import os
import sys
import types

import pytest

import conftest

NOW = 2_000_000_000.0
PROJECT = "libs/some-lib"                  # two path parts, as a real project key can be
DONE_TASK, GONE_TASK, OPEN_TASK, PROPOSED_TASK = "lib-14-done-one", "lib-15-gone-one", "lib-16-open-one", "lib-17-proposed-one"
FILE_TEXT = "---\nseverity: low\nacceptance: it passes\n---\n# the task\n"
parked = parkclose = None


@pytest.fixture(autouse=True)
def _fresh_rigcore():
    global parked, parkclose
    conftest._purge_rigcore()
    parked = importlib.import_module("rigcore.common.parked")
    parkclose = importlib.import_module("rigcore.common.parkclose")
    conftest._point_registry()
    yield


def _write(path, text=FILE_TEXT):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _world(tmp_path, open_files=(OPEN_TASK,), done_files=(DONE_TASK,), proposed_files=(PROPOSED_TASK,)):
    """`(goal-records folder, projects root)`: the project's task directory holds the given files; every task of the test is parked."""
    folder, root = str(tmp_path / "goals"), str(tmp_path / "projects")
    os.makedirs(folder)
    tasks = os.path.join(root, PROJECT, "docs", "TASKS")
    os.makedirs(tasks)
    for name in open_files:
        _write(os.path.join(tasks, name + ".md"))
    for name in done_files:
        _write(os.path.join(tasks, "done", name + ".md"))
    for name in proposed_files:
        _write(os.path.join(tasks, "proposed", name + ".md"))
    for name in (DONE_TASK, GONE_TASK, OPEN_TASK, PROPOSED_TASK):
        parked.park(folder, PROJECT, name, "same_red", "the same red line twice", "ad90de1a-0000", "task/x", now=NOW - 5 * 86400)
    return folder, root


def _store(folder):
    with open(os.path.join(folder, parked.FILE), encoding="utf-8") as fh:
        return json.load(fh)


def _key(task):
    return "%s/%s" % (PROJECT, task)


# ------------------------------------------------------------------------------------------------ the reading of the files

def test_a_task_is_open_in_tasks_or_proposed_done_in_done_gone_in_none_and_unknown_when_the_directory_is_not_there(tmp_path):
    _folder, root = _world(tmp_path)
    state = lambda task, project=PROJECT: parkclose.file_state(root, project, task)           # noqa: E731
    assert (state(OPEN_TASK), state(PROPOSED_TASK), state(DONE_TASK), state(GONE_TASK)) == ("open", "open", "done", "gone")
    assert state(OPEN_TASK, "libs/not-on-this-host") == "unknown", "no task directory: this host does not hold the project's files, nothing is finished"
    assert state("../etc/passwd") == "unknown" and state("") == "unknown", "a name that is not a task slug is never judged"
    assert parkclose.closed_why(root, PROJECT, DONE_TASK) == "task done" and parkclose.closed_why(root, PROJECT, GONE_TASK) == "task gone"
    assert parkclose.closed_why(root, PROJECT, OPEN_TASK) == "" and parkclose.closed_why(root, "libs/not-on-this-host", GONE_TASK) == ""


def test_a_task_directory_that_cannot_be_listed_tells_nothing(tmp_path, monkeypatch):
    _folder, root = _world(tmp_path)
    real = os.listdir

    def listdir(path):
        if str(path).endswith("TASKS"):
            raise PermissionError(13, "denied", str(path))
        return real(path)
    monkeypatch.setattr(os, "listdir", listdir)
    assert parkclose.file_state(root, PROJECT, GONE_TASK) == "unknown", "an unreadable mount is never a finished task"


# ------------------------------------------------------------------------------------------------ the sweep

def test_a_park_on_a_done_task_is_closed_at_once_and_holds_nothing_after(tmp_path):
    folder, root = _world(tmp_path)
    assert parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, DONE_TASK, None, folder=folder, now=NOW)[0] == "same_red", "before: it holds"
    report = parkclose.close_dead_parks(folder, root, now=NOW)
    closed = {r["key"]: r for r in report if r["action"] == "closed"}
    assert set(closed) == {_key(DONE_TASK)} and closed[_key(DONE_TASK)]["why"] == "task done"
    entry = _store(folder)[_key(DONE_TASK)]
    assert entry["closed_at"] == NOW and entry["closed_why"] == "task done" and entry["kind"] == "same_red", "the record stays, with when and why"
    assert _key(DONE_TASK) not in parked.read_parks(folder) and _key(DONE_TASK) in parked.read_parks(folder, include_closed=True)
    assert parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, DONE_TASK, None, folder=folder, now=NOW + 1) == ("", ""), "after: it holds nothing"
    assert all(r["action"] != "closed" for r in parkclose.close_dead_parks(folder, root, now=NOW + 60)), "a closed park is not closed again"
    assert _store(folder)[_key(DONE_TASK)]["closed_at"] == NOW


def test_a_park_on_a_missing_task_is_closed_on_the_second_look_half_an_hour_later(tmp_path):
    folder, root = _world(tmp_path)
    first = parkclose.close_dead_parks(folder, root, now=NOW)
    assert [(r["key"], r["action"]) for r in first if r["key"] == _key(GONE_TASK)] == [(_key(GONE_TASK), "confirming")]
    assert not _store(folder)[_key(GONE_TASK)].get("closed_at") and _store(folder)[_key(GONE_TASK)]["gone_seen"] == NOW, "one look is not enough"
    assert _key(GONE_TASK) in parked.read_parks(folder), "still a park"
    parkclose.close_dead_parks(folder, root, now=NOW + parkclose.GONE_CONFIRM_S - 1)
    assert not _store(folder)[_key(GONE_TASK)].get("closed_at"), "not before the time"
    second = parkclose.close_dead_parks(folder, root, now=NOW + parkclose.GONE_CONFIRM_S)
    assert [(r["key"], r["action"], r["why"]) for r in second if r["key"] == _key(GONE_TASK)] == [(_key(GONE_TASK), "closed", "task gone")]
    entry = _store(folder)[_key(GONE_TASK)]
    assert entry["closed_why"] == "task gone" and entry["closed_at"] == NOW + parkclose.GONE_CONFIRM_S and "gone_seen" not in entry
    assert _key(GONE_TASK) not in parked.read_parks(folder)


def test_a_file_missing_for_a_moment_is_not_a_gone_task(tmp_path):
    """A sync replaces a file in two steps: one look that finds it missing, and a later one that finds it back, close nothing."""
    folder, root = _world(tmp_path)
    parkclose.close_dead_parks(folder, root, now=NOW)
    assert _store(folder)[_key(GONE_TASK)]["gone_seen"] == NOW
    _write(os.path.join(root, PROJECT, "docs", "TASKS", GONE_TASK + ".md"))
    again = parkclose.close_dead_parks(folder, root, now=NOW + 3600)
    assert [(r["key"], r["action"]) for r in again] == [(_key(GONE_TASK), "seen-again")]
    assert "gone_seen" not in _store(folder)[_key(GONE_TASK)] and not _store(folder)[_key(GONE_TASK)].get("closed_at")


def test_a_park_on_an_open_task_stays_and_so_does_one_on_a_proposed_task(tmp_path):
    folder, root = _world(tmp_path)
    parkclose.close_dead_parks(folder, root, now=NOW)
    parkclose.close_dead_parks(folder, root, now=NOW + 2 * parkclose.GONE_CONFIRM_S)
    store = _store(folder)
    for task in (OPEN_TASK, PROPOSED_TASK):
        assert not store[_key(task)].get("closed_at") and "closed_why" not in store[_key(task)], task
        assert _key(task) in parked.read_parks(folder)
        assert parked.owner_hold_detail([], parked.read_parks(folder), PROJECT, task, None, folder=folder, now=NOW)[0] == "same_red"


def test_a_project_this_host_has_no_files_for_is_left_alone(tmp_path):
    folder, root = _world(tmp_path)
    parked.park(folder, "libs/elsewhere", "x-1-some-task", "same_red", "why", "ad90de1a", "task/y", now=NOW)
    for later in (NOW, NOW + 2 * parkclose.GONE_CONFIRM_S):
        parkclose.close_dead_parks(folder, root, now=later)
    entry = _store(folder)["libs/elsewhere/x-1-some-task"]
    assert not entry.get("closed_at") and "gone_seen" not in entry


def test_a_dry_run_says_what_it_would_do_and_writes_nothing(tmp_path):
    folder, root = _world(tmp_path)
    before = open(os.path.join(folder, parked.FILE), encoding="utf-8").read()
    report = parkclose.close_dead_parks(folder, root, now=NOW, write=False)
    assert {(r["key"], r["action"]) for r in report} == {(_key(DONE_TASK), "closed"), (_key(GONE_TASK), "confirming")}
    assert open(os.path.join(folder, parked.FILE), encoding="utf-8").read() == before


def test_a_closed_park_is_replaced_by_the_next_park_of_the_task_and_dropped_after_thirty_days(tmp_path):
    folder, root = _world(tmp_path)
    parkclose.close_dead_parks(folder, root, now=NOW)
    # the task comes back and the same room parks it again: the closed record is replaced, not kept as the answer
    assert parked.park(folder, PROJECT, DONE_TASK, "same_red", "the same red line twice", "ad90de1a-0000", "task/x", now=NOW + 10) is True
    assert not _store(folder)[_key(DONE_TASK)].get("closed_at") and _key(DONE_TASK) in parked.read_parks(folder)
    parkclose.close_dead_parks(folder, root, now=NOW + 20)                  # done again: closed again
    assert _store(folder)[_key(DONE_TASK)]["closed_at"] == NOW + 20
    swept = parkclose.close_dead_parks(folder, root, now=NOW + 20 + parkclose.KEEP_CLOSED_S + 1)
    assert (_key(DONE_TASK), "pruned") in {(r["key"], r["action"]) for r in swept} and _key(DONE_TASK) not in _store(folder)


# ------------------------------------------------------------------------------------------------ the list

def test_the_parks_list_reports_only_parks_of_open_tasks_by_default_and_the_closed_ones_with_a_flag(tmp_path):
    folder, root = _world(tmp_path)
    got = parkclose.list_parks(folder, root, rows=[])
    assert sorted(p["task"] for p in got) == sorted([OPEN_TASK, PROPOSED_TASK]), "the done and the missing task are not reported, swept or not"
    assert all(p["active"] and p["holds"] == "same_red" and p["closed"] is False for p in got)
    everything = {p["task"]: p for p in parkclose.list_parks(folder, root, include_closed=True, rows=[])}
    assert set(everything) == {DONE_TASK, GONE_TASK, OPEN_TASK, PROPOSED_TASK}
    for task, why in ((DONE_TASK, "task done"), (GONE_TASK, "task gone")):
        assert everything[task]["closed"] is True and everything[task]["active"] is False and everything[task]["closed_why"] == why and everything[task]["holds"] == ""
        assert everything[task]["reason"] == why
    assert everything[OPEN_TASK]["active"] is True


def test_after_the_sweep_the_list_reads_the_stored_closing_and_still_hides_it(tmp_path):
    folder, root = _world(tmp_path)
    parkclose.close_dead_parks(folder, root, now=NOW)
    parkclose.close_dead_parks(folder, root, now=NOW + parkclose.GONE_CONFIRM_S)
    assert sorted(p["task"] for p in parkclose.list_parks(folder, root, rows=[])) == sorted([OPEN_TASK, PROPOSED_TASK])
    stored = {p["task"]: p for p in parkclose.list_parks(folder, root, include_closed=True, rows=[]) if p["closed"]}
    assert stored[DONE_TASK]["closed_at"] == NOW and stored[GONE_TASK]["closed_at"] == NOW + parkclose.GONE_CONFIRM_S
    # a task file that came back after the park was closed does not undo the record: the list says what the sweep recorded
    _write(os.path.join(root, PROJECT, "docs", "TASKS", DONE_TASK + ".md"))
    assert DONE_TASK not in {p["task"] for p in parkclose.list_parks(folder, root, rows=[])}


def test_a_park_the_owner_lifted_is_listed_only_with_the_closed_ones_as_inactive_not_as_closed(tmp_path):
    # 2026-11-03 (`lifecycle.caps_are_waits`): 33 of 48 listed parks no longer held their task - a park that holds nothing is not in the plain list
    folder, root = _world(tmp_path)
    parked.park(folder, PROJECT, OPEN_TASK, "same_red", "an old park", "bbbbbbbb", "task/old", now=1_000_000_000.0)    # parked long ago
    task_file = os.path.join(root, PROJECT, "docs", "TASKS", OPEN_TASK + ".md")
    _write(task_file, "---\nseverity: low\ncleared_on: 2026-10-01\nacceptance: it passes\n---\n# the task\n")        # the owner's own mark, later than the park
    assert OPEN_TASK not in {p["task"] for p in parkclose.list_parks(folder, root, rows=[])}
    got = {p["task"]: p for p in parkclose.list_parks(folder, root, include_closed=True, rows=[])}
    assert got[OPEN_TASK]["closed"] is False and got[OPEN_TASK]["active"] is False


# ------------------------------------------------------------------------------------------------ rig-stale-holds

def _stale(tmp_path):
    return conftest.load_stale_holds(tmp_path)


def test_the_stale_sweep_closes_a_park_of_a_done_task_with_lift_and_only_reports_without_it(tmp_path):
    folder, root = _world(tmp_path)
    module = _stale(tmp_path)
    notified = {}
    rows = [h for h in module.run(NOW, module.DEFAULT_GRACE_H, False, notified, notify_dry_run=True, park_dir=folder, park_root=root) if h["kind"] == "task_park"]
    assert {(h["id"], h["status"], h["detail"].split(" (")[0]) for h in rows} == {(_key(DONE_TASK), "stale-reported", "task done"),
                                                                                  (_key(GONE_TASK), "stale-reported", "task gone")}
    assert not _store(folder)[_key(DONE_TASK)].get("closed_at"), "read-only: nothing written without --lift"
    assert notified == {}, "a park of a finished task is housekeeping, not an alarm"
    rows = [h for h in module.run(NOW, module.DEFAULT_GRACE_H, True, notified, notify_dry_run=True, park_dir=folder, park_root=root) if h["kind"] == "task_park"]
    assert {(h["id"], h["status"]) for h in rows} == {(_key(DONE_TASK), "stale-lifted"), (_key(GONE_TASK), "stale-reported")}
    assert _store(folder)[_key(DONE_TASK)]["closed_why"] == "task done" and not _store(folder)[_key(GONE_TASK)].get("closed_at")
    rows = [h for h in module.run(NOW + 3600, module.DEFAULT_GRACE_H, True, notified, notify_dry_run=True, park_dir=folder, park_root=root)
            if h["kind"] == "task_park"]
    assert [(h["id"], h["status"], h["detail"]) for h in rows] == [(_key(GONE_TASK), "stale-lifted", "task gone")]
    assert _store(folder)[_key(OPEN_TASK)].get("closed_at") is None and notified == {}


def test_a_host_with_no_park_store_has_no_park_rows(tmp_path):
    module = _stale(tmp_path)
    assert module.sweep_task_parks(NOW, True, goal_dir=str(tmp_path / "nothing-here"), root=str(tmp_path)) == []


class _NoRigcore:
    """A meta-path finder that makes every `rigcore` import fail, as on the gateway (104), which carries no rigcore."""
    def find_spec(self, name, path=None, target=None):
        if name == "rigcore" or name.startswith("rigcore."):
            raise ImportError("no rigcore on this host: " + name)
        return None


def test_the_watchdog_still_runs_on_a_host_without_rigcore(tmp_path, monkeypatch):
    """Live 2026-10-18 on the gateway: rig-stale-holds.service `failed` with `ModuleNotFoundError: rigcore` (104 has no rigcore, only a shared copy of
    filestore) - the pauses, pins and denies it exists to catch went unwatched. The parks and paused-room checks need rigcore and are skipped there."""
    conftest._purge_rigcore()
    blocker = _NoRigcore()
    sys.meta_path.insert(0, blocker)
    fake_fs = types.ModuleType("filestore")
    fake_fs.write_json = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "filestore", fake_fs)
    for key, value in {"RIG_STALE_HOLDS_PROVIDERS_YAML": tmp_path / "providers.yaml", "RIG_STALE_HOLDS_LITELLM_ENV": tmp_path / "litellm.env",
                       "RIG_COOLDOWN_SNAPSHOT": tmp_path / "cooldowns.json", "RIG_STALE_HOLDS_MODEL_REPAIR_STATE": tmp_path / "mr.json",
                       "RIG_STALE_HOLDS_BRIDGE_STATE": tmp_path / "bridge.json", "RIG_GOAL_DIR": tmp_path / "goals",
                       "RIG_STALE_HOLDS_AUTODISPATCH_STATE": tmp_path / "ad.json", "RIG_STALE_HOLDS_PANEL_TOKEN_FILE": tmp_path / "token",
                       "RIG_STALE_HOLDS_STATE_DIR": tmp_path / "state"}.items():
        monkeypatch.setenv(key, str(value))
    (tmp_path / "providers.yaml").write_text("enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n    reason: spent\n",
                                             encoding="utf-8")
    try:
        loader = importlib.machinery.SourceFileLoader("rig_stale_holds_norigcore", conftest.STALE_HOLDS_PATH)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_stale_holds_norigcore", loader))
        loader.exec_module(module)
    finally:
        sys.meta_path.remove(blocker)
    assert module._parkclose is None and module._places is None and module._records is None and module._fs is fake_fs
    assert module.sweep_task_parks(NOW, True, goal_dir=str(tmp_path), root=str(tmp_path)) == []
    assert module.check_paused_rooms(NOW, rooms=[{"cid": "a", "status": "paused"}]) == []
    results = module.run(NOW, module.DEFAULT_GRACE_H, False, {}, notify_dry_run=True)
    assert [(h["kind"], h["status"]) for h in results] == [("paused", "stale-reported")], "the gateway's own checks ran"
