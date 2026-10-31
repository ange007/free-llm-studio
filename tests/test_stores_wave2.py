"""One entry and one exit point for persisted stores, wave 2 (docs/TASKS/proposed/rig-core-2026-10-07-every-store-gets-one-entry-
and-exit-point.md steps 4 and 5, and the leftovers of 3): the bridge state merge, the settings accessors, the review mailbox's
claim-by-rename, the per-day counters, one config resolver, the primitives `taskfile` and `envfile` write through."""
import importlib.util
import json
import os
import stat

import conftest


# ------------------------------------------------------------------------------------------------- config resolver

def _load_config_copy(name="config_copy"):
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "common", "config.py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_value_present_only_in_rig_conf_is_seen_by_config(tmp_path, monkeypatch):
    import rigconf
    conf = tmp_path / "rig.conf"
    conf.write_text("SK_MCP_URL=http://192.0.2.7:8933/mcp\nREVIEW_PORT=9001\nPOLL_IDLE=11\n", encoding="utf-8")
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    for name in ("SK_MCP_URL", "REVIEW_PORT", "POLL_IDLE", "REVIEW_URL"):
        monkeypatch.delenv(name, raising=False)
    cfg = _load_config_copy()
    assert cfg.SK_MCP_URL == "http://192.0.2.7:8933/mcp"
    assert cfg.POLL_IDLE == 11.0, "a number is read out of rig.conf the way it is out of the environment"
    assert cfg.REVIEW_URL == "http://192.0.2.7:9001", "a value derived from another one sees rig.conf too"


def test_the_environment_wins_over_rig_conf_and_an_empty_one_counts_as_unset(tmp_path, monkeypatch):
    import rigconf
    conf = tmp_path / "rig.conf"
    conf.write_text("POLL_IDLE=11\nPOLL_DONE=12\n", encoding="utf-8")
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    monkeypatch.setenv("POLL_IDLE", "5")
    monkeypatch.setenv("POLL_DONE", "")
    cfg = _load_config_copy("config_copy_2")
    assert cfg.POLL_IDLE == 5.0
    assert cfg.POLL_DONE == 12.0
    assert cfg._setting("NO_SUCH_NAME_ANYWHERE", "fallback") == "fallback"


# ------------------------------------------------------------------------------------------------- bridge state

def _write_state(module, change):
    with open(module.STATE_PATH, encoding="utf-8") as handle:
        disk = json.load(handle)
    change(disk)
    with open(module.STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(disk, handle)


def test_refresh_takes_every_section_another_process_wrote_and_fills_an_empty_binding(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    module.STATE["bindings"] = {"-1:7": {"title": "t", "conversation_id": ""}}
    module.save_state(module.STATE)

    def other_process(disk):
        disk["bindings"]["-1:7"]["conversation_id"] = "room-1"
        disk["bindings"]["-1:8"] = {"conversation_id": "room-2"}
        disk.setdefault("rooms", {})["room:r3"] = {"since": 1}
        disk["paired"] = ["42"]
    _write_state(module, other_process)
    module._STATE_SEEN[0] = 0.0
    assert module.refresh_state() is True
    assert module.STATE["bindings"]["-1:7"]["conversation_id"] == "room-1"
    assert module.STATE["bindings"]["-1:7"]["title"] == "t"
    assert module.STATE["bindings"]["-1:8"] == {"conversation_id": "room-2"}
    assert module.STATE["rooms"]["room:r3"] == {"since": 1}
    assert "42" in module.STATE["paired"]


def test_refresh_keeps_a_value_we_hold_and_does_not_bring_back_what_we_deleted(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    module.STATE["bindings"] = {"-1:7": {"conversation_id": "mine", "last_ts": "2026-10-07T10:00:00"},
                                "-1:9": {"conversation_id": "gone-soon"}}
    module.save_state(module.STATE)
    module.forget_key(module.STATE, "bindings", "-1:9")
    module.STATE["bindings"]["-1:7"]["pick_msg"] = ""
    module._STATE_SEEN[0] = 0.0

    def other_process(disk):
        disk["bindings"]["-1:7"]["conversation_id"] = "theirs"
        disk["bindings"]["-1:7"]["last_ts"] = "2026-10-07T09:00:00"
    _write_state(module, other_process)
    module.refresh_state()
    assert module.STATE["bindings"]["-1:7"]["conversation_id"] == "mine"
    assert module.STATE["bindings"]["-1:7"]["last_ts"] == "2026-10-07T10:00:00", "a cursor never goes backwards"
    assert "-1:9" not in module.STATE["bindings"]


def test_saving_does_not_fill_back_a_field_we_cleared(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    module.STATE["bindings"] = {"-1:7": {"conversation_id": "c", "retry_msg": "5"}}
    module.save_state(module.STATE)
    module.STATE["bindings"]["-1:7"]["retry_msg"] = ""
    module.save_state(module.STATE)
    assert module.STATE["bindings"]["-1:7"]["retry_msg"] == ""


# ------------------------------------------------------------------------------------------------- settings

def test_the_settings_accessors_carry_the_quiet_window_and_the_notice_switches(tmp_path, monkeypatch):
    import rigcore.common.settings as settings
    monkeypatch.setattr(settings, "STORE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings, "STORE_RO", str(tmp_path / "nothing.json"))
    assert settings.quiet_window() is None
    changed, refused = settings.write({"quiet_hours": True, "quiet_from": "22:30", "notify_rooms": False}, "test")
    assert not refused and set(changed) == {"quiet_hours", "quiet_from", "notify_rooms"}
    assert settings.quiet_window() == ("22:30", "08:00"), "the registry's own default for the end"
    assert settings.notice_enabled("rooms") is False
    assert settings.notice_enabled("reviews") is True
    assert settings.notice_enabled("not-a-category") is True


def test_listing_a_project_records_the_default_level_once_and_never_touches_an_entry(tmp_path, monkeypatch):
    import rigcore.common.settings as settings
    monkeypatch.setattr(settings, "STORE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings, "STORE_RO", str(tmp_path / "nothing.json"))
    settings.write({"project.level": "auto-merge"}, "test", project="vicus")
    assert settings.list_project("libs/x", "auto-review", "test") is True
    assert settings.list_project("libs/x", "off", "test") is False, "an entry that exists is left as it is"
    assert settings.list_project("vicus", "off", "test") is False
    assert settings.projects() == {"vicus": "auto-merge", "libs/x": "auto-review"}
    assert settings.dispatch_level("libs/x") == "auto-review"


# ------------------------------------------------------------------------------------------------- review mailbox

def test_a_note_posted_while_the_bridge_works_is_not_lost_to_the_removal(tmp_path):
    import rigcore.common.mailbox as mailbox
    folder = str(tmp_path)
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": [], "note": "first"})
    [name] = mailbox.waiting(folder)
    body, why = mailbox.take(folder, name)
    assert body["note"] == "first" and why == ""
    assert not os.path.exists(os.path.join(folder, name)) and os.path.exists(os.path.join(folder, name + ".taking"))
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": [], "note": "second"})     # posted during the minutes of work
    mailbox.finish(folder, name)
    assert mailbox.waiting(folder) == [name]
    assert mailbox.take(folder, name)[0]["note"] == "second"
    mailbox.finish(folder, name)
    assert sorted(os.listdir(folder)) == [], "no file and no lock file is left"


def test_a_claim_waits_for_a_note_being_merged_so_no_comment_is_delivered_twice(tmp_path):
    import threading
    import rigcore.common.filestore as fs
    import rigcore.common.mailbox as mailbox
    folder = str(tmp_path)
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": ["a"], "note": "first"})
    path = os.path.join(folder, "c1.json")
    got = []
    started = threading.Event()

    def bridge():
        started.set()
        got.append(mailbox.take(folder, "c1.json"))

    with fs.path_lock(path):                                       # post_note is in the middle of its read-modify-write
        thread = threading.Thread(target=bridge)
        thread.start()
        started.wait(5)
        thread.join(0.4)
        assert thread.is_alive() and not got, "the claim rename waits for the writer's lock"
        assert os.path.exists(path) and not os.path.exists(path + ".taking")
    thread.join(10)
    assert got and got[0][0]["note"] == "first"


def test_a_file_put_back_is_merged_with_what_was_posted_since(tmp_path):
    import rigcore.common.mailbox as mailbox
    folder = str(tmp_path)
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": ["a"], "note": "first"})
    [name] = mailbox.waiting(folder)
    mailbox.take(folder, name)
    mailbox.post_note(folder, "c1", {"cid": "c1", "comments": ["b"], "note": "second"})
    mailbox.put_back(folder, name)
    body = mailbox.take(folder, name)[0]
    assert body["comments"] == ["a", "b"] and body["note"] == "first\n\nsecond"


def test_a_claim_left_by_a_pass_that_died_is_put_back_and_a_pending_decision_stays_visible(tmp_path):
    import rigcore.common.mailbox as mailbox
    import rigcore.panel.decisions as decisions
    folder = str(tmp_path)
    mailbox.post(folder, "c1.decision.json", {"cid": "c1", "id": "d1", "action": "merge"})
    body, _why = mailbox.take(folder, "c1.decision.json")
    assert body["action"] == "merge"
    assert decisions.pending(folder, "c1")["action"] == "merge", "claimed is still being carried out"
    assert list(decisions.pending_all(folder)) == ["c1"] and decisions.pending(folder, "c1")["taken"] is True
    assert mailbox.waiting(folder) == [], "a claimed file is a lane at work (rigcore.presses), never put back by a scan"
    assert mailbox.recover(folder) == ["c1.decision.json"], "the bridge's start puts back what a dead process had taken"
    assert mailbox.waiting(folder) == ["c1.decision.json"]
    assert decisions.pending(folder, "c1")["id"] == "d1" and decisions.pending(folder, "c1")["taken"] is False


def test_a_file_that_cannot_be_read_stays_and_is_said_once_per_pass(tmp_path):
    import rigcore.common.mailbox as mailbox
    folder = tmp_path
    (folder / "c1.json").write_text("{not json", encoding="utf-8")
    body, why = mailbox.take(str(folder), "c1.json")
    assert body is None and why == "corrupt"
    assert (folder / "c1.json").exists() and not (folder / "c1.json.taking").exists()


# ------------------------------------------------------------------------------------------------- counters

def test_a_day_counter_counts_per_key_resets_with_the_date_and_survives_two_writers(tmp_path, monkeypatch):
    import rigcore.common.counters as counters
    per_project = str(tmp_path / "automerge-daily.json")
    assert counters.daily_count(per_project, "vicus") == 0
    assert counters.daily_bump(per_project, "vicus") == 1 and counters.daily_bump(per_project, "vicus") == 2
    assert counters.daily_bump(per_project, "kontrl") == 1
    assert counters.daily_count(per_project, "vicus") == 2
    flat = str(tmp_path / "arbiter-daily.json")
    assert counters.daily_bump(flat) == 1 and counters.daily_count(flat) == 1
    assert json.load(open(flat)) == {"date": counters.today(), "count": 1}
    monkeypatch.setattr(counters, "today", lambda: "2099-01-01")
    assert counters.daily_count(flat) == 0 and counters.daily_count(per_project, "vicus") == 0


# ------------------------------------------------------------------------------------------------- primitives

def test_taskfile_write_goes_through_filestore_and_keeps_a_files_mode(tmp_path):
    import rigcore.common.taskfile as taskfile
    target = tmp_path / "docs" / "TASKS" / "proposed" / "x.md"
    taskfile.write_task(str(target), "---\nid: x\n---\n")
    os.chmod(target, 0o640)
    taskfile.write_task(str(target), "---\nid: y\n---\n")
    assert target.read_text(encoding="utf-8") == "---\nid: y\n---\n"
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert [p.name for p in target.parent.iterdir()] == ["x.md"]


def test_envfile_writes_through_filestore_and_locks_the_directory_without_a_lock_file(tmp_path):
    import envfile
    import rigcore.common.filestore as filestore
    assert envfile._fs.__name__.endswith("filestore")
    target = tmp_path / ".env"
    assert envfile.set_values(str(target), {"A": "1 2"}) == ""
    assert envfile.read(str(target)) == {"A": "1 2"}
    assert sorted(os.listdir(tmp_path)) == [".env"]
    with filestore.dir_lock(str(target)):
        pass


def test_envfile_set_takes_a_secret_on_stdin_and_oh_provision_never_puts_one_in_argv(tmp_path):
    import subprocess
    import sys
    target = tmp_path / ".env"
    script = os.path.join(conftest.GATEWAY_LIB, "envfile.py")      # a core file since design step 2; it imports filestore from beside it
    done = subprocess.run([sys.executable, script, "set", str(target), "OH_SECRET_KEY", "-"], input="s3cr3t value\n",
                          capture_output=True, text=True, timeout=60,
                          env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    assert target.read_text(encoding="utf-8").strip() == "OH_SECRET_KEY='s3cr3t value'"
    text = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "oh-provision"), encoding="utf-8").read()
    assert 'envfile.py set' in text
    for line in text.splitlines():
        if "envfile.py set" in line:
            assert line.rstrip().endswith(" -") and "$key" not in line.split("envfile.py")[1], line


# ------------------------------------------------------------------------------------------------- goal walks

def test_goal_ids_and_peek_read_the_record_files_and_nothing_else(tmp_path):
    import rigcore.records as records
    (tmp_path / "aaaa1111.goal.json").write_text(json.dumps({"branch": "task/a"}), encoding="utf-8")
    (tmp_path / "aaaa2222.goal.json").write_text("{broken", encoding="utf-8")
    (tmp_path / "bbbb.goal.json.lock").write_text("", encoding="utf-8")
    (tmp_path / "cards").mkdir()
    snap = str(tmp_path)
    assert list(records.goal_ids(snap)) == ["aaaa1111", "aaaa2222"]
    assert list(records.goal_ids(snap, prefix="aaaa2")) == ["aaaa2222"]
    assert records.peek_goal("aaaa1111", snap) == {"branch": "task/a"}
    assert records.peek_goal("aaaa2222", snap) is None and records.peek_goal("nothing", snap) is None
    assert [cid for cid, _row in records.iter_goals(snap)] == ["aaaa1111"]
