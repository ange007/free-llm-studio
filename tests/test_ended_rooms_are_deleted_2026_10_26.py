"""rig-room-2026-10-26-ended-rooms-are-deleted-not-just-marked.

100 rooms stood on 2026-10-26, 40 of them garbage (31 reviewers paused or given up on a hung route, 9 older attempts). `room-superseded-close` only MARKED
a superseded attempt, skipped any tree holding an untracked `node_modules`, and its stale and pause passes only listed (dry run). The rule these tests pin:
an ENDED room is DELETED through the panel's own `delete` after a grace (a registry value), a tree counts as clean when only generated files are untracked,
real work is saved first (names only in the log), a broken worktree is tarred without `node_modules`, a room the panel refuses (`working`) or whose work
cannot be saved is kept, a reviewer is never kept for its tree, a branch is never deleted, and a dry run does nothing. Tier 1, real git in tmp dirs, no network.
"""
import calendar
import datetime
import os
import subprocess
import tarfile

import pytest

import conftest

REPO = conftest.REPO_ROOT
HOSTS = os.path.join(REPO, "devtools-stacks", "host-scripts")
NOW = 1_800_000_000.0
OLD = "0ld00001-aaaa-4000-8000-000000000001"
NEW = "new00002-aaaa-4000-8000-000000000002"
REV = "rev00003-aaaa-4000-8000-000000000003"
SECRET_TEXT = "PRIVATE-CONTENT-MUST-NOT-BE-LOGGED"


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    yield


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root)) + args, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, "git %s: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _repo(root, commit=True):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    if commit:
        (root / "README.md").write_text("hi\n", encoding="utf-8")
        _git(root, "add", "README.md")
        _git(root, "commit", "-q", "-m", "init")


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def _room(cid, status, idle_h, created_h, task="t1", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(created_h), "updated_at": _stamp(idle_h),
            "tags": dict({"task": task, "project": "proj", "workdir": "/workspace/.worktrees/%s/proj" % cid,
                          "branch": "task/t1-" + cid[:8]}, **tags)}


class Sweep:
    """The script `room-superseded-close` with the canvas, the panel and the records replaced by what a test says."""

    def __init__(self, tmp_path, monkeypatch, rooms, goals=None, live=True, refuse=None):
        module = conftest._load_module_from_path(os.path.join(HOSTS, "room-superseded-close"), "room_superseded_close_1026", {})
        self.module, self.tmp = module, tmp_path
        module.REFUSED_FILE = str(tmp_path / "stale-delete-refused.json")
        module.PROJECTS_ROOT, module.SEEN, module.BACKUP_ROOT = str(tmp_path / "root"), "/workspace", str(tmp_path / "backup")
        self.calls, self.marked, self.notes = [], [], []
        refuse = refuse or {}
        module.canvas_rooms = lambda: rooms
        module.panel_get = lambda path, token=False: {"rooms": []} if path == "/api/now" else [{"task": "t1", "cid": NEW}]
        module.task_done_probe = lambda cache: (lambda room: "")
        module.paused = lambda project: False
        module.live_status = lambda cid: "paused"
        module.panel_room = lambda action, cid: self.calls.append((action, cid)) or refuse.get(cid, "")
        monkeypatch.setattr(module.time, "time", lambda: NOW)
        monkeypatch.setattr(module._records, "iter_goals", lambda: iter(list((goals or {}).items())))
        monkeypatch.setattr(module._records, "card_record_outcome", lambda cid, *a, **k: self.notes.append(cid))
        monkeypatch.setattr(module._records, "mark_abandoned", lambda cid, *a, **k: self.marked.append(cid) or True)
        values = {"rooms.ended_grace_hours": 24, "rooms.done_grace_hours": 6, "rooms.stale_sweep_live": live, "rooms.pause_sweep_live": live, "rooms.backup_keep_days": 30, "rooms.stale_delete_tries": 3}
        monkeypatch.setattr(module._settings, "get", lambda key, project=None: values[key])

    def tree(self, cid, commit=True):
        path = self.tmp / "root" / ".worktrees" / cid / "proj"
        _repo(path, commit)
        return path

    def stale(self, capsys, apply=True):
        self.module.close_stale(apply)
        return capsys.readouterr().out

    def backups(self):
        base = self.tmp / "backup"
        return sorted(str(p.relative_to(base)).replace(os.sep, "/") for p in base.rglob("*") if p.is_file()) if base.exists() else []


def _pair(old_status="paused", **old_tags):
    return [_room(OLD, old_status, 48, 100, **old_tags), _room(NEW, "finished", 30, 10)]


# ------------------------------------------------------------------------------------------------ the deletion itself
def test_a_superseded_clean_attempt_is_deleted_through_the_panels_delete_and_its_branch_is_left_alone(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    sweep.tree(OLD)
    out = sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)], out                       # one door: the panel's own delete, never the abandon action
    assert sweep.marked == [OLD] and sweep.notes == [OLD], "nothing is queued for it, and its card says why it went"
    assert "deleted 1 stale room" in out and "superseded" in out and sweep.backups() == []
    assert "branch" not in " ".join(c[0] for c in sweep.calls), "a branch is never deleted: no call here touches one"


def test_a_tree_with_only_an_untracked_node_modules_counts_as_clean_and_saves_nothing(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    tree = sweep.tree(OLD)
    (tree / "node_modules" / "left-pad").mkdir(parents=True)
    (tree / "node_modules" / "left-pad" / "index.js").write_text("x\n", encoding="utf-8")
    (tree / "coverage").mkdir()
    (tree / "coverage" / "lcov.info").write_text("x\n", encoding="utf-8")
    (tree / "debug.log").write_text("x\n", encoding="utf-8")
    sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)] and sweep.backups() == []


def test_real_uncommitted_work_is_saved_first_names_only_in_the_log_and_then_the_room_is_deleted(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    tree = sweep.tree(OLD)
    (tree / "README.md").write_text("changed %s\n" % SECRET_TEXT, encoding="utf-8")        # a tracked file, modified
    (tree / "new_file.py").write_text("print('%s')\n" % SECRET_TEXT, encoding="utf-8")     # untracked work
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / "junk.js").write_text("x\n", encoding="utf-8")
    out = sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)]
    saved = sweep.backups()
    assert any(name.endswith("/work.patch") for name in saved) and any(name.endswith("/untracked/new_file.py") for name in saved), saved
    assert not any("node_modules" in name for name in saved), "the install is not saved"
    patch = [p for p in (tmp_path / "backup").rglob("work.patch")][0].read_text(encoding="utf-8")
    assert SECRET_TEXT in patch, "the work itself is in the backup"
    assert SECRET_TEXT not in out and "work.patch" in out, "names only in the journal, never content"
    assert OLD[:8] in saved[0], "one directory per room, under the date"


def test_a_broken_worktree_is_tarred_without_node_modules_and_then_deleted(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    tree = sweep.tree(OLD, commit=False)                                                    # HEAD unreadable: every project file reads as untracked
    (tree / "src").mkdir()
    (tree / "src" / "app.py").write_text("x\n", encoding="utf-8")
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / "big.js").write_text("x\n", encoding="utf-8")
    sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)]
    archives = list((tmp_path / "backup").rglob("tree.tar.gz"))
    assert len(archives) == 1
    with tarfile.open(str(archives[0])) as archive:
        names = archive.getnames()
    assert any(name.endswith("src/app.py") for name in names) and not any("node_modules" in name for name in names), names


def test_a_head_without_the_projects_files_is_broken_not_work(tmp_path):
    import rigcore.common.treekeep as K
    tree = tmp_path / "t"
    _repo(tree, commit=False)
    _git(tree, "commit", "-q", "--allow-empty", "-m", "empty")
    (tree / "a.py").write_text("x\n", encoding="utf-8")
    assert K.tree_reading(str(tree))[0] == K.BROKEN
    other = tmp_path / "ok"
    _repo(other)
    assert K.tree_reading(str(other)) == (K.CLEAN, [])
    (other / "a.py").write_text("x\n", encoding="utf-8")
    assert K.tree_reading(str(other))[0] == K.WORK and K.tree_reading(str(tmp_path / "missing"))[0] == K.GONE_TREE


def test_a_room_the_panel_refuses_because_a_room_is_working_is_kept_and_its_saved_copy_dropped(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair(), refuse={OLD: "a room is working on this task"})
    tree = sweep.tree(OLD)
    (tree / "new_file.py").write_text("x\n", encoding="utf-8")
    out = sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)] and sweep.marked == [] and sweep.notes == [], "no mark, no note: the room was not ended"
    assert "kept" in out and "a room is working on this task" in out and "deleted 0" in out
    assert sweep.backups() == [], "a room that stays does not leave a copy of its work behind"


def test_a_room_whose_work_cannot_be_saved_is_kept(tmp_path, monkeypatch, capsys):
    import rigcore.common.roomgc as G
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    tree = sweep.tree(OLD)
    (tree / "new_file.py").write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(sweep.module._roomgc, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    out = sweep.stale(capsys)
    assert sweep.calls == [] and "could not be saved" in out and isinstance(G.Kept("x"), Exception)


def test_a_room_that_runs_or_waits_for_its_heir_is_not_deleted(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair())
    sweep.tree(OLD)
    sweep.module.live_status = lambda cid: "running"                                         # woke since the list was read
    out = sweep.stale(capsys)
    assert sweep.calls == [] and "kept" in out and "running" in out


def test_a_reviewer_of_an_over_room_is_deleted_whatever_its_tree_holds(tmp_path, monkeypatch, capsys):
    reviewer = _room(REV, "paused", 48, 60, task="", reviewof=OLD[:8])
    reviewer["tags"].pop("task")
    sweep = Sweep(tmp_path, monkeypatch, [reviewer], goals={})                                 # the room it reviews is gone from the canvas
    tree = sweep.tree(REV)
    (tree / "scratch.py").write_text("x\n", encoding="utf-8")
    sweep.stale(capsys)
    assert sweep.calls == [("delete", REV)] and sweep.backups() == [], "a reviewer writes nothing: it is never kept for, or saved for, its tree"


def test_a_stale_room_of_a_merged_task_is_deleted_too(tmp_path, monkeypatch, capsys):
    rooms = [_room(OLD, "paused", 48, 60)]
    sweep = Sweep(tmp_path, monkeypatch, rooms, goals={OLD: {"closed": True}})
    sweep.tree(OLD)
    sweep.stale(capsys)
    assert sweep.calls == [("delete", OLD)]


# ------------------------------------------------------------------------------------------------ the switches
def test_a_dry_run_lists_and_does_nothing(tmp_path, monkeypatch, capsys):
    sweep = Sweep(tmp_path, monkeypatch, _pair(), live=False)                                  # the registry row turned back
    tree = sweep.tree(OLD)
    (tree / "new_file.py").write_text("x\n", encoding="utf-8")
    out = sweep.stale(capsys, apply=True)
    assert "would delete (dry run) 1" in out and sweep.calls == [] and sweep.marked == [] and sweep.backups() == []
    sweep.stale(capsys, apply=False)                                                           # no --apply: the same
    assert sweep.calls == [] and sweep.backups() == []


def test_the_stale_and_pause_passes_ship_live_through_the_registry_and_the_dry_run_names_are_gone():
    import rigcore.common.settings as S
    for key in ("rooms.stale_sweep_live", "rooms.pause_sweep_live"):
        item = S.BY_KEY[key]
        assert item.kind == "bool" and item.default is True and item.page.get("section"), key
    assert S.BY_KEY["rooms.ended_grace_hours"].default == 24 and S.BY_KEY["rooms.backup_keep_days"].default == 30
    text = open(os.path.join(HOSTS, "room-superseded-close"), encoding="utf-8").read()
    conf = open(os.path.join(HOSTS, "rig.conf"), encoding="utf-8").read()
    assert "STALE_SWEEP_DRY_RUN" not in text + conf and "PAUSE_SWEEP_DRY_RUN" not in text + conf and "STALE_SWEEP_HOURS" not in text
    assert 'panel_room("delete", cid)' in text and "panel_room(\"abandon\"" not in text, "one door"


# ------------------------------------------------------------------------------------------------ the pieces
def test_junk_is_read_from_the_hygiene_list_and_only_for_untracked_paths():
    import rigcore.common.treekeep as K
    from rigcore.git import HYGIENE_JUNK_DEFAULT
    junk = list(HYGIENE_JUNK_DEFAULT)
    assert K.real_changes("?? node_modules/\n?? coverage/\n?? a.log\n?? x/.scratch/t.py\n?? pkg/__pycache__/\n", junk) == []
    assert K.real_changes("?? src/new.py\n", junk) == ["?? src/new.py"]
    assert K.real_changes(" M debug.log\n", junk) == [" M debug.log"], "a tracked file that looks like junk is work"
    assert K.real_changes("?? node_modules/\n", K.INSTALL_ONLY) == [] and K.real_changes("?? coverage/\n", K.INSTALL_ONLY) == ["?? coverage/"]


def test_saved_work_is_pruned_after_its_keep_days_and_other_entries_are_left(tmp_path):
    import rigcore.common.roomgc as G
    for day in ("2026-08-01", "2026-10-20", "2026-10-26"):
        (tmp_path / day / "abcd1234").mkdir(parents=True)
    (tmp_path / "notes").mkdir()
    today = calendar.timegm((2026, 10, 26, 12, 0, 0))
    assert G.prune(str(tmp_path), today, 30) == ["2026-08-01"] and (tmp_path / "2026-10-20").exists() and (tmp_path / "notes").exists()


def test_the_panel_logs_why_a_rig_timer_deleted_a_room_and_the_daily_summary_counts_them():
    # the room action POST route moved out of review-server into rigcore.panel.routes_room (2026-11-21): the delete is `_act_delete`
    routes = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py")
    text = open(routes, encoding="utf-8").read()
    assert 'str(data.get("why")' in text and '" why=" + said' in text and "if panel._is_automatic(caller) else" in text
    daily = conftest._load_module_from_path(os.path.join(HOSTS, "rig-health-daily"), "rig_health_daily_1026", {})
    raw = {"merges": "", "rooms": '{"rows": []}', "deleted": "7\n"}
    record = daily.compute(raw, NOW, "2026-10-26")
    assert record["rooms"]["deleted"] == 7 and "видалено) 7" in " ".join(record["summary"])
    assert "deleted" not in daily.compute({"merges": "", "rooms": '{"rows": []}'}, NOW, "2026-10-26")["rooms"], "an unreadable log is unknown, not zero"
    assert "Прибрано завершених кімнат: 7" in daily.morning_lines(record, None)
