"""rig-worktree-gc prunes the canvas's `bash_events` directory: files older than `canvas.bash_events_keep_days` go,
a live room's own files stay, and the pass runs at most once a day.

Measured 2026-10-05 on 109: 1.04 M files and 7.1 GB older than five days in
/root/.openhands-canvas/agent-canvas/bash_events. A file is `<YYYYMMDDHHMMSSffffff>_BashCommand_<id>` (its JSON names the
`cwd`, a room's worktree path carries the room's id) or `<ts>_BashOutput_<command id>_<id>`. These tests build such a
directory under tmp_path; nothing reaches a host and the canvas call is stubbed.
"""
import datetime
import io
import os

import conftest

LIVE = "11111111-2222-3333-4444-555555555555"
DEAD = "99999999-8888-7777-6666-555555555555"
NOW = datetime.datetime(2026, 10, 5, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp()


def _load(tmp_path):
    return conftest.load_worktree_gc(tmp_path, env={
        "RIG_BASH_EVENTS_DIR": str(tmp_path / "bash_events"),
        "RIG_BASH_EVENTS_STAMP": str(tmp_path / "state" / "stamp"),
        "RIG_WORKTREE_GC_RIGCORE": str(tmp_path / "no-rigcore"),
    })


def _name(days_ago, kind, cmd, out=None):
    when = datetime.datetime.fromtimestamp(NOW - days_ago * 86400, tz=datetime.timezone.utc)
    return "%s123456_%s_%s%s" % (when.strftime("%Y%m%d%H%M%S"), kind, cmd, "_" + out if out else "")


def _put(directory, name, body="{}"):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(body, encoding="utf-8")
    return name


def _ids(n):
    return "%032x" % n


def test_files_older_than_the_age_go_and_newer_ones_stay(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    old = _put(events, _name(6, "BashCommand", _ids(1)))
    old_out = _put(events, _name(6, "BashOutput", _ids(1), _ids(2)))
    edge = _put(events, _name(4.9, "BashCommand", _ids(3)))
    new = _put(events, _name(0.1, "BashCommand", _ids(4)))
    result = gc.prune_bash_events(5, set(), True, directory=str(events), now=NOW)
    assert sorted(os.listdir(events)) == sorted([edge, new])
    assert (result["removed"], result["kept_live"], result["failed"]) == (2, 0, 0)
    assert old and old_out


def test_a_dry_run_deletes_nothing_and_counts_the_same(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    _put(events, _name(9, "BashCommand", _ids(1)), "x" * 10)
    result = gc.prune_bash_events(5, set(), False, directory=str(events), now=NOW)
    assert len(os.listdir(events)) == 1
    assert (result["removed"], result["bytes"]) == (1, 10)


def test_a_live_rooms_old_command_and_its_outputs_stay_but_a_dead_rooms_go(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    mine = _put(events, _name(8, "BashCommand", _ids(1)), '{"cwd": "/workspace/.worktrees/%s/vicus"}' % LIVE)
    mine_out = _put(events, _name(8, "BashOutput", _ids(1), _ids(2)))
    other = _put(events, _name(8, "BashCommand", _ids(3)), '{"cwd": "/workspace/.worktrees/%s/vicus"}' % DEAD)
    other_out = _put(events, _name(8, "BashOutput", _ids(3), _ids(4)))
    result = gc.prune_bash_events(5, {LIVE}, True, directory=str(events), now=NOW)
    assert sorted(os.listdir(events)) == sorted([mine, mine_out])
    assert (result["removed"], result["kept_live"]) == (2, 2)
    assert other and other_out


def test_a_name_that_is_not_a_bash_event_is_never_touched(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    keep = [_put(events, "README"), _put(events, "20200101000000000000_Other_" + _ids(1)),
            _put(events, "notatimestamp_BashCommand_" + _ids(1))]
    gc.prune_bash_events(5, set(), True, directory=str(events), now=NOW)
    assert sorted(os.listdir(events)) == sorted(keep)


def test_the_manifest_lists_each_removed_file_with_its_size(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    name = _put(events, _name(7, "BashCommand", _ids(1)), "abc")
    manifest = io.StringIO()
    gc.prune_bash_events(5, set(), True, directory=str(events), now=NOW, manifest=manifest)
    assert manifest.getvalue() == "3 %s\n" % name


def test_the_age_is_the_registry_setting_default_five(tmp_path):
    gc = _load(tmp_path)
    import sys
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core"))
    settings = conftest.registry()                         # the registry reads this test's own empty store, never the host's /var/lib/rig/settings.json
    assert not os.path.exists(conftest.registry_store())
    assert gc.bash_events_keep_days() == 5                 # nothing set in the store: the registry default
    item = settings.BY_KEY["canvas.bash_events_keep_days"]
    assert (item.default, item.kind, item.min) == (5, "int", 1)
    assert item.uk and item.hint_uk and item.en and item.hint_en


def test_the_daily_pass_runs_once_then_waits_for_the_stamp_to_age(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    _put(events, _name(30, "BashCommand", _ids(1)))
    gc.live_room_ids = lambda: set()
    first = gc.bash_events_pass(True)
    assert first["removed"] == 1 and os.path.exists(gc.BASH_EVENTS_STAMP)
    _put(events, _name(30, "BashCommand", _ids(2)))
    assert gc.bash_events_pass(True) is None               # under a day since the stamp: skipped
    assert len(os.listdir(events)) == 1
    os.utime(gc.BASH_EVENTS_STAMP, (NOW - 90000, NOW - 90000))   # older than 23 h whatever "now" is
    os.utime(gc.BASH_EVENTS_STAMP, (1, 1))
    assert gc.bash_events_pass(True)["removed"] == 1
    assert os.listdir(events) == []


def test_a_canvas_that_cannot_say_which_rooms_are_live_prunes_nothing(tmp_path):
    gc = _load(tmp_path)
    events = tmp_path / "bash_events"
    _put(events, _name(30, "BashCommand", _ids(1)))

    def down():
        raise OSError("connection refused")
    gc.live_room_ids = down
    assert gc.bash_events_pass(True) is None
    assert len(os.listdir(events)) == 1
    assert not os.path.exists(gc.BASH_EVENTS_STAMP)
